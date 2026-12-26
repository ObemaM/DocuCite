from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager

import psycopg
from psycopg import errors as pg_errors
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from app.core.config import get_settings
from app.core.errors import ApiError

_pool: AsyncConnectionPool | None = None


async def open_pool() -> None:
    global _pool
    if _pool is not None:
        return
    settings = get_settings()
    pool = AsyncConnectionPool(
        conninfo=settings.database_url,
        min_size=1,
        max_size=16,
        open=False,
        timeout=5.0,
    )
    try:
        await pool.open(wait=False)
    except Exception:
        pass
    _pool = pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> AsyncConnectionPool:
    if _pool is None:
        raise ApiError(503, "db_unavailable", "Пул подключений к БД не инициализирован.")
    return _pool


@asynccontextmanager
async def get_conn() -> AsyncIterator[psycopg.AsyncConnection]:
    pool = get_pool()
    try:
        async with pool.connection(timeout=5.0) as conn:
            yield conn
    except (psycopg.OperationalError, PoolTimeout, OSError) as exc:
        raise ApiError(503, "db_unavailable", f"База данных недоступна: {exc}") from exc


async def check_db_health() -> bool:
    if _pool is None:
        return False
    try:
        async with _pool.connection(timeout=2.0) as conn:
            async with conn.cursor() as cur:
                await cur.execute("SELECT 1")
                row = await cur.fetchone()
                return row is not None and row[0] == 1
    except Exception:
        return False


def format_vector(values: Sequence[float]) -> str:
    return "[" + ",".join(f"{float(v):.9g}" for v in values) + "]"


def raise_pg_api_error(exc: psycopg.Error, *, field: str | None = None) -> None:
    if isinstance(exc, pg_errors.UniqueViolation):
        raise ApiError(409, "conflict", "Запись с такими ключевыми полями уже существует.", field=field) from exc
    if isinstance(exc, pg_errors.ForeignKeyViolation):
        raise ApiError(
            409,
            "reference_conflict",
            "Нарушение ссылочной целостности: связанная запись отсутствует или используется.",
            field=field,
        ) from exc
    if isinstance(exc, pg_errors.CheckViolation):
        detail = (exc.diag.message_primary or "Нарушено ограничение целостности.").strip()
        if any(k in detail.lower() for k in ("cycle", "different collections", "create a new definition", "unsupported")):
            raise ApiError(409, "constraint_conflict", detail, field=field) from exc
        raise ApiError(422, "check_violation", detail, field=field) from exc
    if isinstance(exc, (psycopg.OperationalError, PoolTimeout)):
        raise ApiError(503, "db_unavailable", "База данных временно недоступна.") from exc
    raise ApiError(500, "database_error", "Внутренняя ошибка базы данных.") from exc
