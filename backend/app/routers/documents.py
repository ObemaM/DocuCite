from __future__ import annotations

import json
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from pydantic import TypeAdapter, ValidationError

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import CurrentUser, get_current_user, require_roles
from app.db.pool import get_conn
from app.routers.revisions import insert_draft_revision
from app.schemas.common import ErrorSchema, IdInt
from app.schemas.query import ChunkOut
from app.schemas.registry import (
    DocumentOut,
    ImportedOut,
    ImportResultOut,
    LocationOut,
    MetadataInput,
    RejectedOut,
    TransitionInput,
)
from app.services.access import ensure_employee_citation_access, load_revision_out
from app.services.parsers import location_kind_for_filename

router = APIRouter(prefix="/api/v1", tags=["documents"])
editor_or_admin = Depends(require_roles("editor", "admin"))
_manifest_adapter = TypeAdapter(list[MetadataInput])


@router.get("/revisions/{id}/text", operation_id="document", response_model=DocumentOut)
async def get_document_text(
    id: IdInt,
    query_id: IdInt | None = Query(default=None),
    user: CurrentUser = Depends(get_current_user),
) -> DocumentOut:
    async with get_conn() as conn:
        await ensure_employee_citation_access(conn, user, revision_id=id, chunk_id=None, query_id=query_id)
        rev = await load_revision_out(conn, id)
        kind = location_kind_for_filename(rev.filename)
        async with conn.cursor() as cur:
            await cur.execute("SELECT body FROM revisions WHERE id = %s", (id,))
            body = str((await cur.fetchone())[0])
            await cur.execute(
                "SELECT ordinal, start_pos, end_pos FROM locations WHERE revision_id = %s ORDER BY ordinal",
                (id,),
            )
            locs = [
                LocationOut(ordinal=int(r[0]), kind=kind, start_pos=int(r[1]), end_pos=int(r[2]))
                for r in await cur.fetchall()
            ]
            await cur.execute(
                "SELECT status, effective_at FROM revision_states WHERE revision_id = %s ORDER BY effective_at ASC",
                (id,),
            )
            hist = [TransitionInput(status=r[0], effective_at=r[1]) for r in await cur.fetchall()]
    return DocumentOut(revision=rev, body=body, locations=locs, history=hist)


@router.get("/revisions/{id}/original", operation_id="original")
async def download_original(
    id: IdInt,
    query_id: IdInt | None = Query(default=None),
    user: CurrentUser = Depends(get_current_user),
) -> Response:
    async with get_conn() as conn:
        await ensure_employee_citation_access(conn, user, revision_id=id, chunk_id=None, query_id=query_id)
        async with conn.cursor() as cur:
            await cur.execute("SELECT filename, original FROM revisions WHERE id = %s", (id,))
            row = await cur.fetchone()
    if row is None:
        raise ApiError(404, "not_found", "Редакция не найдена.")
    filename = str(row[0])
    content = bytes(row[1])
    ascii_fallback = filename.encode("ascii", "ignore").decode("ascii").replace('"', "") or "original"
    encoded = quote(filename, safe="")
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded}'
        },
    )


@router.get("/chunks/{id}", operation_id="fragment", response_model=ChunkOut)
async def get_fragment(
    id: IdInt,
    query_id: IdInt | None = Query(default=None),
    user: CurrentUser = Depends(get_current_user),
) -> ChunkOut:
    async with get_conn() as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, revision_id, build_id, layer, parent_chunk_id, heading, start_pos, end_pos, content
                FROM chunks WHERE id = %s
                """,
                (id,),
            )
            row = await cur.fetchone()
        if row is None:
            raise ApiError(404, "not_found", "Фрагмент не найден.")
        await ensure_employee_citation_access(
            conn, user, revision_id=int(row[1]), chunk_id=id, query_id=query_id, allow_hit=True
        )
    return ChunkOut(
        id=int(row[0]),
        revision_id=int(row[1]),
        build_id=int(row[2]),
        layer=row[3],
        parent_chunk_id=int(row[4]) if row[4] is not None else None,
        heading=row[5],
        start_pos=int(row[6]),
        end_pos=int(row[7]),
        content=str(row[8]),
    )


@router.post("/imports", operation_id="batchImport", response_model=list[ImportResultOut])
async def batch_import(
    files: list[UploadFile] = File(...),
    manifest: str = Form(...),
    user: CurrentUser = editor_or_admin,
) -> list[ImportResultOut]:
    settings = get_settings()
    if not files or len(files) > settings.max_batch_files:
        raise ApiError(422, "invalid_batch", f"Число файлов должно быть от 1 до {settings.max_batch_files}.", field="files")
    try:
        raw_manifest = json.loads(manifest)
        entries = _manifest_adapter.validate_python(raw_manifest)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ApiError(422, "invalid_manifest", f"Некорректный JSON-манифест: {exc}", field="manifest") from exc

    if len(entries) != len(files):
        raise ApiError(
            422,
            "manifest_mismatch",
            "Число элементов manifest должно совпадать с числом файлов.",
            field="manifest",
        )

    results: list[ImportResultOut] = []
    for upload, meta in zip(files, entries):
        fname = (upload.filename or "unnamed").strip() or "unnamed"
        raw_bytes = await upload.read()
        try:
            async with get_conn() as conn:
                rev = await insert_draft_revision(conn, user, meta, fname, raw_bytes)
            results.append(ImportedOut(filename=rev.filename, revision=rev))
        except ApiError as exc:
            err = ErrorSchema(
                code=exc.code,
                message=exc.message,
                field=exc.field,
                filename=exc.filename or fname,
            )
            results.append(RejectedOut(filename=fname, error=err))
    return results
