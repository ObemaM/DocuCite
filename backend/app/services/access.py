from __future__ import annotations

from datetime import date, datetime, timedelta

import psycopg

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import CurrentUser
from app.schemas.registry import RevisionOut, ScopeSchema


def perm_day_cutoff(as_of: date) -> datetime:
    tz = get_settings().tz
    return datetime(as_of.year, as_of.month, as_of.day, tzinfo=tz) + timedelta(days=1)


async def ensure_collection_access(
    conn: psycopg.AsyncConnection,
    user: CurrentUser,
    collection_id: int,
) -> None:
    async with conn.cursor() as cur:
        await cur.execute("SELECT id FROM collections WHERE id = %s", (collection_id,))
        if await cur.fetchone() is None:
            raise ApiError(404, "not_found", "Коллекция не найдена.")
        if user.role == "admin":
            return
        await cur.execute(
            "SELECT 1 FROM access_grants WHERE user_id = %s AND collection_id = %s",
            (user.id, collection_id),
        )
        if await cur.fetchone() is None:
            raise ApiError(403, "forbidden", "Нет доступа к указанной коллекции.")


async def get_revision_collection_id(conn: psycopg.AsyncConnection, revision_id: int) -> int:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT s.collection_id
            FROM revisions r
            JOIN sources s ON s.id = r.source_id
            WHERE r.id = %s
            """,
            (revision_id,),
        )
        row = await cur.fetchone()
    if row is None:
        raise ApiError(404, "not_found", "Редакция не найдена.")
    return int(row[0])


async def get_latest_status(
    conn: psycopg.AsyncConnection,
    revision_id: int,
    cutoff: datetime | None = None,
) -> tuple[str, datetime]:
    async with conn.cursor() as cur:
        if cutoff is None:
            await cur.execute(
                """
                SELECT status, effective_at
                FROM revision_states
                WHERE revision_id = %s
                ORDER BY effective_at DESC
                LIMIT 1
                """,
                (revision_id,),
            )
        else:
            await cur.execute(
                """
                SELECT status, effective_at
                FROM revision_states
                WHERE revision_id = %s AND effective_at < %s
                ORDER BY effective_at DESC
                LIMIT 1
                """,
                (revision_id, cutoff),
            )
        row = await cur.fetchone()
    if row is None:
        raise ApiError(404, "not_found", "История статусов редакции отсутствует.")
    return str(row[0]), row[1]


async def load_revisions_map(
    conn: psycopg.AsyncConnection,
    revision_ids: list[int],
) -> dict[int, RevisionOut]:
    if not revision_ids:
        return {}
    unique_ids = list(dict.fromkeys(revision_ids))
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT r.id, r.source_id, r.number, r.valid_from, r.valid_to, r.filename,
                   (SELECT rs.status FROM revision_states rs
                    WHERE rs.revision_id = r.id
                    ORDER BY rs.effective_at DESC LIMIT 1) AS status
            FROM revisions r
            WHERE r.id = ANY(%s)
            """,
            (unique_ids,),
        )
        rows = await cur.fetchall()
        await cur.execute(
            """
            SELECT revision_id, department_id, version_id
            FROM revision_scopes
            WHERE revision_id = ANY(%s)
            ORDER BY department_id, version_id
            """,
            (unique_ids,),
        )
        scope_rows = await cur.fetchall()

    scopes_by_rev: dict[int, list[ScopeSchema]] = {rid: [] for rid in unique_ids}
    for rev_id, dept_id, ver_id in scope_rows:
        scopes_by_rev.setdefault(rev_id, []).append(
            ScopeSchema(department_id=dept_id, version_id=ver_id)
        )

    out: dict[int, RevisionOut] = {}
    for row in rows:
        out[row[0]] = RevisionOut(
            id=row[0],
            source_id=row[1],
            number=row[2],
            valid_from=row[3],
            valid_to=row[4],
            scopes=scopes_by_rev.get(row[0], []),
            filename=row[5],
            status=row[6] or "draft",
        )
    return out


async def load_revision_out(conn: psycopg.AsyncConnection, revision_id: int) -> RevisionOut:
    items = await load_revisions_map(conn, [revision_id])
    rev = items.get(revision_id)
    if rev is None:
        raise ApiError(404, "not_found", "Редакция не найдена.")
    return rev


