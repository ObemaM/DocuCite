from __future__ import annotations

import math
from dataclasses import dataclass

import psycopg

from app.core.config import get_settings
from app.db.pool import format_vector
from app.services.lm_studio import LmStudioError, embed_texts, rerank_passages
from app.services.prefilter import ActiveBuildInfo


@dataclass(frozen=True)
class ScoredHit:
    chunk_id: int
    score: float


@dataclass(frozen=True)
class SearchStages:
    bm25: list[ScoredHit]
    dense: list[ScoredHit]
    rrf: list[ScoredHit]
    rerank: list[ScoredHit]
    top: list[ScoredHit]


async def _load_tie_breakers(
    conn: psycopg.AsyncConnection,
    chunk_ids: list[int],
) -> dict[int, tuple[str, str, int, int]]:
    if not chunk_ids:
        return {}
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT c.id, s.name, r.number, c.start_pos
            FROM chunks c
            JOIN revisions r ON r.id = c.revision_id
            JOIN sources s ON s.id = r.source_id
            WHERE c.id = ANY(%s)
            """,
            (chunk_ids,),
        )
        return {int(row[0]): (str(row[1]), str(row[2]), int(row[3]), int(row[0])) for row in await cur.fetchall()}


async def run_bm25(
    conn: psycopg.AsyncConnection,
    question: str,
    allowed_chunk_ids: list[int],
    limit: int,
) -> list[ScoredHit]:
    if not allowed_chunk_ids:
        return []
    settings = get_settings()
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT DISTINCT d.lexemes[1]
            FROM ts_debug('pg_catalog.russian', %s) AS d
            WHERE array_length(d.lexemes, 1) > 0
            """,
            (question,),
        )
        q_terms = [str(r[0]) for r in await cur.fetchall()]
        if not q_terms:
            return []

        await cur.execute(
            """
            WITH allowed AS MATERIALIZED (
                SELECT unnest(%s::bigint[]) AS chunk_id
            ),
            lengths AS (
                SELECT a.chunk_id, COUNT(t.id)::float8 AS dl
                FROM allowed a
                LEFT JOIN terms t ON t.chunk_id = a.chunk_id
                GROUP BY a.chunk_id
            ),
            stats AS (
                SELECT COUNT(*)::float8 AS n, AVG(dl)::float8 AS avgdl
                FROM lengths
            ),
            tf AS (
                SELECT t.chunk_id, t.lexeme, COUNT(*)::float8 AS freq
                FROM terms t
                JOIN allowed a ON a.chunk_id = t.chunk_id
                WHERE t.lexeme = ANY(%s)
                GROUP BY t.chunk_id, t.lexeme
            ),
            df AS (
                SELECT lexeme, COUNT(DISTINCT chunk_id)::float8 AS doc_freq
                FROM tf
                GROUP BY lexeme
            )
            SELECT tf.chunk_id,
                   SUM(
                       LN(1.0 + (st.n - df.doc_freq + 0.5) / (df.doc_freq + 0.5))
                       * tf.freq * (%s + 1.0)
                       / (tf.freq + %s * (1.0 - %s + %s * (l.dl / st.avgdl)))
                   ) AS score
            FROM tf
            JOIN df ON df.lexeme = tf.lexeme
            JOIN lengths l ON l.chunk_id = tf.chunk_id
            CROSS JOIN stats st
            WHERE st.n > 0 AND st.avgdl > 0
            GROUP BY tf.chunk_id
            HAVING SUM(tf.freq) > 0
            """,
            (allowed_chunk_ids, q_terms, settings.bm25_k1, settings.bm25_k1, settings.bm25_b, settings.bm25_b),
        )
        raw = [(int(r[0]), float(r[1])) for r in await cur.fetchall() if r[1] and float(r[1]) > 0.0]

    ties = await _load_tie_breakers(conn, [cid for cid, _ in raw])
    raw.sort(key=lambda item: (-item[1], ties.get(item[0], ("", "", 0, item[0]))))
    return [ScoredHit(cid, sc) for cid, sc in raw[:limit]]


