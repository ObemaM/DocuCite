from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from app.core.config import get_settings
from app.db.pool import format_vector, get_conn
from app.services.chunking import chunk_document
from app.services.lm_studio import LmStudioError, embed_texts

logger = logging.getLogger("docucite.indexer")

_worker_task: asyncio.Task[None] | None = None
_wake_event = asyncio.Event()


def notify_indexer() -> None:
    _wake_event.set()


async def recover_stale_builds() -> None:
    now = datetime.now(get_settings().tz)
    try:
        async with get_conn() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    UPDATE builds
                    SET status = 'failed',
                        error = 'Построение прервано перезапуском сервера.',
                        finished_at = GREATEST(started_at, %s)
                    WHERE status = 'running'
                    """,
                    (now,),
                )
            await conn.commit()
    except Exception as exc:
        logger.warning("Could not recover stale builds on startup: %s", exc)


async def _fail_build(build_id: int, message: str) -> None:
    now = datetime.now(get_settings().tz)
    clean_msg = (message.strip() or "Неизвестная ошибка построения.")[:2000]
    try:
        async with get_conn() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    UPDATE builds
                    SET status = 'failed',
                        error = %s,
                        finished_at = GREATEST(started_at, %s)
                    WHERE id = %s AND status IN ('queued', 'running')
                    """,
                    (clean_msg, now, build_id),
                )
            await conn.commit()
    except Exception as exc:
        logger.error("Failed to mark build %s as failed: %s", build_id, exc)


async def _get_indexable_revision_ids(conn, collection_id: int) -> list[int]:
    async with conn.cursor() as cur:
        await cur.execute(
            """
            SELECT r.id
            FROM revisions r
            JOIN sources s ON s.id = r.source_id
            WHERE s.collection_id = %s
              AND EXISTS (
                  SELECT 1 FROM revision_states rs
                  WHERE rs.revision_id = r.id AND rs.status = 'published'
              )
            ORDER BY r.id
            """,
            (collection_id,),
        )
        return [int(row[0]) for row in await cur.fetchall()]


