from __future__ import annotations

import base64
import binascii
import json
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, Query, Response

from app.core.errors import ApiError
from app.core.security import CurrentUser, require_roles
from app.db.pool import get_conn, raise_pg_api_error
from app.schemas.common import Format, IdInt
from app.schemas.reports import RunInfoOut, RunInput, RunOut
from app.services.exporters import format_report_response
from app.services.reports import (
    GAPS_HEADERS,
    REQUESTS_HEADERS,
    VALIDITY_HEADERS,
    build_gaps_report,
    build_requests_report,
    build_validity_report,
)

router = APIRouter(prefix="/api/v1", tags=["reports"])
admin_only = Depends(require_roles("admin"))

REQUIRED_MANIFEST_KEYS = {
    "corpus", "gold", "seed", "order", "code_version", "environment",
    "build_id", "profile", "models", "mode", "prefilter", "graph", "prompt", "parameters",
}


def _decode_utf8_b64(value: str, field: str) -> tuple[bytes, str]:
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ApiError(422, "invalid_base64", "Некорректные данные Base64.", field=field) from exc
    if not raw:
        raise ApiError(422, "empty_file", "Файл не может быть пустым.", field=field)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ApiError(422, "invalid_utf8", "Файл должен быть в кодировке UTF-8.", field=field) from exc
    return raw, text


@router.get("/reports/gaps", operation_id="gaps")
async def report_gaps(
    start: date = Query(...),
    end: date = Query(...),
    department_id: IdInt = Query(...),
    format: Format = Query(default="json"),
    _: CurrentUser = admin_only,
) -> Response:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1 FROM departments WHERE id = %s", (department_id,))
            if await cur.fetchone() is None:
                raise ApiError(404, "not_found", "Подразделение не найдено.", field="department_id")
        items = await build_gaps_report(conn, start, end, department_id)
    return format_report_response(
        items_json=items,
        headers=GAPS_HEADERS,
        fmt=format,
        filename_stem=f"gaps_{department_id}_{start}_{end}",
        sheet_title="Gaps",
    )


@router.get("/reports/requests", operation_id="requests")
async def report_requests(
    start: date = Query(...),
    end: date = Query(...),
    department_id: IdInt = Query(...),
    format: Format = Query(default="json"),
    _: CurrentUser = admin_only,
) -> Response:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1 FROM departments WHERE id = %s", (department_id,))
            if await cur.fetchone() is None:
                raise ApiError(404, "not_found", "Подразделение не найдено.", field="department_id")
        items = await build_requests_report(conn, start, end, department_id)
    return format_report_response(
        items_json=items,
        headers=REQUESTS_HEADERS,
        fmt=format,
        filename_stem=f"requests_{department_id}_{start}_{end}",
        sheet_title="Requests",
    )


@router.get("/reports/validity", operation_id="validity")
async def report_validity(
    collection_id: IdInt = Query(...),
    as_of: date = Query(...),
    format: Format = Query(default="json"),
    _: CurrentUser = admin_only,
) -> Response:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1 FROM collections WHERE id = %s", (collection_id,))
            if await cur.fetchone() is None:
                raise ApiError(404, "not_found", "Коллекция не найдена.", field="collection_id")
        items = await build_validity_report(conn, collection_id, as_of)
    return format_report_response(
        items_json=items,
        headers=VALIDITY_HEADERS,
        fmt=format,
        filename_stem=f"validity_{collection_id}_{as_of}",
        sheet_title="Validity",
    )


@router.post("/runs", operation_id="saveRun", response_model=RunInfoOut, status_code=201)
async def save_run(payload: RunInput, _: CurrentUser = admin_only) -> RunInfoOut:
    manifest_raw, manifest_txt = _decode_utf8_b64(payload.manifest, "manifest")
    results_raw, results_txt = _decode_utf8_b64(payload.results, "results")

    try:
        manifest_obj = json.loads(manifest_txt)
    except json.JSONDecodeError as exc:
        raise ApiError(422, "invalid_manifest", "manifest должен быть валидным JSON.", field="manifest") from exc
    if not isinstance(manifest_obj, dict) or not REQUIRED_MANIFEST_KEYS.issubset(manifest_obj.keys()):
        missing = sorted(REQUIRED_MANIFEST_KEYS - set(manifest_obj.keys())) if isinstance(manifest_obj, dict) else []
        raise ApiError(422, "invalid_manifest", f"В manifest отсутствуют обязательные поля: {missing}", field="manifest")

    lines = [ln for ln in results_txt.splitlines() if ln.strip()]
    if not lines:
        raise ApiError(422, "invalid_results", "results.jsonl не содержит строк.", field="results")
    for idx, ln in enumerate(lines, start=1):
        try:
            obj = json.loads(ln)
            if not isinstance(obj, dict):
                raise ValueError("not object")
        except (json.JSONDecodeError, ValueError) as exc:
            raise ApiError(422, "invalid_results", f"Некорректная JSON-строка в results.jsonl (строка {idx}).", field="results") from exc

    async with get_conn() as conn:
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    INSERT INTO runs (name, started_at, manifest, results)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id, name, started_at
                    """,
                    (payload.name, payload.started_at, manifest_raw, results_raw),
                )
                row = await cur.fetchone()
            await conn.commit()
        except psycopg.Error as exc:
            await conn.rollback()
            raise_pg_api_error(exc, field="name")
    return RunInfoOut(id=int(row[0]), name=str(row[1]), started_at=row[2])


@router.get("/runs", operation_id="runs", response_model=list[RunInfoOut])
async def list_runs(_: CurrentUser = admin_only) -> list[RunInfoOut]:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT id, name, started_at FROM runs ORDER BY started_at DESC, id DESC")
            return [RunInfoOut(id=int(r[0]), name=str(r[1]), started_at=r[2]) for r in await cur.fetchall()]


@router.get("/runs/{id}", operation_id="run", response_model=RunOut)
async def get_run(id: IdInt, _: CurrentUser = admin_only) -> RunOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT id, name, started_at, manifest, results FROM runs WHERE id = %s", (id,))
            row = await cur.fetchone()
    if row is None:
        raise ApiError(404, "not_found", "Прогон эксперимента не найден.")
    return RunOut(
        id=int(row[0]),
        name=str(row[1]),
        started_at=row[2],
        manifest=base64.b64encode(bytes(row[3])).decode("ascii"),
        results=base64.b64encode(bytes(row[4])).decode("ascii"),
    )
