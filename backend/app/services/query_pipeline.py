from __future__ import annotations

import time
from datetime import datetime, timedelta

import psycopg

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import CurrentUser
from app.schemas.query import ContextSchema, ResultOut
from app.services.citation_verifier import (
    BASIC_SYSTEM_PROMPT,
    STRICT_SYSTEM_PROMPT,
    ContextChunkInfo,
    VerifiedCitation,
    build_user_prompt,
    verify_generation,
)
from app.services.graph_expander import expand_and_pack
from app.services.hybrid_search import ScoredHit, run_search
from app.services.lm_studio import LmStudioError, generate_completion
from app.services.prefilter import compute_prefilter
from app.services.query_serializer import load_query_result


async def _resolve_generator(
    conn: psycopg.AsyncConnection,
    collection_id: int,
) -> tuple[int | None, str | None]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT m.id, m.name
            FROM collections c
            JOIN models m ON m.id = c.generator_id
            WHERE c.id = %s AND m.kind = 'generation'
            """,
            (collection_id,),
        )
        row = await cur.fetchone()
    if row is None:
        return None, None
    return int(row[0]), str(row[1])


async def _unique_asked_at(conn: psycopg.AsyncConnection, user_id: int) -> datetime:
    now = datetime.now(get_settings().tz)
    async with conn.cursor() as cur:
        await cur.execute(
            "SELECT MAX(asked_at) FROM queries WHERE user_id = %s",
            (user_id,),
        )
        row = await cur.fetchone()
    last = row[0] if row else None
    if last is not None and now <= last:
        now = last + timedelta(milliseconds=1)
    return now


async def execute_query(
    conn: psycopg.AsyncConnection,
    user: CurrentUser,
    *,
    question: str,
    context: ContextSchema,
    mode: str,
    previous_id: int | None = None,
    prompt_mode: str = "strict",
    apply_subject_filter: bool = True,
    expand_graph: bool = True,
    retrieval_only: bool = False,
) -> ResultOut:
    t_start = time.perf_counter()
    asked_at = await _unique_asked_at(conn, user.id)
    generator_id, generator_name = await _resolve_generator(conn, context.collection_id)

    build_id: int | None = None
    stage_hits: dict[str, list[tuple[int, float | None]]] = {}
    outcome = "error"
    reason: str | None = "internal"
    answer: str | None = None
    verified_cits: list[VerifiedCitation] = []
    search_ms = 0
    gen_ms = 0
    ver_ms = 0

    try:
        pref = await compute_prefilter(
            conn,
            user,
            collection_id=context.collection_id,
            department_id=context.department_id,
            version_id=context.version_id,
            as_of=context.as_of,
            apply_subject_filter=apply_subject_filter,
        )
        if pref.build is not None:
            build_id = pref.build.build_id

        if pref.index_missing_reason is not None or pref.build is None:
            search_ms = int((time.perf_counter() - t_start) * 1000)
            outcome, reason = "error", "index_unavailable"
        elif not pref.search_chunk_ids:
            search_ms = int((time.perf_counter() - t_start) * 1000)
            outcome, reason = "refused", "insufficient"
        else:
            stages = await run_search(conn, question, mode, pref.build, pref.search_chunk_ids)
            top_list = stages.top
            if not apply_subject_filter:
                allowed_set = set(pref.allowed_chunk_ids)
                top_list = [h for h in stages.top if h.chunk_id in allowed_set]

            for name, lst in (
                ("bm25", stages.bm25),
                ("dense", stages.dense),
                ("rrf", stages.rrf),
                ("rerank", stages.rerank),
                ("top", top_list),
            ):
                if lst:
                    stage_hits[name] = [(h.chunk_id, h.score) for h in lst]

            exp = await expand_and_pack(
                conn,
                pref.build,
                pref,
                [h.chunk_id for h in top_list],
                collection_id=context.collection_id,
                department_id=context.department_id,
                version_id=context.version_id,
                expand_graph=expand_graph,
            )
            if exp.related_chunk_ids:
                stage_hits["related"] = [(cid, None) for cid in exp.related_chunk_ids]
            if exp.context_chunk_ids:
                stage_hits["context"] = [(cid, None) for cid in exp.context_chunk_ids]
            search_ms = int((time.perf_counter() - t_start) * 1000)

            if exp.refusal_reason is not None:
                outcome, reason = "refused", exp.refusal_reason
            elif retrieval_only:
                first_cid = exp.context_chunk_ids[0]
                async with conn.cursor() as cur:
                    await cur.execute(
                        "SELECT start_pos, end_pos, content FROM chunks WHERE id = %s",
                        (first_cid,),
                    )
                    crow = await cur.fetchone()
                snippet = str(crow[2])[:120]
                outcome = "answered"
                answer = snippet
                reason = None
                verified_cits = [
                    VerifiedCitation(
                        claim_start=0,
                        claim_end=len(snippet),
                        chunk_id=first_cid,
                        start_pos=int(crow[0]),
                        end_pos=int(crow[0]) + len(snippet),
                    )
                ]
            elif generator_id is None or generator_name is None:
                outcome, reason = "error", "model_unavailable"
            else:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        SELECT id, revision_id, start_pos, end_pos, heading, content
                        FROM chunks
                        WHERE id = ANY(%s)
                        """,
                        (exp.context_chunk_ids,),
                    )
                    rows = {int(r[0]): r for r in await cur.fetchall()}
                ctx_infos = [
                    ContextChunkInfo(
                        chunk_id=int(rows[cid][0]),
                        revision_id=int(rows[cid][1]),
                        start_pos=int(rows[cid][2]),
                        end_pos=int(rows[cid][3]),
                        heading=rows[cid][4],
                        content=str(rows[cid][5]),
                    )
                    for cid in exp.context_chunk_ids
                    if cid in rows
                ]
                sys_prompt = STRICT_SYSTEM_PROMPT if prompt_mode == "strict" else BASIC_SYSTEM_PROMPT
                usr_prompt = build_user_prompt(question, ctx_infos)
                t_gen = time.perf_counter()
                raw_out = await generate_completion(generator_name, sys_prompt, usr_prompt)
                gen_ms = int((time.perf_counter() - t_gen) * 1000)

                t_ver = time.perf_counter()
                ver = verify_generation(raw_out, ctx_infos, pref.allowed_revisions)
                ver_ms = int((time.perf_counter() - t_ver) * 1000)
                outcome, answer, reason, verified_cits = ver.outcome, ver.answer, ver.reason, ver.citations
    except LmStudioError as exc:
        if search_ms == 0:
            search_ms = int((time.perf_counter() - t_start) * 1000)
        outcome = "error"
        reason = exc.reason if exc.reason in ("model_unavailable", "timeout", "internal") else "internal"
        answer = None
        verified_cits = []

    total_ms = max(search_ms, int((time.perf_counter() - t_start) * 1000))

    try:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                INSERT INTO queries (
                    user_id, asked_at, previous_id, collection_id, department_id, version_id,
                    as_of, build_id, generator_id, question, mode, outcome, reason, answer,
                    search_ms, generation_ms, verification_ms, total_ms
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
                """,
                (
                    user.id, asked_at, previous_id, context.collection_id, context.department_id,
                    context.version_id, context.as_of, build_id, generator_id, question, mode,
                    outcome, reason, answer, search_ms, gen_ms, ver_ms, total_ms,
                ),
            )
            query_id = int((await cur.fetchone())[0])

            for stage, items in stage_hits.items():
                for rank, (cid, sc) in enumerate(items, start=1):
                    await cur.execute(
                        "INSERT INTO hits (query_id, stage, rank, chunk_id, score) VALUES (%s,%s,%s,%s,%s)",
                        (query_id, stage, rank, cid, sc),
                    )

            if outcome == "answered":
                for cit in verified_cits:
                    await cur.execute(
                        """
                        INSERT INTO citations (query_id, claim_start, claim_end, chunk_id, start_pos, end_pos)
                        VALUES (%s,%s,%s,%s,%s,%s)
                        """,
                        (query_id, cit.claim_start, cit.claim_end, cit.chunk_id, cit.start_pos, cit.end_pos),
                    )
        await conn.commit()
    except Exception as exc:
        await conn.rollback()
        raise ApiError(503, "audit_log_unavailable", f"Не удалось сохранить журнал обращения: {exc}") from exc

    return await load_query_result(conn, query_id)
