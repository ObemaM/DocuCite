from __future__ import annotations

from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends, Query, Response

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import CurrentUser, require_roles
from app.db.pool import get_conn, raise_pg_api_error
from app.schemas.common import IdInt
from app.schemas.registry import DraftInput, MetadataInput, RevisionOut, TransitionInput
from app.services.access import (
    ensure_collection_access,
    get_latest_status,
    get_revision_collection_id,
    load_revision_out,
    load_revisions_map,
    validate_publish_rules,
)
from app.services.parsers import decode_base64_file, parse_document

router = APIRouter(prefix="/api/v1", tags=["revisions"])
editor_or_admin = Depends(require_roles("editor", "admin"))

ALLOWED_TRANSITIONS = {
    "draft": {"published"},
    "published": {"archived", "cancelled"},
    "archived": {"cancelled"},
    "cancelled": set(),
}


async def insert_draft_revision(
    conn: psycopg.AsyncConnection,
    user: CurrentUser,
    meta: MetadataInput,
    filename: str,
    raw_bytes: bytes,
) -> RevisionOut:
    async with conn.cursor() as cur:
        await cur.execute("SELECT collection_id FROM sources WHERE id = %s", (meta.source_id,))
        srow = await cur.fetchone()
    if srow is None:
        raise ApiError(404, "not_found", "Источник не найден.", field="source_id", filename=filename)
    await ensure_collection_access(conn, user, int(srow[0]))

    parsed = parse_document(filename, raw_bytes)
    now = datetime.now(get_settings().tz)
    try:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO revisions (source_id, number, valid_from, valid_to, filename, original, body, extractor)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    meta.source_id,
                    meta.number,
                    meta.valid_from,
                    meta.valid_to,
                    filename.strip(),
                    raw_bytes,
                    parsed.body,
                    parsed.extractor,
                ),
            )
            rev_id = int((await cur.fetchone())[0])

            for ordinal, sp, ep in parsed.locations:
                await cur.execute(
                    "INSERT INTO locations (revision_id, ordinal, start_pos, end_pos) VALUES (%s,%s,%s,%s)",
                    (rev_id, ordinal, sp, ep),
                )
            for sc in meta.scopes:
                await cur.execute(
                    "INSERT INTO revision_scopes (revision_id, department_id, version_id) VALUES (%s,%s,%s)",
                    (rev_id, sc.department_id, sc.version_id),
                )
            await cur.execute(
                "INSERT INTO revision_states (revision_id, effective_at, status) VALUES (%s, %s, 'draft')",
                (rev_id, now),
            )
        await conn.commit()
    except psycopg.Error as exc:
        await conn.rollback()
        raise_pg_api_error(exc)
    return await load_revision_out(conn, rev_id)


@router.get("/revisions", operation_id="listRevision", response_model=list[RevisionOut])
async def list_revisions(source_id: IdInt = Query(...), user: CurrentUser = editor_or_admin) -> list[RevisionOut]:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT collection_id FROM sources WHERE id = %s", (source_id,))
            srow = await cur.fetchone()
        if srow is None:
            raise ApiError(404, "not_found", "Источник не найден.")
        await ensure_collection_access(conn, user, int(srow[0]))
        async with conn.cursor() as cur:
            await cur.execute("SELECT id FROM revisions WHERE source_id = %s ORDER BY id", (source_id,))
            ids = [int(r[0]) for r in await cur.fetchall()]
        rmap = await load_revisions_map(conn, ids)
    return [rmap[i] for i in ids if i in rmap]


@router.post("/revisions", operation_id="createRevision", response_model=RevisionOut, status_code=201)
async def create_revision(payload: DraftInput, user: CurrentUser = editor_or_admin) -> RevisionOut:
    raw = decode_base64_file(payload.original, payload.filename)
    async with get_conn() as conn:
        return await insert_draft_revision(conn, user, payload, payload.filename, raw)


@router.get("/revisions/{id}", operation_id="getRevision", response_model=RevisionOut)
async def get_revision(id: IdInt, user: CurrentUser = editor_or_admin) -> RevisionOut:
    async with get_conn() as conn:
        col_id = await get_revision_collection_id(conn, id)
        await ensure_collection_access(conn, user, col_id)
        return await load_revision_out(conn, id)


