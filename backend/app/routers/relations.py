from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Query, Response

from app.core.errors import ApiError
from app.core.security import CurrentUser, require_roles
from app.db.pool import get_conn, raise_pg_api_error
from app.schemas.common import IdInt
from app.schemas.registry import RelationInput, RelationOut
from app.services.access import (
    ensure_collection_access,
    get_latest_status,
    get_revision_collection_id,
)

router = APIRouter(prefix="/api/v1", tags=["relations"])
editor_or_admin = Depends(require_roles("editor", "admin"))


@router.get("/relations", operation_id="listRelation", response_model=list[RelationOut])
async def list_relations(
    revision_id: IdInt = Query(...),
    user: CurrentUser = editor_or_admin,
) -> list[RelationOut]:
    async with get_conn() as conn:
        col_id = await get_revision_collection_id(conn, revision_id)
        await ensure_collection_access(conn, user, col_id)
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, from_id, to_id, kind
                FROM relations
                WHERE from_id = %s OR to_id = %s
                ORDER BY id
                """,
                (revision_id, revision_id),
            )
            return [
                RelationOut(id=int(r[0]), from_id=int(r[1]), to_id=int(r[2]), kind=r[3])
                for r in await cur.fetchall()
            ]


@router.post("/relations", operation_id="createRelation", response_model=RelationOut, status_code=201)
async def create_relation(payload: RelationInput, user: CurrentUser = editor_or_admin) -> RelationOut:
    async with get_conn() as conn:
        col_from = await get_revision_collection_id(conn, payload.from_id)
        col_to = await get_revision_collection_id(conn, payload.to_id)
        await ensure_collection_access(conn, user, col_from)
        if col_from != col_to:
            raise ApiError(409, "different_collections", "Связь допустима только между редакциями одной коллекции.")
        try:
            async with conn.cursor() as cur:
                await cur.execute("SELECT id FROM collections WHERE id = %s FOR UPDATE", (col_from,))
                from_status, _ = await get_latest_status(conn, payload.from_id)
                if from_status != "draft":
                    raise ApiError(409, "immutable_revision", "Добавлять связи можно только к исходящему черновику.")
                await cur.execute(
                    """
                    INSERT INTO relations (from_id, to_id, kind)
                    VALUES (%s, %s, %s)
                    RETURNING id, from_id, to_id, kind
                    """,
                    (payload.from_id, payload.to_id, payload.kind),
                )
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return RelationOut(id=int(row[0]), from_id=int(row[1]), to_id=int(row[2]), kind=row[3])


@router.get("/relations/{id}", operation_id="getRelation", response_model=RelationOut)
async def get_relation(id: IdInt, user: CurrentUser = editor_or_admin) -> RelationOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT id, from_id, to_id, kind FROM relations WHERE id = %s", (id,))
            row = await cur.fetchone()
        if row is None:
            raise ApiError(404, "not_found", "Связь не найдена.")
        col_id = await get_revision_collection_id(conn, int(row[1]))
        await ensure_collection_access(conn, user, col_id)
    return RelationOut(id=int(row[0]), from_id=int(row[1]), to_id=int(row[2]), kind=row[3])


@router.put("/relations/{id}", operation_id="updateRelation", response_model=RelationOut)
async def update_relation(id: IdInt, payload: RelationInput, user: CurrentUser = editor_or_admin) -> RelationOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT from_id, to_id FROM relations WHERE id = %s", (id,))
            existing = await cur.fetchone()
        if existing is None:
            raise ApiError(404, "not_found", "Связь не найдена.")
        old_from, old_to = int(existing[0]), int(existing[1])
        col_id = await get_revision_collection_id(conn, old_from)
        await ensure_collection_access(conn, user, col_id)
        if payload.from_id != old_from or payload.to_id != old_to:
            raise ApiError(409, "endpoints_immutable", "Изменение концов связи запрещено.")
        try:
            async with conn.cursor() as cur:
                await cur.execute("SELECT id FROM collections WHERE id = %s FOR UPDATE", (col_id,))
                from_status, _ = await get_latest_status(conn, old_from)
                if from_status != "draft":
                    raise ApiError(409, "immutable_revision", "Изменять связи можно только у исходящего черновика.")
                await cur.execute(
                    "UPDATE relations SET kind = %s WHERE id = %s RETURNING id, from_id, to_id, kind",
                    (payload.kind, id),
                )
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return RelationOut(id=int(row[0]), from_id=int(row[1]), to_id=int(row[2]), kind=row[3])


@router.delete("/relations/{id}", operation_id="deleteRelation", status_code=204)
async def delete_relation(id: IdInt, user: CurrentUser = editor_or_admin) -> Response:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT from_id FROM relations WHERE id = %s", (id,))
            existing = await cur.fetchone()
        if existing is None:
            raise ApiError(404, "not_found", "Связь не найдена.")
        old_from = int(existing[0])
        col_id = await get_revision_collection_id(conn, old_from)
        await ensure_collection_access(conn, user, col_id)
        try:
            async with conn.cursor() as cur:
                await cur.execute("SELECT id FROM collections WHERE id = %s FOR UPDATE", (col_id,))
                from_status, _ = await get_latest_status(conn, old_from)
                if from_status != "draft":
                    raise ApiError(409, "immutable_revision", "Удалять связи можно только у исходящего черновика.")
                await cur.execute("DELETE FROM relations WHERE id = %s", (id,))
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return Response(status_code=204)
