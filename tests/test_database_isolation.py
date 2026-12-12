"""Only tests marked db reach Postgres (tests/conftest.py), so npm run check,
which deselects them, never touches a database even when .env names one."""

import os

import psycopg
import pytest


@pytest.mark.parametrize("name", ["POSTGRES_DATABASE_URL", "TRADING_CHECKPOINT_DB_URI"])
def test_an_unmarked_test_cannot_connect(name):
    with pytest.raises(psycopg.OperationalError):
        psycopg.connect(os.environ[name], connect_timeout=2)
