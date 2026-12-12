"""A filing's security id is a foreign key, so a missing one is an error, not None."""

import os

import pytest

from app.edgar_research.infrastructure.repositories import db
from app.edgar_research.infrastructure.repositories.listed_security_repo import (
    ListedSecurityRepository,
)

DB_URI = os.getenv("POSTGRES_DATABASE_URL")


@pytest.mark.anyio
@pytest.mark.db(DB_URI)
async def test_a_missing_security_id_names_the_id():
    try:
        with pytest.raises(LookupError, match="No listed security with id -1"):
            await ListedSecurityRepository().get_by_id(-1)
    finally:
        await db.close_pool()
