from __future__ import annotations

from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends, Request

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import CurrentUser, get_current_user
from app.db.pool import get_conn, raise_pg_api_error
from app.schemas.common import IdInt
from app.schemas.query import AskInput, ContextSchema, FeedbackSchema, FollowupAsk, ResultOut
from app.services.access import ensure_collection_access
from app.services.query_pipeline import execute_query
from app.services.query_serializer import load_query_result

router = APIRouter(prefix="/api/v1", tags=["queries"])


@router.post("/queries", operation_id="ask", response_model=ResultOut)
async def ask_question(
    payload: AskInput,
    request: Request,
    user: CurrentUser = Depends(get_current_user),
) -> ResultOut:
    apply_subject_filter = True
    expand_graph = True
    prompt_mode = "strict"
    retrieval_only = False
    if user.role == "admin":
        if request.headers.get("X-Eval-Prefilter", "").lower() == "false":
            apply_subject_filter = False
        if request.headers.get("X-Eval-Graph", "").lower() == "false":
            expand_graph = False
        hdr_prompt = request.headers.get("X-Eval-Prompt", "").lower()
        if hdr_prompt in ("baseline", "basic"):
            prompt_mode = "baseline"
        if request.headers.get("X-Eval-Retrieval-Only", "").lower() == "true":
            retrieval_only = True
    async with get_conn() as conn:
        previous_id: int | None = None
        if isinstance(payload, FollowupAsk):
            previous_id = payload.previous_id
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT user_id, collection_id, department_id, version_id, as_of, mode
                    FROM queries WHERE id = %s
                    """,
                    (previous_id,),
                )
                prow = await cur.fetchone()
            if prow is None:
                raise ApiError(404, "not_found", "Предыдущее обращение не найдено.", field="previous_id")
            if int(prow[0]) != user.id:
                raise ApiError(403, "forbidden", "Нельзя уточнять чужое обращение.", field="previous_id")
            context = payload.context or ContextSchema(
                collection_id=int(prow[1]),
                department_id=int(prow[2]),
                version_id=int(prow[3]),
                as_of=prow[4],
            )
            mode = payload.mode or str(prow[5])
        else:
            context = payload.context
            mode = payload.mode

        await ensure_collection_access(conn, user, context.collection_id)
        if user.role == "employee" and context.department_id != user.department_id:
            raise ApiError(403, "forbidden", "Сотрудник может запрашивать только своё подразделение.", field="context.department_id")

        async with conn.cursor() as cur:
            await cur.execute("SELECT 1 FROM departments WHERE id = %s", (context.department_id,))
            if await cur.fetchone() is None:
                raise ApiError(404, "not_found", "Подразделение не найдено.", field="context.department_id")
            await cur.execute("SELECT 1 FROM software_versions WHERE id = %s", (context.version_id,))
            if await cur.fetchone() is None:
                raise ApiError(404, "not_found", "Версия ПО не найдена.", field="context.version_id")

        return await execute_query(
            conn,
            user,
            question=payload.question,
            context=context,
            mode=mode,
            previous_id=previous_id,
            prompt_mode=prompt_mode,
            apply_subject_filter=apply_subject_filter,
            expand_graph=expand_graph,
            retrieval_only=retrieval_only,
        )


@router.get("/queries/{id}", operation_id="query", response_model=ResultOut)
async def get_query(id: IdInt, user: CurrentUser = Depends(get_current_user)) -> ResultOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT user_id, collection_id, department_id FROM queries WHERE id = %s",
                (id,),
            )
            row = await cur.fetchone()
        if row is None:
            raise ApiError(404, "not_found", "Обращение не найдено.")
        if int(row[0]) != user.id:
            raise ApiError(403, "forbidden", "Доступ разрешён только к собственному обращению.")
        await ensure_collection_access(conn, user, int(row[1]))
        if user.role == "employee" and int(row[2]) != user.department_id:
            raise ApiError(403, "forbidden", "Утрачен доступ к подразделению обращения.")
        return await load_query_result(conn, id)


@router.put("/queries/{id}/feedback", operation_id="feedback", response_model=FeedbackSchema)
async def put_feedback(
    id: IdInt,
    payload: FeedbackSchema,
    user: CurrentUser = Depends(get_current_user),
) -> FeedbackSchema:
    now = datetime.now(get_settings().tz)
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT user_id, outcome FROM queries WHERE id = %s", (id,))
            row = await cur.fetchone()
        if row is None:
            raise ApiError(404, "not_found", "Обращение не найдено.")
        if int(row[0]) != user.id:
            raise ApiError(403, "forbidden", "Нельзя изменять отзыв к чужому обращению.")
        if str(row[1]) == "error":
            raise ApiError(409, "error_outcome", "Оценка недоступна для обращения с технической ошибкой.")

        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO feedback (query_id, positive, reason, comment, updated_at)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (query_id) DO UPDATE
                    SET positive = EXCLUDED.positive,
                        reason = EXCLUDED.reason,
                        comment = EXCLUDED.comment,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (id, payload.positive, payload.reason, payload.comment, now),
                )
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return payload
