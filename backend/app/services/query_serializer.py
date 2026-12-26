from __future__ import annotations

import psycopg

from app.core.errors import ApiError
from app.schemas.query import (
    AnswerOut,
    ChunkOut,
    CitationOut,
    ContextSchema,
    FailedOut,
    HitOut,
    RefusedOut,
    ResultOut,
    TimingOut,
)
from app.schemas.registry import LocationOut, RelationOut
from app.services.access import load_revisions_map
from app.services.parsers import location_kind_for_filename


async def load_query_result(
    conn: psycopg.AsyncConnection,
    query_id: int,
) -> ResultOut:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT id, asked_at, previous_id, collection_id, department_id, version_id,
                   as_of, build_id, generator_id, question, mode, outcome, reason, answer,
                   search_ms, generation_ms, verification_ms, total_ms
            FROM queries
            WHERE id = %s
            """,
            (query_id,),
        )
        qrow = await cur.fetchone()
    if qrow is None:
        raise ApiError(404, "not_found", "Обращение не найдено.")

    (
        qid, asked_at, previous_id, collection_id, department_id, version_id,
        as_of, build_id, generator_id, question, mode, outcome, reason, answer,
        search_ms, generation_ms, verification_ms, total_ms,
    ) = qrow

    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT h.stage, h.rank, h.score,
                   c.id, c.revision_id, c.build_id, c.layer, c.parent_chunk_id,
                   c.heading, c.start_pos, c.end_pos, c.content
            FROM hits h
            JOIN chunks c ON c.id = h.chunk_id
            WHERE h.query_id = %s
            ORDER BY h.stage, h.rank
            """,
            (qid,),
        )
        hit_rows = await cur.fetchall()

    hits: list[HitOut] = []
    chunk_map: dict[int, ChunkOut] = {}
    top_rev_ids: set[int] = set()
    rel_rev_ids: set[int] = set()
    all_rev_ids: list[int] = []

    for row in hit_rows:
        ch = ChunkOut(
            id=int(row[3]),
            revision_id=int(row[4]),
            build_id=int(row[5]),
            layer=row[6],
            parent_chunk_id=int(row[7]) if row[7] is not None else None,
            heading=row[8],
            start_pos=int(row[9]),
            end_pos=int(row[10]),
            content=str(row[11]),
        )
        chunk_map[ch.id] = ch
        hits.append(HitOut(stage=row[0], rank=int(row[1]), chunk=ch, score=row[2]))
        all_rev_ids.append(ch.revision_id)
        if row[0] == "top":
            top_rev_ids.add(ch.revision_id)
        elif row[0] == "related":
            rel_rev_ids.add(ch.revision_id)

    related_edges: list[RelationOut] = []
    involved = list(top_rev_ids | rel_rev_ids)
    if involved and rel_rev_ids:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, from_id, to_id, kind
                FROM relations
                WHERE kind IN ('supplements', 'restricts')
                  AND from_id = ANY(%s) AND to_id = ANY(%s)
                ORDER BY id
                """,
                (involved, involved),
            )
            related_edges = [
                RelationOut(id=int(r[0]), from_id=int(r[1]), to_id=int(r[2]), kind=r[3])
                for r in await cur.fetchall()
            ]

    rev_map = await load_revisions_map(conn, all_rev_ids)
    related_revisions = [rev_map[rid] for rid in sorted(rel_rev_ids) if rid in rev_map]

    base_kwargs = dict(
        id=int(qid),
        asked_at=asked_at,
        question=str(question),
        previous_id=int(previous_id) if previous_id is not None else None,
        context=ContextSchema(
            collection_id=int(collection_id),
            department_id=int(department_id),
            version_id=int(version_id),
            as_of=as_of,
        ),
        mode=mode,
        build_id=int(build_id) if build_id is not None else None,
        generator_id=int(generator_id) if generator_id is not None else None,
        hits=hits,
        related=related_edges,
        related_revisions=related_revisions,
        timing=TimingOut(
            search_ms=int(search_ms),
            generation_ms=int(generation_ms),
            verification_ms=int(verification_ms),
            total_ms=int(total_ms),
        ),
    )

    if outcome == "refused":
        return RefusedOut(**base_kwargs, outcome="refused", reason=reason)
    if outcome == "error":
        return FailedOut(**base_kwargs, outcome="error", reason=reason)

    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT claim_start, claim_end, chunk_id, start_pos, end_pos
            FROM citations
            WHERE query_id = %s
            ORDER BY claim_start, claim_end, id
            """,
            (qid,),
        )
        cit_rows = await cur.fetchall()

        cit_rev_ids = list({chunk_map[int(r[2])].revision_id for r in cit_rows if int(r[2]) in chunk_map})
        locs_by_rev: dict[int, list[tuple[int, int, int]]] = {}
        if cit_rev_ids:
            await cur.execute(
                """
                SELECT revision_id, ordinal, start_pos, end_pos
                FROM locations
                WHERE revision_id = ANY(%s)
                ORDER BY revision_id, ordinal
                """,
                (cit_rev_ids,),
            )
            for rid, ordn, sp, ep in await cur.fetchall():
                locs_by_rev.setdefault(int(rid), []).append((int(ordn), int(sp), int(ep)))

    citations: list[CitationOut] = []
    for c_start, c_end, cid, s_pos, e_pos in cit_rows:
        ch = chunk_map[int(cid)]
        rev = rev_map[ch.revision_id]
        kind = location_kind_for_filename(rev.filename)
        rel_start = int(s_pos) - ch.start_pos
        rel_end = int(e_pos) - ch.start_pos
        quote = ch.content[rel_start:rel_end]
        matched_locs = [
            LocationOut(ordinal=o, kind=kind, start_pos=ls, end_pos=le)
            for o, ls, le in locs_by_rev.get(rev.id, [])
            if le > int(s_pos) and ls < int(e_pos)
        ]
        citations.append(
            CitationOut(
                claim_start=int(c_start),
                claim_end=int(c_end),
                claim=str(answer)[int(c_start) : int(c_end)],
                revision=rev,
                chunk=ch,
                start_pos=int(s_pos),
                end_pos=int(e_pos),
                quote=quote,
                locations=matched_locs,
            )
        )

    return AnswerOut(**base_kwargs, outcome="answered", answer=str(answer), citations=citations)
