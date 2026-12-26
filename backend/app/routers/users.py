from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Query, Response

from app.core.errors import ApiError
from app.core.security import (
    CurrentUser,
    hash_password,
    normalize_and_validate_email,
    require_roles,
    session_store,
)
from app.db.pool import get_conn, raise_pg_api_error
from app.schemas.common import GrantOut, IdInt, UserCreate, UserEdit, UserOut

router = APIRouter(prefix="/api/v1", tags=["users"])
admin_only = Depends(require_roles("admin"))


def _row_to_user(row: tuple) -> UserOut:
    return UserOut(
        id=int(row[0]),
        email=str(row[1]),
        role=row[2],
        department_id=int(row[3]),
        enabled=bool(row[4]),
    )


@router.get("/users", operation_id="listUser", response_model=list[UserOut])
async def list_users(_: CurrentUser = admin_only) -> list[UserOut]:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT id, email, role, department_id, enabled FROM users ORDER BY id")
            return [_row_to_user(r) for r in await cur.fetchall()]


@router.post("/users", operation_id="createUser", response_model=UserOut, status_code=201)
async def create_user(payload: UserCreate, _: CurrentUser = admin_only) -> UserOut:
    email = normalize_and_validate_email(payload.email)
    pw_hash = hash_password(payload.password)
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO users (email, password_hash, role, department_id, enabled)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id, email, role, department_id, enabled
                    """,
                    (email, pw_hash, payload.role, payload.department_id, payload.enabled),
                )
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return _row_to_user(row)


@router.get("/users/{id}", operation_id="getUser", response_model=UserOut)
async def get_user(id: IdInt, _: CurrentUser = admin_only) -> UserOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT id, email, role, department_id, enabled FROM users WHERE id = %s",
                (id,),
            )
            row = await cur.fetchone()
    if row is None:
        raise ApiError(404, "not_found", "Пользователь не найден.")
    return _row_to_user(row)


@router.put("/users/{id}", operation_id="updateUser", response_model=UserOut)
async def update_user(id: IdInt, payload: UserEdit, _: CurrentUser = admin_only) -> UserOut:
    email = normalize_and_validate_email(payload.email)
    new_hash = hash_password(payload.password) if payload.password is not None else None
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT role, enabled FROM users WHERE id = %s FOR UPDATE",
                    (id,),
                )
                old = await cur.fetchone()
                if old is None:
                    raise ApiError(404, "not_found", "Пользователь не найден.")
                old_role, old_enabled = str(old[0]), bool(old[1])

                if new_hash is not None:
                    await cur.execute(
                        """
                        UPDATE users
                        SET email = %s, password_hash = %s, role = %s, department_id = %s, enabled = %s
                        WHERE id = %s
                        RETURNING id, email, role, department_id, enabled
                        """,
                        (email, new_hash, payload.role, payload.department_id, payload.enabled, id),
                    )
                else:
                    await cur.execute(
                        """
                        UPDATE users
                        SET email = %s, role = %s, department_id = %s, enabled = %s
                        WHERE id = %s
                        RETURNING id, email, role, department_id, enabled
                        """,
                        (email, payload.role, payload.department_id, payload.enabled, id),
                    )
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)

    if new_hash is not None or old_role != payload.role or (old_enabled and not payload.enabled):
        session_store.revoke_user(id)
    return _row_to_user(row)


@router.delete("/users/{id}", operation_id="deleteUser", status_code=204)
async def delete_user(id: IdInt, _: CurrentUser = admin_only) -> Response:
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute("DELETE FROM users WHERE id = %s RETURNING id", (id,))
                row = await cur.fetchone()
            if row is None:
                raise ApiError(404, "not_found", "Пользователь не найден.")
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    session_store.revoke_user(id)
    return Response(status_code=204)


@router.get("/grants", operation_id="grants", response_model=list[GrantOut])
async def list_grants(user_id: IdInt = Query(...), _: CurrentUser = admin_only) -> list[GrantOut]:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "SELECT user_id, collection_id FROM access_grants WHERE user_id = %s ORDER BY collection_id",
                (user_id,),
            )
            return [GrantOut(user_id=int(r[0]), collection_id=int(r[1])) for r in await cur.fetchall()]


@router.put("/grants/{user_id}/{collection_id}", operation_id="grant", status_code=204)
async def grant_access(user_id: IdInt, collection_id: IdInt, _: CurrentUser = admin_only) -> Response:
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute("SELECT 1 FROM users WHERE id = %s", (user_id,))
                if await cur.fetchone() is None:
                    raise ApiError(404, "not_found", "Пользователь не найден.")
                await cur.execute("SELECT 1 FROM collections WHERE id = %s", (collection_id,))
                if await cur.fetchone() is None:
                    raise ApiError(404, "not_found", "Коллекция не найдена.")
                await cur.execute(
                    """
                    INSERT INTO access_grants (user_id, collection_id)
                    VALUES (%s, %s)
                    ON CONFLICT (user_id, collection_id) DO NOTHING
                    """,
                    (user_id, collection_id),
                )
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return Response(status_code=204)


@router.delete("/grants/{user_id}/{collection_id}", operation_id="revoke", status_code=204)
async def revoke_access(user_id: IdInt, collection_id: IdInt, _: CurrentUser = admin_only) -> Response:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                "DELETE FROM access_grants WHERE user_id = %s AND collection_id = %s",
                (user_id, collection_id),
            )
        await conn.commit()
    return Response(status_code=204)
