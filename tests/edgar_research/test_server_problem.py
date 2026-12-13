"""A run asks whether the API server runs this checkout before it starts."""

import httpx
import pytest

import app.edgar_research.fundamentals_memo as fm


@pytest.mark.parametrize(
    ("served", "local", "says"),
    [
        (None, "b51f9dc", "does not report a commit"),
        ("7fd608f", "b51f9dc", "runs 7fd608f but this checkout is b51f9dc"),
    ],
)
def test_a_server_on_other_code_is_a_reason_not_to_start(served, local, says):
    problem = fm.problem_with(served, local)
    assert problem is not None
    assert says in problem
    assert "uv run uvicorn app.main:app --port 8000" in problem


def test_a_server_on_this_checkout_is_no_problem():
    assert fm.problem_with("b51f9dc", "b51f9dc") is None


def test_the_check_compares_the_live_answer_with_this_process(monkeypatch):
    monkeypatch.setattr(fm, "served_commit", lambda: "7fd608f")
    monkeypatch.setattr(fm, "COMMIT", "b51f9dc")
    assert "runs 7fd608f" in (fm.server_problem() or "")


def test_a_server_that_does_not_answer_reports_no_commit(monkeypatch):
    def refuse(*a, **k):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(fm.httpx, "get", refuse)
    assert fm.served_commit() is None


def test_the_commit_is_read_from_health(monkeypatch):
    asked = []

    def get(url, **k):
        asked.append(url)
        return httpx.Response(200, json={"status": "ok", "commit": "b51f9dc", "dirty": False})

    monkeypatch.setattr(fm.httpx, "get", get)
    assert fm.served_commit() == "b51f9dc"
    assert asked == ["http://localhost:8000/health"]
