from __future__ import annotations

from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import CurrentUser, require_roles
from app.db.pool import get_conn, raise_pg_api_error
from app.routers.collections import COLLECTION_SELECT, _row_to_collection
from app.schemas.common import IdInt
from app.schemas.indexing import BuildOut, ProfileInput, ProfileOut, SettingsInput
from app.schemas.registry import CollectionOut
from app.services.access import ensure_collection_access
from app.services.indexer import notify_indexer
from app.services.lm_studio import LmStudioError, probe_embedding_model, probe_generation_model

router = APIRouter(prefix="/api/v1", tags=["indexing"])
admin_only = Depends(require_roles("admin"))
editor_or_admin = Depends(require_roles("editor", "admin"))


def _row_to_profile(r: tuple) -> ProfileOut:
    return ProfileOut(
        id=int(r[0]),
        name=str(r[1]),
        strategy=r[2],
        window_size=int(r[3]),
        overlap=int(r[4]),
        parent_size=int(r[5]),
        embedding_model_id=int(r[6]),
        tokenizer=str(r[7]),
    )


def _row_to_build(r: tuple) -> BuildOut:
    return BuildOut(
        id=int(r[0]),
        collection_id=int(r[1]),
        profile_id=int(r[2]),
        started_at=r[3],
        finished_at=r[4],
        status=r[5],
        progress=int(r[6]),
        error=r[7],
    )


@router.get("/profiles", operation_id="profiles", response_model=list[ProfileOut])
async def list_profiles(_: CurrentUser = editor_or_admin) -> list[ProfileOut]:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, name, strategy, window_size, overlap, parent_size, embedding_model_id, tokenizer
                FROM indexing_profiles ORDER BY id
                """
            )
            return [_row_to_profile(r) for r in await cur.fetchall()]


@router.post("/profiles", operation_id="createProfile", response_model=ProfileOut, status_code=201)
async def create_profile(payload: ProfileInput, _: CurrentUser = admin_only) -> ProfileOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT name, kind, dimensions FROM models WHERE id = %s",
                (payload.embedding_model_id,),
            )
            mrow = await cur.fetchone()
        if mrow is None:
            raise ApiError(404, "not_found", "Модель эмбеддингов не найдена.", field="embedding_model_id")
        mname, mkind, mdims = str(mrow[0]), str(mrow[1]), mrow[2]
        if mkind != "embedding":
            raise ApiError(422, "invalid_model_kind", "Выбранная модель не является моделью эмбеддингов.", field="embedding_model_id")
        try:
            live_dims = await probe_embedding_model(mname)
        except LmStudioError as exc:
            raise ApiError(503, "model_unavailable", exc.message, field="embedding_model_id") from exc
        if live_dims != int(mdims):
            raise ApiError(
                409,
                "dimension_mismatch",
                f"Размерность модели {mname} ({live_dims}) не совпадает с зарегистрированной ({mdims}).",
                field="embedding_model_id",
            )
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO indexing_profiles
                        (name, strategy, window_size, overlap, parent_size, embedding_model_id, tokenizer)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                    RETURNING id, name, strategy, window_size, overlap, parent_size, embedding_model_id, tokenizer
                    """,
                    (
                        payload.name,
                        payload.strategy,
                        payload.window_size,
                        payload.overlap,
                        payload.parent_size,
                        payload.embedding_model_id,
                        payload.tokenizer,
                    ),
                )
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc, field="name")
    return _row_to_profile(row)


@router.put("/collections/{id}/settings", operation_id="settings", response_model=CollectionOut)
async def update_collection_settings(
    id: IdInt,
    payload: SettingsInput,
    _: CurrentUser = admin_only,
) -> CollectionOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1 FROM collections WHERE id = %s", (id,))
            if await cur.fetchone() is None:
                raise ApiError(404, "not_found", "Коллекция не найдена.")
            await cur.execute(
                """
                SELECT m.name, m.dimensions
                FROM indexing_profiles p
                JOIN models m ON m.id = p.embedding_model_id
                WHERE p.id = %s
                """,
                (payload.profile_id,),
            )
            prow = await cur.fetchone()
            if prow is None:
                raise ApiError(404, "not_found", "Профиль индексации не найден.", field="profile_id")
            await cur.execute("SELECT name, kind FROM models WHERE id = %s", (payload.generator_id,))
            grow = await cur.fetchone()
            if grow is None:
                raise ApiError(404, "not_found", "Генератор не найден.", field="generator_id")
            if str(grow[1]) != "generation":
                raise ApiError(422, "invalid_model_kind", "Выбранная модель не является генератором.", field="generator_id")

        try:
            dims = await probe_embedding_model(str(prow[0]))
            if dims != int(prow[1]):
                raise ApiError(409, "dimension_mismatch", "Размерность модели эмбеддингов не совпадает с профилем.", field="profile_id")
            await probe_generation_model(str(grow[0]))
        except LmStudioError as exc:
            raise ApiError(503, "model_unavailable", exc.message) from exc

        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE collections SET profile_id = %s, generator_id = %s WHERE id = %s",
                    (payload.profile_id, payload.generator_id, id),
                )
                await cur.execute(f"{COLLECTION_SELECT} WHERE c.id = %s", (id,))
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return _row_to_collection(row)


@router.post("/collections/{id}/builds", operation_id="reindex", response_model=BuildOut, status_code=202)
async def start_reindex(id: IdInt, user: CurrentUser = editor_or_admin) -> BuildOut:
    now = datetime.now(get_settings().tz)
    async with get_conn() as conn:
        await ensure_collection_access(conn, user, id)
        try:
            async with conn.cursor() as cur:
                await cur.execute("SELECT profile_id FROM collections WHERE id = %s FOR UPDATE", (id,))
                crow = await cur.fetchone()
                if crow is None:
                    raise ApiError(404, "not_found", "Коллекция не найдена.")
                profile_id = crow[0]
                if profile_id is None:
                    raise ApiError(409, "no_profile", "Для коллекции не назначен профиль индексации.")
                await cur.execute(
                    """
                    INSERT INTO builds (collection_id, started_at, profile_id, status, progress)
                    VALUES (%s, %s, %s, 'queued', 0)
                    RETURNING id, collection_id, profile_id, started_at, finished_at, status, progress, error
                    """,
                    (id, now, profile_id),
                )
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    notify_indexer()
    return _row_to_build(row)


@router.get("/collections/{id}/builds", operation_id="builds", response_model=list[BuildOut])
async def list_builds(id: IdInt, user: CurrentUser = editor_or_admin) -> list[BuildOut]:
    async with get_conn() as conn:
        await ensure_collection_access(conn, user, id)
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, collection_id, profile_id, started_at, finished_at, status, progress, error
                FROM builds WHERE collection_id = %s ORDER BY started_at DESC
                """,
                (id,),
            )
            return [_row_to_build(r) for r in await cur.fetchall()]


@router.get("/builds/{id}", operation_id="build", response_model=BuildOut)
async def get_build(id: IdInt, user: CurrentUser = editor_or_admin) -> BuildOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, collection_id, profile_id, started_at, finished_at, status, progress, error
                FROM builds WHERE id = %s
                """,
                (id,),
            )
            row = await cur.fetchone()
        if row is None:
            raise ApiError(404, "not_found", "Построение индекса не найдено.")
        await ensure_collection_access(conn, user, int(row[1]))
    return _row_to_build(row)