@router.put("/revisions/{id}", operation_id="updateRevision", response_model=RevisionOut)
async def update_revision(id: IdInt, payload: MetadataInput, user: CurrentUser = editor_or_admin) -> RevisionOut:
    async with get_conn() as conn:
        col_id = await get_revision_collection_id(conn, id)
        await ensure_collection_access(conn, user, col_id)
        try:
            async with conn.cursor() as cur:
                await cur.execute("SELECT id FROM collections WHERE id = %s FOR UPDATE", (col_id,))
                await cur.execute("SELECT source_id FROM revisions WHERE id = %s", (id,))
                rrow = await cur.fetchone()
                if rrow is None:
                    raise ApiError(404, "not_found", "Редакция не найдена.")
                if int(rrow[0]) != payload.source_id:
                    raise ApiError(409, "source_immutable", "Нельзя переносить редакцию в другой источник.", field="source_id")
                status, _ = await get_latest_status(conn, id)
                if status != "draft":
                    raise ApiError(409, "immutable_revision", "Изменять метаданные можно только у черновика.")

                await cur.execute(
                    "UPDATE revisions SET number = %s, valid_from = %s, valid_to = %s WHERE id = %s",
                    (payload.number, payload.valid_from, payload.valid_to, id),
                )
                await cur.execute("DELETE FROM revision_scopes WHERE revision_id = %s", (id,))
                for sc in payload.scopes:
                    await cur.execute(
                        "INSERT INTO revision_scopes (revision_id, department_id, version_id) VALUES (%s,%s,%s)",
                        (id, sc.department_id, sc.version_id),
                    )
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
        return await load_revision_out(conn, id)


@router.delete("/revisions/{id}", operation_id="deleteRevision", status_code=204)
async def delete_revision(id: IdInt, user: CurrentUser = editor_or_admin) -> Response:
    async with get_conn() as conn:
        col_id = await get_revision_collection_id(conn, id)
        await ensure_collection_access(conn, user, col_id)
        try:
            async with conn.cursor() as cur:
                await cur.execute("SELECT id FROM collections WHERE id = %s FOR UPDATE", (col_id,))
                status, _ = await get_latest_status(conn, id)
                if status != "draft":
                    raise ApiError(409, "immutable_revision", "Удаление доступно только для черновика.")
                await cur.execute("SELECT 1 FROM relations WHERE from_id = %s OR to_id = %s LIMIT 1", (id, id))
                if await cur.fetchone() is not None:
                    raise ApiError(409, "linked_revision", "Нельзя удалить черновик со связями.")
                await cur.execute("DELETE FROM locations WHERE revision_id = %s", (id,))
                await cur.execute("DELETE FROM revision_scopes WHERE revision_id = %s", (id,))
                await cur.execute("DELETE FROM revision_states WHERE revision_id = %s", (id,))
                await cur.execute("DELETE FROM revisions WHERE id = %s", (id,))
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return Response(status_code=204)


@router.post("/revisions/{id}/states", operation_id="transition", response_model=RevisionOut)
async def transition_revision(id: IdInt, payload: TransitionInput, user: CurrentUser = editor_or_admin) -> RevisionOut:
    async with get_conn() as conn:
        col_id = await get_revision_collection_id(conn, id)
        await ensure_collection_access(conn, user, col_id)
        try:
            async with conn.cursor() as cur:
                await cur.execute("SELECT id FROM collections WHERE id = %s FOR UPDATE", (col_id,))
                cur_status, last_eff = await get_latest_status(conn, id)
                if payload.status not in ALLOWED_TRANSITIONS.get(cur_status, set()):
                    raise ApiError(409, "invalid_transition", f"Переход {cur_status} -> {payload.status} запрещён.")
                if payload.effective_at <= last_eff:
                    raise ApiError(
                        422,
                        "non_monotonic_time",
                        "Время следующего события должно строго возрастать.",
                        field="effective_at",
                    )
                if payload.status == "published":
                    await validate_publish_rules(conn, id)
                await cur.execute(
                    "INSERT INTO revision_states (revision_id, effective_at, status) VALUES (%s, %s, %s)",
                    (id, payload.effective_at, payload.status),
                )
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
        return await load_revision_out(conn, id)
