from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, Response

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import CurrentUser, get_current_user, require_roles
from app.db.pool import get_conn, raise_pg_api_error
from app.schemas.common import IdInt, ModelOut, NamedInput, NamedOut
from app.services.lm_studio import infer_model_kind, list_live_models, probe_embedding_model

router = APIRouter(prefix="/api/v1", tags=["dictionaries"])
admin_only = Depends(require_roles("admin"))


@router.get("/models", operation_id="models", response_model=list[ModelOut])
async def list_models(_: CurrentUser = admin_only) -> list[ModelOut]:
    settings = get_settings()
    reachable, live_names = await list_live_models()
    live_set = set(live_names) if reachable else set()

    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT id, name, kind, dimensions FROM models ORDER BY id")
            known = {str(r[1]): (int(r[0]), str(r[2]), r[3]) for r in await cur.fetchall()}

            for name in live_names:
                if name in known:
                    continue
                kind = infer_model_kind(name)
                dims: int | None = None
                if kind == "embedding":
                    try:
                        dims = await probe_embedding_model(name)
                    except Exception:
                        continue
                try:
                    await cur.execute(
                        "INSERT INTO models (name, kind, dimensions) VALUES (%s, %s, %s) RETURNING id",
                        (name, kind, dims),
                    )
                    new_id = int((await cur.fetchone())[0])
                    known[name] = (new_id, kind, dims)
                except psycopg.Error:
                    await conn.rollback()

            if settings.enable_cpu_reranker and settings.cpu_reranker_name not in known:
                try:
                    await cur.execute(
                        "INSERT INTO models (name, kind, dimensions) VALUES (%s, 'reranker', NULL) RETURNING id",
                        (settings.cpu_reranker_name,),
                    )
                    known[settings.cpu_reranker_name] = (int((await cur.fetchone())[0]), "reranker", None)
                except psycopg.Error:
                    await conn.rollback()

            await conn.commit()

            await cur.execute("SELECT id, name, kind, dimensions FROM models ORDER BY id")
            rows = await cur.fetchall()

    out: list[ModelOut] = []
    for mid, mname, mkind, mdims in rows:
        avail = (str(mname) in live_set) or (
            settings.enable_cpu_reranker and str(mname) == settings.cpu_reranker_name
        )
        out.append(
            ModelOut(
                id=int(mid),
                name=str(mname),
                kind=mkind,
                dimensions=int(mdims) if mdims is not None else None,
                available=avail,
            )
        )
    return out


@router.get("/departments", operation_id="listDepartment", response_model=list[NamedOut])
async def list_departments(user: CurrentUser = Depends(get_current_user)) -> list[NamedOut]:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            if user.role == "employee":
                await cur.execute("SELECT id, name FROM departments WHERE id = %s", (user.department_id,))
            else:
                await cur.execute("SELECT id, name FROM departments ORDER BY id")
            return [NamedOut(id=int(r[0]), name=str(r[1])) for r in await cur.fetchall()]


@router.post("/departments", operation_id="createDepartment", response_model=NamedOut, status_code=201)
async def create_department(payload: NamedInput, _: CurrentUser = admin_only) -> NamedOut:
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute("INSERT INTO departments (name) VALUES (%s) RETURNING id, name", (payload.name,))
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc, field="name")
    return NamedOut(id=int(row[0]), name=str(row[1]))


@router.get("/departments/{id}", operation_id="getDepartment", response_model=NamedOut)
async def get_department(id: IdInt, user: CurrentUser = Depends(get_current_user)) -> NamedOut:
    if user.role == "employee" and id != user.department_id:
        raise ApiError(403, "forbidden", "Сотруднику доступно только собственное подразделение.")
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT id, name FROM departments WHERE id = %s", (id,))
            row = await cur.fetchone()
    if row is None:
        raise ApiError(404, "not_found", "Подразделение не найдено.")
    return NamedOut(id=int(row[0]), name=str(row[1]))


@router.put("/departments/{id}", operation_id="updateDepartment", response_model=NamedOut)
async def update_department(id: IdInt, payload: NamedInput, _: CurrentUser = admin_only) -> NamedOut:
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE departments SET name = %s WHERE id = %s RETURNING id, name",
                    (payload.name, id),
                )
                row = await cur.fetchone()
            if row is None:
                raise ApiError(404, "not_found", "Подразделение не найдено.")
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc, field="name")
    return NamedOut(id=int(row[0]), name=str(row[1]))


@router.delete("/departments/{id}", operation_id="deleteDepartment", status_code=204)
async def delete_department(id: IdInt, _: CurrentUser = admin_only) -> Response:
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute("DELETE FROM departments WHERE id = %s RETURNING id", (id,))
                row = await cur.fetchone()
            if row is None:
                raise ApiError(404, "not_found", "Подразделение не найдено.")
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return Response(status_code=204)


@router.get("/software-versions", operation_id="listVersion", response_model=list[NamedOut])
async def list_versions(_: CurrentUser = Depends(get_current_user)) -> list[NamedOut]:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT id, name FROM software_versions ORDER BY id")
            return [NamedOut(id=int(r[0]), name=str(r[1])) for r in await cur.fetchall()]


@router.post("/software-versions", operation_id="createVersion", response_model=NamedOut, status_code=201)
async def create_version(payload: NamedInput, _: CurrentUser = admin_only) -> NamedOut:
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute("INSERT INTO software_versions (name) VALUES (%s) RETURNING id, name", (payload.name,))
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc, field="name")
    return NamedOut(id=int(row[0]), name=str(row[1]))


@router.get("/software-versions/{id}", operation_id="getVersion", response_model=NamedOut)
async def get_version(id: IdInt, _: CurrentUser = Depends(get_current_user)) -> NamedOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT id, name FROM software_versions WHERE id = %s", (id,))
            row = await cur.fetchone()
    if row is None:
        raise ApiError(404, "not_found", "Версия ПО не найдена.")
    return NamedOut(id=int(row[0]), name=str(row[1]))


@router.put("/software-versions/{id}", operation_id="updateVersion", response_model=NamedOut)
async def update_version(id: IdInt, payload: NamedInput, _: CurrentUser = admin_only) -> NamedOut:
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "UPDATE software_versions SET name = %s WHERE id = %s RETURNING id, name",
                    (payload.name, id),
                )
                row = await cur.fetchone()
            if row is None:
                raise ApiError(404, "not_found", "Версия ПО не найдена.")
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc, field="name")
    return NamedOut(id=int(row[0]), name=str(row[1]))


@router.delete("/software-versions/{id}", operation_id="deleteVersion", status_code=204)
async def delete_version(id: IdInt, _: CurrentUser = admin_only) -> Response:
    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute("DELETE FROM software_versions WHERE id = %s RETURNING id", (id,))
                row = await cur.fetchone()
            if row is None:
                raise ApiError(404, "not_found", "Версия ПО не найдена.")
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc)
    return Response(status_code=204)