async def process_build(build_id: int) -> None:
    settings = get_settings()
    try:
        async with get_conn() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT b.collection_id, b.profile_id, p.strategy, p.window_size,
                           p.overlap, p.parent_size, p.embedding_model_id,
                           m.name, m.dimensions
                    FROM builds b
                    JOIN indexing_profiles p ON p.id = b.profile_id
                    JOIN models m ON m.id = p.embedding_model_id
                    WHERE b.id = %s AND b.status = 'running'
                    """,
                    (build_id,),
                )
                meta = await cur.fetchone()
                if meta is None:
                    return
                (
                    collection_id,
                    profile_id,
                    strategy,
                    window_size,
                    overlap,
                    parent_size,
                    embedding_model_id,
                    model_name,
                    expected_dims,
                ) = meta

            snapshot_ids = await _get_indexable_revision_ids(conn, collection_id)
            async with conn.cursor() as cur:
                if snapshot_ids:
                    await cur.execute(
                        "SELECT id, body FROM revisions WHERE id = ANY(%s) ORDER BY id",
                        (snapshot_ids,),
                    )
                    revisions = await cur.fetchall()
                else:
                    revisions = []

            searchable_chunks: list[tuple[int, str]] = []
            total_revs = max(1, len(revisions))

            for rev_idx, (rev_id, body) in enumerate(revisions):
                specs = chunk_document(body, strategy, window_size, overlap, parent_size)
                inserted_ids: list[int] = []
                async with conn.cursor() as cur:
                    for spec in specs:
                        parent_db_id = inserted_ids[spec.parent_index] if spec.parent_index is not None else None
                        await cur.execute(
                            """
                            INSERT INTO chunks
                                (build_id, revision_id, layer, start_pos, end_pos, parent_chunk_id, heading, content)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            RETURNING id
                            """,
                            (
                                build_id,
                                rev_id,
                                spec.layer,
                                spec.start_pos,
                                spec.end_pos,
                                parent_db_id,
                                spec.heading,
                                spec.content,
                            ),
                        )
                        chunk_id = int((await cur.fetchone())[0])
                        inserted_ids.append(chunk_id)

                        if spec.layer in ("single", "child"):
                            searchable_chunks.append((chunk_id, spec.content))
                            await cur.execute(
                                """
                                INSERT INTO terms (chunk_id, position, lexeme)
                                SELECT %s, ROW_NUMBER() OVER (), d.lexemes[1]
                                FROM ts_debug('pg_catalog.russian', %s) AS d
                                WHERE array_length(d.lexemes, 1) > 0
                                """,
                                (chunk_id, spec.content),
                            )

                    pct = min(45, max(5, int(((rev_idx + 1) / total_revs) * 45)))
                    await cur.execute("UPDATE builds SET progress = %s WHERE id = %s", (pct, build_id))
                await conn.commit()

            batch_size = 16
            total_chunks = max(1, len(searchable_chunks))
            for i in range(0, len(searchable_chunks), batch_size):
                batch = searchable_chunks[i : i + batch_size]
                vectors = await embed_texts(model_name, [text for _, text in batch])
                async with conn.cursor() as cur:
                    for (chunk_id, _), vec in zip(batch, vectors):
                        if len(vec) != expected_dims:
                            raise LmStudioError(
                                "internal",
                                f"Размерность модели {model_name} ({len(vec)}) не совпадает с ожидаемой ({expected_dims}).",
                            )
                        await cur.execute(
                            """
                            INSERT INTO chunk_embeddings (chunk_id, embedding_model_id, embedding)
                            VALUES (%s, %s, %s::vector)
                            """,
                            (chunk_id, embedding_model_id, format_vector(vec)),
                        )
                    pct = min(95, 45 + int(((i + len(batch)) / total_chunks) * 50))
                    await cur.execute("UPDATE builds SET progress = %s WHERE id = %s", (pct, build_id))
                await conn.commit()

            # Final verification and atomic swap under collection lock
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT profile_id FROM collections WHERE id = %s FOR UPDATE",
                    (collection_id,),
                )
                cur_prof = (await cur.fetchone())[0]
                if cur_prof != profile_id:
                    raise RuntimeError("Выбранный профиль коллекции изменился во время построения.")

                current_ids = await _get_indexable_revision_ids(conn, collection_id)
                if current_ids != snapshot_ids:
                    raise RuntimeError("Состав опубликованных редакций коллекции изменился во время построения.")

                await cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM chunks c
                    WHERE c.build_id = %s
                      AND c.layer IN ('single', 'child')
                      AND NOT EXISTS (
                          SELECT 1 FROM chunk_embeddings ce
                          WHERE ce.chunk_id = c.id AND ce.embedding_model_id = %s
                      )
                    """,
                    (build_id, embedding_model_id),
                )
                missing_vecs = int((await cur.fetchone())[0])
                if missing_vecs > 0:
                    raise RuntimeError(f"Отсутствуют векторы для {missing_vecs} фрагментов.")

                now = datetime.now(settings.tz)
                await cur.execute(
                    "UPDATE builds SET status = 'retired' WHERE collection_id = %s AND status = 'active'",
                    (collection_id,),
                )
                await cur.execute(
                    """
                    UPDATE builds
                    SET status = 'active', progress = 100, finished_at = GREATEST(started_at, %s)
                    WHERE id = %s
                    """,
                    (now, build_id),
                )
            await conn.commit()
    except LmStudioError as exc:
        await _fail_build(build_id, exc.message)
    except Exception as exc:
        logger.exception("Build %s failed", build_id)
        await _fail_build(build_id, str(exc))


async def _worker_loop() -> None:
    settings = get_settings()
    await recover_stale_builds()
    while True:
        try:
            claimed_id: int | None = None
            async with get_conn() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        """
                        UPDATE builds
                        SET status = 'running', progress = 1
                        WHERE id = (
                            SELECT id FROM builds
                            WHERE status = 'queued'
                            ORDER BY started_at ASC
                            FOR UPDATE SKIP LOCKED
                            LIMIT 1
                        )
                        RETURNING id
                        """
                    )
                    row = await cur.fetchone()
                    if row is not None:
                        claimed_id = int(row[0])
                await conn.commit()

            if claimed_id is not None:
                await process_build(claimed_id)
                continue
        except asyncio.CancelledError:
            raise
        except Exception:
            pass

        _wake_event.clear()
        try:
            await asyncio.wait_for(_wake_event.wait(), timeout=settings.indexer_poll_interval_sec)
        except asyncio.TimeoutError:
            pass


def start_worker() -> None:
    global _worker_task
    if _worker_task is None or _worker_task.done():
        _worker_task = asyncio.create_task(_worker_loop(), name="docucite-indexer")


async def stop_worker() -> None:
    global _worker_task
    if _worker_task is not None:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None
