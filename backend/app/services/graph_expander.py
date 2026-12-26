from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import psycopg

from app.core.config import get_settings
from app.schemas.registry import RelationOut
from app.services.chunking import count_tokens
from app.services.prefilter import ActiveBuildInfo, PrefilterResult


@dataclass(frozen=True)
class ExpansionResult:
    related_chunk_ids: list[int]
    context_chunk_ids: list[int]
    relations: list[RelationOut]
    related_revision_ids: list[int]
    refusal_reason: str | None


async def expand_and_pack(
    conn: psycopg.AsyncConnection,
    build: ActiveBuildInfo,
    prefilter: PrefilterResult,
    top_chunk_ids: list[int],
    *,
    collection_id: int,
    department_id: int,
    version_id: int,
    expand_graph: bool = True,
) -> ExpansionResult:
    if not top_chunk_ids:
        return ExpansionResult([], [], [], [], "insufficient")

    settings = get_settings()
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT id, revision_id, layer, parent_chunk_id, content FROM chunks WHERE id = ANY(%s)",
            (top_chunk_ids,),
        )
        chunk_rows = {int(r[0]): (int(r[1]), str(r[2]), r[3], str(r[4])) for r in await cur.fetchall()}

    base_rev_ids: list[int] = []
    for cid in top_chunk_ids:
        if cid in chunk_rows:
            rid = chunk_rows[cid][0]
            if rid not in base_rev_ids:
                base_rev_ids.append(rid)

    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT rel.id, rel.from_id, rel.to_id, rel.kind
            FROM relations rel
            JOIN revisions rf ON rf.id = rel.from_id
            JOIN sources sf ON sf.id = rf.source_id
            WHERE sf.collection_id = %s
              AND rel.kind IN ('supplements', 'restricts')
            ORDER BY rel.id
            """,
            (collection_id,),
        )
        all_edges = [RelationOut(id=int(r[0]), from_id=int(r[1]), to_id=int(r[2]), kind=str(r[3])) for r in await cur.fetchall()]

    incoming: dict[int, list[RelationOut]] = {}
    outgoing: dict[int, list[RelationOut]] = {}
    for edge in all_edges:
        incoming.setdefault(edge.to_id, []).append(edge)
        outgoing.setdefault(edge.from_id, []).append(edge)

    used_edges: list[RelationOut] = []
    seen_edge_ids: set[int] = set()
    restrict_revs: list[int] = []
    supplement_revs: list[int] = []
    base_extra_revs: list[int] = []

    if expand_graph:
        visited: set[int] = set(base_rev_ids)
        queue: deque[int] = deque(base_rev_ids)
        while queue:
            cur_rev = queue.popleft()
            for edge in incoming.get(cur_rev, []):
                src_rev = edge.from_id
                if src_rev in prefilter.superseded_revisions:
                    continue
                if edge.kind == "restricts" and src_rev not in prefilter.allowed_revisions:
                    if src_rev in prefilter.collection_valid_revisions:
                        return ExpansionResult([], [], [], [], "blocked")
                    continue
                if src_rev not in prefilter.allowed_revisions:
                    continue
                if edge.id not in seen_edge_ids:
                    seen_edge_ids.add(edge.id)
                    used_edges.append(edge)
                if src_rev not in visited:
                    visited.add(src_rev)
                    queue.append(src_rev)
                    if edge.kind == "restricts":
                        restrict_revs.append(src_rev)
                    else:
                        supplement_revs.append(src_rev)

            for edge in outgoing.get(cur_rev, []):
                tgt_rev = edge.to_id
                if tgt_rev not in prefilter.allowed_revisions:
                    continue
                if edge.id not in seen_edge_ids:
                    seen_edge_ids.add(edge.id)
                    used_edges.append(edge)
                if tgt_rev not in visited:
                    visited.add(tgt_rev)
                    queue.append(tgt_rev)
                    base_extra_revs.append(tgt_rev)

    # A hit on a heading does not cover the operative clauses of a linked text.
    for edge in used_edges:
        if edge.to_id not in base_extra_revs:
            base_extra_revs.append(edge.to_id)
        group = restrict_revs if edge.kind == "restricts" else supplement_revs
        if edge.from_id not in group:
            group.append(edge.from_id)
    related_revs = list(dict.fromkeys(base_extra_revs + restrict_revs + supplement_revs))

    # Map top chunks to context chunks (parent for parent_child)
    mandatory_cids: list[int] = []
    for cid in top_chunk_ids:
        row = chunk_rows.get(cid)
        if row is None:
            continue
        target_cid = int(row[2]) if (row[1] == "child" and row[2] is not None) else cid
        if target_cid not in mandatory_cids:
            mandatory_cids.append(target_cid)

    related_layer = "parent" if build.strategy == "parent_child" else "single"
    rev_chunks: dict[int, list[int]] = {}
    if related_revs:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT id, revision_id
                FROM chunks
                WHERE build_id = %s AND revision_id = ANY(%s) AND layer = %s
                ORDER BY revision_id, start_pos
                """,
                (build.build_id, related_revs, related_layer),
            )
            for cid, rid in await cur.fetchall():
                rev_chunks.setdefault(int(rid), []).append(int(cid))

    related_cids: list[int] = []
    optional_cids: list[int] = []
    for rid in base_extra_revs + restrict_revs:
        for cid in rev_chunks.get(rid, []):
            if cid not in related_cids:
                related_cids.append(cid)
            if cid not in mandatory_cids:
                mandatory_cids.append(cid)
    for rid in supplement_revs:
        for cid in rev_chunks.get(rid, []):
            if cid not in related_cids:
                related_cids.append(cid)
            if cid not in mandatory_cids and cid not in optional_cids:
                optional_cids.append(cid)

    all_ctx_candidates = mandatory_cids + optional_cids
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT id, content FROM chunks WHERE id = ANY(%s)",
            (all_ctx_candidates,),
        )
        texts = {int(r[0]): str(r[1]) for r in await cur.fetchall()}

    budget = settings.max_context_tokens
    used_tokens = 0
    context_cids: list[int] = []
    for cid in mandatory_cids:
        tok = count_tokens(texts.get(cid, ""))
        if used_tokens + tok > budget:
            return ExpansionResult(related_cids, [], used_edges, related_revs, "context_limit")
        used_tokens += tok
        context_cids.append(cid)

    for cid in optional_cids:
        tok = count_tokens(texts.get(cid, ""))
        if used_tokens + tok <= budget:
            used_tokens += tok
            context_cids.append(cid)

    return ExpansionResult(related_cids, context_cids, used_edges, related_revs, None)
