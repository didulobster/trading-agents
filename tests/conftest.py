"""Shared test setup.

The provider layer validates credentials at CLIENT CONSTRUCTION rather than
at the first API call, so a missing key surfaces as a config error before
any money is spent instead of as a 401 thirty turns into a run. That is the
right trade in production and the wrong one in a suite that builds clients
it never calls: several port tests stub the call layer (`_summarize_batch`,
`create_with_temperature_fallback`) but still run the line that constructs
the client.

So: a placeholder key for every non-Anthropic provider, set only when the
real environment has none. Never overwrites a key that is actually present
— a test that DOES reach the network keeps whatever the developer
configured.
"""

import os
import socket

import pytest

from app.shared.config import load_env

# The suite imports app modules that read settings at import time, and those
# modules no longer load .env themselves (app/shared/config.py) — so it is loaded
# here, the same way an entry point would, without overriding anything the
# environment already set. CI has no .env and sets what it needs in the
# workflow; locally this keeps the database URLs and required settings a
# developer's .env provides.
load_env()

_PLACEHOLDER_KEY_ENVS = ("DEEPSEEK_API_KEY", "LLM_API_KEY")


def _postgres_reachable(uri: str | None) -> bool:
    """Probe with a short timeout: a pool would retry for 30s per test."""
    if not uri:
        return False
    import psycopg

    try:
        with psycopg.connect(uri, connect_timeout=2):
            return True
    except psycopg.OperationalError:
        return False


@pytest.fixture(autouse=True)
def _db_tests_skip_without_postgres(request):
    """Tests marked db run only against a reachable Postgres. The probe runs
    here, at test time, so a suite run with -m "not db" never connects."""
    marker = request.node.get_closest_marker("db")
    if marker and not _postgres_reachable(marker.args[0]):
        pytest.skip("needs a reachable Postgres (database URL unset or down)")


_NO_DATABASE = "postgresql://unmarked-test@/none?host=/nonexistent-socket-dir"


@pytest.fixture(autouse=True)
def _unmarked_tests_cannot_reach_a_database(request, monkeypatch):
    """A test not marked db that tries to connect fails instead of reaching
    whatever database the developer's shell or .env points at."""
    if request.node.get_closest_marker("db"):
        return
    for name in ("POSTGRES_DATABASE_URL", "TRADING_CHECKPOINT_DB_URI"):
        monkeypatch.setenv(name, _NO_DATABASE)


@pytest.fixture(autouse=True)
def _placeholder_provider_keys(monkeypatch):
    for name in _PLACEHOLDER_KEY_ENVS:
        if not os.getenv(name):
            monkeypatch.setenv(name, "test-placeholder-not-a-real-key")


_real_connect = socket.socket.connect
_real_connect_ex = socket.socket.connect_ex


def _refuse_remote(address) -> None:
    """Tests never call a model or a vendor. A test that reached one spent real
    money through the key in .env (step 3.2, 2026-12-13); this makes that a
    failure instead. Local addresses stay open for Postgres."""
    host = address[0] if isinstance(address, tuple) else address
    if isinstance(host, str) and (
        host.startswith("/") or host.startswith("127.") or host in ("::1", "localhost")
    ):
        return
    raise ConnectionRefusedError(f"tests may not open a remote connection: {address}")


@pytest.fixture(autouse=True)
def _no_remote_connections(monkeypatch):
    def connect(sock, address):
        _refuse_remote(address)
        return _real_connect(sock, address)

    def connect_ex(sock, address):
        _refuse_remote(address)
        return _real_connect_ex(sock, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
