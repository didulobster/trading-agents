"""The pool hands out connections whose rows are dicts, as its type says."""

import os

import pytest

from app.edgar_research.infrastructure.repositories import db

DB_URI = os.getenv("POSTGRES_DATABASE_URL")


@pytest.mark.anyio
@pytest.mark.db(DB_URI)
async def test_pooled_cursors_return_rows_as_dicts():
    try:
        async with db.cursor() as cur:
            await cur.execute("SELECT 1 AS one")
            assert await cur.fetchone() == {"one": 1}
    finally:
        await db.close_pool()