async def run_dense(
    conn: psycopg.AsyncConnection,
    question: str,
    build: ActiveBuildInfo,
    allowed_chunk_ids: list[int],
    limit: int,
) -> list[ScoredHit]:
    if not allowed_chunk_ids:
        return []
    q_vecs = await embed_texts(build.embedding_model_name, [question])
    q_vec = q_vecs[0]
    norm = math.sqrt(sum(v * v for v in q_vec))
    if len(q_vec) != build.embedding_dims or norm <= 0.0:
        raise LmStudioError("internal", "Некорректный вектор вопроса (размерность или нулевая норма).")

    vec_literal = format_vector(q_vec)
    async with conn.cursor() as cur:
        await cur.execute(
            """
            WITH allowed AS MATERIALIZED (
                SELECT c.id AS chunk_id, ce.embedding
                FROM chunks c
                JOIN chunk_embeddings ce
                  ON ce.chunk_id = c.id AND ce.embedding_model_id = %s
                WHERE c.id = ANY(%s)
            )
            SELECT a.chunk_id, (1.0 - (a.embedding <=> %s::vector))::float8 AS cos_sim
            FROM allowed a
            """,
            (build.embedding_model_id, allowed_chunk_ids, vec_literal),
        )
        raw = [(int(r[0]), float(r[1])) for r in await cur.fetchall() if r[1] is not None]

    ties = await _load_tie_breakers(conn, [cid for cid, _ in raw])
    raw.sort(key=lambda item: (-item[1], ties.get(item[0], ("", "", 0, item[0]))))
    return [ScoredHit(cid, sc) for cid, sc in raw[:limit]]


async def run_search(
    conn: psycopg.AsyncConnection,
    question: str,
    mode: str,
    build: ActiveBuildInfo,
    allowed_chunk_ids: list[int],
) -> SearchStages:
    settings = get_settings()
    bm25_hits: list[ScoredHit] = []
    dense_hits: list[ScoredHit] = []
    rrf_hits: list[ScoredHit] = []
    rerank_hits: list[ScoredHit] = []

    if mode in ("bm25", "hybrid", "hybrid_rerank"):
        bm25_hits = await run_bm25(conn, question, allowed_chunk_ids, settings.branch_limit)
    if mode in ("dense", "hybrid", "hybrid_rerank"):
        dense_hits = await run_dense(conn, question, build, allowed_chunk_ids, settings.branch_limit)

    if mode == "bm25":
        ranked = bm25_hits
    elif mode == "dense":
        ranked = dense_hits
    else:
        scores: dict[int, float] = {}
        for rank, hit in enumerate(bm25_hits, start=1):
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + 1.0 / (settings.rrf_k + rank)
        for rank, hit in enumerate(dense_hits, start=1):
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + 1.0 / (settings.rrf_k + rank)
        ties = await _load_tie_breakers(conn, list(scores.keys()))
        ordered = sorted(scores.items(), key=lambda kv: (-kv[1], ties.get(kv[0], ("", "", 0, kv[0]))))
        rrf_hits = [ScoredHit(cid, sc) for cid, sc in ordered]
        ranked = rrf_hits

        if mode == "hybrid_rerank" and rrf_hits:
            head = rrf_hits[: settings.rerank_limit]
            head_ids = [h.chunk_id for h in head]
            async with conn.cursor() as cur:
                await cur.execute("SELECT id, content FROM chunks WHERE id = ANY(%s)", (head_ids,))
                content_map = {int(r[0]): str(r[1]) for r in await cur.fetchall()}
                await cur.execute("SELECT name FROM models WHERE kind = 'reranker' ORDER BY id LIMIT 1")
                rr_row = await cur.fetchone()
            reranker_name = str(rr_row[0]) if rr_row else None
            passages = [content_map.get(cid, "") for cid in head_ids]
            rr_scores = await rerank_passages(question, passages, model_name=reranker_name)
            pairs = list(zip(head_ids, rr_scores))
            pairs.sort(key=lambda item: (-item[1], ties.get(item[0], ("", "", 0, item[0]))))
            rerank_hits = [ScoredHit(cid, sc) for cid, sc in pairs]
            ranked = rerank_hits

    top_hits = ranked[: settings.top_k]
    return SearchStages(bm25=bm25_hits, dense=dense_hits, rrf=rrf_hits, rerank=rerank_hits, top=top_hits)
