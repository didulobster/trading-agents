"""/ingest takes a `filed_before` and hands it to the ingestion service."""

from datetime import date

from fastapi.testclient import TestClient

import app.edgar_research.api as api
import app.main as main


def test_ingest_passes_filed_before_to_the_service(monkeypatch, tmp_path):
    asked = {}

    class _Service:
        def __init__(self, **kw):
            pass

        async def ingest_security(self, **kw):
            asked.update(kw)

    monkeypatch.delenv("APP_API_KEY", raising=False)
    monkeypatch.setenv("EDGAR_USER_AGENT", "test-agent test@example.com")
    monkeypatch.setenv("EDGAR_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(api, "IngestionService", _Service)
    monkeypatch.setattr(api, "_embedder", lambda state: None)

    resp = TestClient(main.app).post(
        "/ingest", json={"ticker": "NFLX", "form_type": "10-Q", "filed_before": "2026-06-12"}
    )

    assert resp.status_code == 200
    assert asked["filed_before"] == date(2026, 6, 12)
    assert asked["form_types"] == ["10-Q"]
