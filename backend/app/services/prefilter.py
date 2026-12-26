from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

import psycopg

from app.core.security import CurrentUser
from app.services.access import perm_day_cutoff


@dataclass(frozen=True)
class ActiveBuildInfo:
    build_id: int
    profile_id: int
    strategy: str
    embedding_model_id: int
    embedding_model_name: str
    embedding_dims: int


@dataclass(frozen=True)
class PrefilterResult:
    build: ActiveBuildInfo | None
    index_missing_reason: str | None
    allowed_revisions: set[int]
    superseded_revisions: set[int]
    collection_valid_revisions: set[int]
    allowed_chunk_ids: list[int]
    search_chunk_ids: list[int]


async def get_active_build(
    conn: psycopg.AsyncConnection,
    collection_id: int,
) -> ActiveBuildInfo | None:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT b.id, b.profile_id, p.strategy, p.embedding_model_id, m.name, m.dimensions
            FROM builds b
            JOIN indexing_profiles p ON p.id = b.profile_id
            JOIN models m ON m.id = p.embedding_model_id
            WHERE b.collection_id = %s AND b.status = 'active'
            LIMIT 1
            """,
            (collection_id,),
        )
        row = await cur.fetchone()
    if row is None:
        return None
    return ActiveBuildInfo(
        build_id=int(row[0]),
        profile_id=int(row[1]),
        strategy=str(row[2]),
        embedding_model_id=int(row[3]),
        embedding_model_name=str(row[4]),
        embedding_dims=int(row[5]),
    )


def prune_orphaned_amendments(
    allowed: set[int],
    amendment_targets: dict[int, set[int]],
) -> set[int]:
    """Iteratively exclude revisions whose outgoing supplements/restricts have no active target in allowed."""
    pruned = set(allowed)
    while True:
        to_remove = {
            rev_id
            for rev_id in pruned
            if rev_id in amendment_targets and not (amendment_targets[rev_id] & pruned)
        }
        if not to_remove:
            return pruned
        pruned -= to_remove


async def compute_prefilter(
    conn: psycopg.AsyncConnection,
    user: CurrentUser,
    *,
    collection_id: int,
    department_id: int,
    version_id: int,
    as_of: date,
    apply_subject_filter: bool = True,
) -> PrefilterResult:
    build = await get_active_build(conn, collection_id)
    if build is None:
        return PrefilterResult(None, "index_unavailable", set(), set(), set(), [], [])

    cutoff: datetime = perm_day_cutoff(as_of)
    async with conn.cursor() as cur:
        # B(c): revisions in collection matching exact (department_id, version_id),
        # period [valid_from, valid_to), and latest state before cutoff == 'published'
        await cur.execute(
            """
            WITH latest_state AS (
                SELECT DISTINCT ON (rs.revision_id) rs.revision_id, rs.status
                FROM revision_states rs
                WHERE rs.effective_at < %s
                ORDER BY rs.revision_id, rs.effective_at DESC
            ),
            in_scope AS (
                SELECT r.id
                FROM revisions r
                JOIN sources s ON s.id = r.source_id
                JOIN revision_scopes sc ON sc.revision_id = r.id
                JOIN latest_state ls ON ls.revision_id = r.id
                WHERE s.collection_id = %s
                  AND sc.department_id = %s
                  AND sc.version_id = %s
                  AND r.valid_from <= %s
                  AND (r.valid_to IS NULL OR %s < r.valid_to)
                  AND ls.status = 'published'
            ),
            superseded AS (
                SELECT DISTINCT rel.to_id AS id
                FROM relations rel
                JOIN revisions src ON src.id = rel.from_id
                JOIN sources s ON s.id = src.source_id
                JOIN revision_scopes sc_from ON sc_from.revision_id = rel.from_id
                     AND sc_from.department_id = %s AND sc_from.version_id = %s
                JOIN revision_scopes sc_to ON sc_to.revision_id = rel.to_id
                     AND sc_to.department_id = %s AND sc_to.version_id = %s
                WHERE rel.kind = 'supersedes'
                  AND s.collection_id = %s
                  AND src.valid_from <= %s
                  AND EXISTS (
                      SELECT 1 FROM revision_states rs
                      WHERE rs.revision_id = src.id
                        AND rs.status = 'published'
                        AND rs.effective_at < %s
                  )
            )
            SELECT i.id, (sup.id IS NOT NULL) AS is_superseded
            FROM in_scope i
            LEFT JOIN superseded sup ON sup.id = i.id
            """,
            (
                cutoff,
                collection_id,
                department_id,
                version_id,
                as_of,
                as_of,
                department_id,
                version_id,
                department_id,
                version_id,
                collection_id,
                as_of,
                cutoff,
            ),
        )
        rows = await cur.fetchall()

    collection_valid = {int(r[0]) for r in rows}
    superseded = {int(r[0]) for r in rows if r[1]}
    allowed = collection_valid - superseded

    if allowed:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT from_id, to_id
                FROM relations
                WHERE from_id = ANY(%s)
                  AND kind IN ('supplements', 'restricts')
                """,
                (list(allowed),),
            )
            amendment_targets: dict[int, set[int]] = {}
            for f_id, t_id in await cur.fetchall():
                amendment_targets.setdefault(int(f_id), set()).add(int(t_id))
        if amendment_targets:
            allowed = prune_orphaned_amendments(allowed, amendment_targets)

    if not allowed and apply_subject_filter:
        return PrefilterResult(build, None, set(), superseded, collection_valid, [], [])

    if allowed:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT DISTINCT revision_id
                FROM chunks
                WHERE build_id = %s AND revision_id = ANY(%s)
                """,
                (build.build_id, list(allowed)),
            )
            indexed_revs = {int(r[0]) for r in await cur.fetchall()}

        if not allowed.issubset(indexed_revs):
            return PrefilterResult(build, "index_unavailable", allowed, superseded, collection_valid, [], [])

    async with conn.cursor() as cur:
        if allowed:
            await cur.execute(
                """
                SELECT id
                FROM chunks
                WHERE build_id = %s
                  AND revision_id = ANY(%s)
                  AND layer IN ('single', 'child')
                ORDER BY id
                """,
                (build.build_id, list(allowed)),
            )
            allowed_chunk_ids = [int(r[0]) for r in await cur.fetchall()]
        else:
            allowed_chunk_ids = []

        if apply_subject_filter:
            search_chunk_ids = allowed_chunk_ids
        else:
            await cur.execute(
                """
                WITH cur_state AS (
                    SELECT DISTINCT ON (rs.revision_id) rs.revision_id, rs.status
                    FROM revision_states rs
                    ORDER BY rs.revision_id, rs.effective_at DESC
                )
                SELECT c.id
                FROM chunks c
                JOIN revisions r ON r.id = c.revision_id
                JOIN sources s ON s.id = r.source_id
                JOIN cur_state cs ON cs.revision_id = r.id
                WHERE c.build_id = %s
                  AND s.collection_id = %s
                  AND c.layer IN ('single', 'child')
                  AND cs.status IN ('published', 'archived')
                  AND NOT (r.id = ANY(%s))
                ORDER BY c.id
                """,
                (build.build_id, collection_id, list(superseded)),
            )
            search_chunk_ids = [int(r[0]) for r in await cur.fetchall()]

    return PrefilterResult(build, None, allowed, superseded, collection_valid, allowed_chunk_ids, search_chunk_ids)