async def ensure_employee_citation_access(
    conn: psycopg.AsyncConnection,
    user: CurrentUser,
    *,
    revision_id: int,
    chunk_id: int | None,
    query_id: int | None,
    allow_hit: bool = False,
) -> None:
    collection_id = await get_revision_collection_id(conn, revision_id)
    if user.role == "admin":
        return
    await ensure_collection_access(conn, user, collection_id)
    if user.role == "editor":
        return

    if query_id is None:
        raise ApiError(403, "forbidden", "Сотруднику требуется query_id с выданной опорой.")

    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT user_id, collection_id, department_id, version_id FROM queries WHERE id = %s",
            (query_id,),
        )
        qrow = await cur.fetchone()
        if qrow is None or qrow[0] != user.id:
            raise ApiError(403, "forbidden", "Обращение не принадлежит текущему пользователю.")
        if qrow[1] != collection_id or qrow[2] != user.department_id:
            raise ApiError(403, "forbidden", "Утрачено право доступа к подразделению или коллекции обращения.")

        await cur.execute(
            """
            SELECT 1 FROM revision_scopes
            WHERE revision_id = %s AND department_id = %s AND version_id = %s
            """,
            (revision_id, user.department_id, qrow[3]),
        )
        if await cur.fetchone() is None:
            raise ApiError(403, "forbidden", "Редакция не относится к подразделению сотрудника.")

        if chunk_id is not None:
            await cur.execute(
                "SELECT 1 FROM citations WHERE query_id = %s AND chunk_id = %s",
                (query_id, chunk_id),
            )
            found = await cur.fetchone() is not None
            if not found and allow_hit:
                await cur.execute(
                    "SELECT 1 FROM hits WHERE query_id = %s AND chunk_id = %s",
                    (query_id, chunk_id),
                )
                found = await cur.fetchone() is not None
            if not found:
                raise ApiError(403, "forbidden", "Фрагмент не входит в выдачу указанного обращения.")
        else:
            await cur.execute(
                """
                SELECT 1
                FROM citations ci
                JOIN chunks ch ON ch.id = ci.chunk_id
                WHERE ci.query_id = %s AND ch.revision_id = %s
                """,
                (query_id, revision_id),
            )
            if await cur.fetchone() is None:
                raise ApiError(403, "forbidden", "Редакция не цитируется в указанном обращении.")


async def validate_publish_rules(
    conn: psycopg.AsyncConnection,
    revision_id: int,
) -> None:
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT source_id, valid_from, valid_to FROM revisions WHERE id = %s",
            (revision_id,),
        )
        rrow = await cur.fetchone()
        if rrow is None:
            raise ApiError(404, "not_found", "Редакция не найдена.")
        source_id, valid_from, valid_to = rrow

        await cur.execute(
            "SELECT department_id, version_id FROM revision_scopes WHERE revision_id = %s",
            (revision_id,),
        )
        scopes = await cur.fetchall()
        if not scopes:
            raise ApiError(409, "empty_scopes", "Для публикации требуется хотя бы одна пара применимости.")

        await cur.execute(
            """
            SELECT rel.to_id,
                   (SELECT rs.status FROM revision_states rs
                    WHERE rs.revision_id = rel.to_id
                    ORDER BY rs.effective_at DESC LIMIT 1) AS target_status
            FROM relations rel
            WHERE rel.from_id = %s
            """,
            (revision_id,),
        )
        for _to_id, target_status in await cur.fetchall():
            if target_status == "draft":
                raise ApiError(
                    409,
                    "unpublished_target",
                    "Родительская редакция поправки должна быть опубликована до публикации поправки.",
                )

        await cur.execute(
            """
            SELECT DISTINCT o.id
            FROM revisions o
            JOIN revision_scopes os ON os.revision_id = o.id
            JOIN revision_scopes ms ON ms.revision_id = %s
                 AND ms.department_id = os.department_id
                 AND ms.version_id = os.version_id
            WHERE o.source_id = %s
              AND o.id <> %s
              AND (SELECT rs.status FROM revision_states rs
                   WHERE rs.revision_id = o.id
                   ORDER BY rs.effective_at DESC LIMIT 1) IN ('published', 'archived')
              AND o.valid_from < COALESCE(%s::date, 'infinity'::date)
              AND %s::date < COALESCE(o.valid_to, 'infinity'::date)
              AND NOT EXISTS (
                  SELECT 1 FROM relations rel
                  WHERE rel.from_id = %s AND rel.to_id = o.id AND rel.kind = 'supersedes'
              )
            """,
            (revision_id, source_id, revision_id, valid_to, valid_from, revision_id),
        )
        if await cur.fetchone() is not None:
            raise ApiError(
                409,
                "overlapping_revision",
                "Пересечение периода действия с другой редакцией того же источника требует явной связи supersedes.",
            )
