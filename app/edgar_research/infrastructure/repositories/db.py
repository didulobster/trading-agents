from contextlib import asynccontextmanager
from typing import AsyncIterator

from pgvector.psycopg import register_vector_async
from psycopg import AsyncConnection, AsyncCursor
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from app.shared.config import require_env

_pool: AsyncConnectionPool[AsyncConnection[DictRow]] | None = None


def _connection_string() -> str:
    url = require_env("POSTGRES_DATABASE_URL")
    # Normalize: psycopg accepts postgresql:// directly
    if url.startswith("postgresql+asyncpg://"):
        url = url.replace("postgresql+asyncpg://", "postgresql://", 1)
    return url


async def init_pool() -> AsyncConnectionPool[AsyncConnection[DictRow]]:
    """Open the global connection pool. Call once at app startup."""
    global _pool
    if _pool is not None:
        return _pool

    async def _configure(conn: AsyncConnection[DictRow]) -> None:
        await register_vector_async(conn)

    _pool = AsyncConnectionPool(
        conninfo=_connection_string(),
        connection_class=AsyncConnection[DictRow],
        min_size=2,
        max_size=10,
        kwargs={"row_factory": dict_row},
        configure=_configure,
        open=False,
    )
    await _pool.open()

    return _pool


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


@asynccontextmanager
async def get_connection() -> AsyncIterator[AsyncConnection[DictRow]]:
    """Yield a pooled connection. Caller controls transaction boundaries."""
    if _pool is None:
        await init_pool()
    assert _pool is not None
    async with _pool.connection() as conn:
        yield conn


@asynccontextmanager
async def cursor() -> AsyncIterator[AsyncCursor[DictRow]]:
    """Yield a cursor on a pooled connection, for reads that never need `conn`."""
    async with get_connection() as conn, conn.cursor() as cur:
        yield cur
