from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Query, Response

from app.core.errors import ApiError
from app.core.security import CurrentUser, get_current_user, require_roles
from app.db.pool import get_conn, raise_pg_api_error
from app.schemas.common import IdInt, NamedInput
from app.schemas.registry import CollectionOut, SourceInput, SourceOut
from app.services.access import ensure_collection_access

router = APIRouter(prefix="/api/v1", tags=["collections"])
editor_or_admin = Depends(require_roles("editor", "admin"))

COLLECTION_SELECT = """
SELECT c.id, c.name, c.profile_id, c.generator_id,
       (SELECT b.id FROM builds b WHERE b.collection_id = c.id AND b.status = 'active' LIMIT 1) AS active_build_id
FROM collections c
"""


def _row_to_collection(row: tuple) -> CollectionOut:
    return CollectionOut(
        id=int(row[0]),
        name=str(row[1]),
        profile_id=int(row[2]) if row[2] is not None else None,
        generator_id=int(row[3]) if row[3] is not None else None,
        active_build_id=int(row[4]) if row[4] is not None else None,
    )


@router.get("/collections", operation_id="listCollection", response_model=list[CollectionOut])
async def list_collections(user: CurrentUser = Depends(get_current_user)) -> list[CollectionOut]:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            if user.role == "admin":
                await cur.execute(f"{COLLECTION_SELECT} ORDER BY c.id")
            else:
                await cur.execute(
                    f"""
                    {COLLECTION_SELECT}
                    JOIN access_grants ag ON ag.collection_id = c.id
                    WHERE ag.user_id = %s
                    ORDER BY c.id
                    """,
                    (user.id,),
                )
            return [_row_to_collection(r) for r in await cur.fetchall()]


@router.post("/collections", operation_id="createCollection", response_model=CollectionOut, status_code=201)
async def create_collection(payload: NamedInput, user: CurrentUser = editor_or_admin) -> CollectionOut:
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "INSERT INTO collections (name) VALUES (%s) RETURNING id, name, profile_id, generator_id",
                    (payload.name,),
                )
                row = await cur.fetchone()
                cid = int(row[0])
                if user.role == "editor":
                    await cur.execute(
                        "INSERT INTO access_grants (user_id, collection_id) VALUES (%s, %s)",
                        (user.id, cid),
                    )
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc, field="name")
    return CollectionOut(id=cid, name=str(row[1]), profile_id=None, generator_id=None, active_build_id=None)


@router.get("/collections/{id}", operation_id="getCollection", response_model=CollectionOut)
async def get_collection(id: IdInt, user: CurrentUser = Depends(get_current_user)) -> CollectionOut:
    async with get_conn() as conn:
        await ensure_collection_access(conn, user, id)
        async with conn.cursor() as cur:
            await cur.execute(f"{COLLECTION_SELECT} WHERE c.id = %s", (id,))
            row = await cur.fetchone()
    if row is None:
        raise ApiError(404, "not_found", "Коллекция не найдена.")
    return _row_to_collection(row)


@router.put("/collections/{id}", operation_id="updateCollection", response_model=CollectionOut)
async def update_collection(id: IdInt, payload: NamedInput, user: CurrentUser = editor_or_admin) -> CollectionOut:
    async with get_conn() as conn:
        await ensure_collection_access(conn, user, id)
        try:
            async with conn.cursor() as cur:
                await cur.execute("UPDATE collections SET name = %s WHERE id = %s", (payload.name, id))
                await cur.execute(f"{COLLECTION_SELECT} WHERE c.id = %s", (id,))
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc, field="name")
    return _row_to_collection(row)


@router.delete("/collections/{id}", operation_id="deleteCollection", status_code=204)
async def delete_collection(id: IdInt, user: CurrentUser = editor_or_admin) -> Response:
    async with get_conn() as conn:
        await ensure_collection_access(conn, user, id)
        try:
            async with conn.cursor() as cur:
                for tbl in ("sources", "builds", "queries"):
                    await cur.execute(f"SELECT 1 FROM {tbl} WHERE collection_id = %s LIMIT 1", (id,))
                    if await cur.fetchone() is not None:
                        raise ApiError(409, "collection_not_empty", "Удаление возможно только для пустой коллекции без истории.")
                await cur.execute("DELETE FROM access_grants WHERE collection_id = %s", (id,))
                await cur.execute("DELETE FROM collections WHERE id = %s", (id,))
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return Response(status_code=204)


@router.get("/sources", operation_id="listSource", response_model=list[SourceOut])
async def list_sources(
    collection_id: IdInt = Query(...),
    user: CurrentUser = editor_or_admin,
) -> list[SourceOut]:
    async with get_conn() as conn:
        await ensure_collection_access(conn, user, collection_id)
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT id, collection_id, name FROM sources WHERE collection_id = %s ORDER BY id",
                (collection_id,),
            )
            return [SourceOut(id=int(r[0]), collection_id=int(r[1]), name=str(r[2])) for r in await cur.fetchall()]


@router.post("/sources", operation_id="createSource", response_model=SourceOut, status_code=201)
async def create_source(payload: SourceInput, user: CurrentUser = editor_or_admin) -> SourceOut:
    async with get_conn() as conn:
        await ensure_collection_access(conn, user, payload.collection_id)
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "INSERT INTO sources (collection_id, name) VALUES (%s, %s) RETURNING id, collection_id, name",
                    (payload.collection_id, payload.name),
                )
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc, field="name")
    return SourceOut(id=int(row[0]), collection_id=int(row[1]), name=str(row[2]))


@router.get("/sources/{id}", operation_id="getSource", response_model=SourceOut)
async def get_source(id: IdInt, user: CurrentUser = editor_or_admin) -> SourceOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT id, collection_id, name FROM sources WHERE id = %s", (id,))
            row = await cur.fetchone()
        if row is None:
            raise ApiError(404, "not_found", "Источник не найден.")
        await ensure_collection_access(conn, user, int(row[1]))
    return SourceOut(id=int(row[0]), collection_id=int(row[1]), name=str(row[2]))


@router.put("/sources/{id}", operation_id="updateSource", response_model=SourceOut)
async def update_source(id: IdInt, payload: SourceInput, user: CurrentUser = editor_or_admin) -> SourceOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT collection_id FROM sources WHERE id = %s", (id,))
            existing = await cur.fetchone()
        if existing is None:
            raise ApiError(404, "not_found", "Источник не найден.")
        col_id = int(existing[0])
        await ensure_collection_access(conn, user, col_id)
        if payload.collection_id != col_id:
            raise ApiError(409, "collection_immutable", "Перенос источника между коллекциями запрещён.", field="collection_id")
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE sources SET name = %s WHERE id = %s RETURNING id, collection_id, name",
                    (payload.name, id),
                )
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc, field="name")
    return SourceOut(id=int(row[0]), collection_id=int(row[1]), name=str(row[2]))


@router.delete("/sources/{id}", operation_id="deleteSource", status_code=204)
async def delete_source(id: IdInt, user: CurrentUser = editor_or_admin) -> Response:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT collection_id FROM sources WHERE id = %s", (id,))
            existing = await cur.fetchone()
        if existing is None:
            raise ApiError(404, "not_found", "Источник не найден.")
        await ensure_collection_access(conn, user, int(existing[0]))
        try:
            async with conn.cursor() as cur:
                await cur.execute("DELETE FROM sources WHERE id = %s", (id,))
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return Response(status_code=204)
