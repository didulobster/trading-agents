"""Step 4.4: the batch runs each ticker in turn and reports each (D44)."""

import asyncio
import sys
from datetime import date

import pytest

import app.trading.interface.batch as batch
from app.trading.domain.budget import CostEvent, RunTermination
from app.trading.domain.decision_memo import DecisionMemo, EvidenceQuality, Verdict

AS_OF = date(2026, 12, 31)
SIX = ["AVGO", "ACN", "MSFT", "NFLX", "ASML", "FIG"]


def _cost(usd: float, event_id: str) -> CostEvent:
    return CostEvent(
        event_id=event_id,
        node="bull_turn",
        model="m",
        input_tokens=1,
        output_tokens=1,
        cache_creation_input_tokens=0,
        cache_read_input_tokens=0,
        usd=usd,
    )


def _finished(ticker: str, usd: float = 0.16) -> dict:
    memo = DecisionMemo(
        ticker=ticker,
        bull_case="",
        bear_case="",
        research_thesis="",
        risk_debate_summary="",
        technical_signal="",
        reasoning="",
        verdict=Verdict.HOLD,
        evidence_quality=EvidenceQuality(
            score=0.0, analyst_coverage=1.0, panel_dispersion=0.0, guard_flags=0
        ),
        data_as_of_date=AS_OF,
    )
    return {"decision_memo": memo, "cost_events": [_cost(usd, f"{ticker}:1")]}


@pytest.mark.anyio
async def test_each_ticker_runs_once_in_order_on_its_own_thread():
    calls = []

    async def run_one(ticker, thread):
        calls.append((ticker, thread))
        return _finished(ticker)

    runs = await batch.run_batch(SIX, AS_OF, run_one)

    assert calls == [(t, f"track-{t}-2026-12-31") for t in SIX]
    assert [r.outcome for r in runs] == ["verdict hold"] * 6


@pytest.mark.anyio
async def test_a_failed_run_is_reported_and_the_batch_goes_on(capsys):
    async def run_one(ticker, thread):
        if ticker == "ACN":
            raise RuntimeError("vendor down")
        return _finished(ticker)

    runs = await batch.run_batch(["MSFT", "ACN", "NFLX"], AS_OF, run_one)

    assert [r.ticker for r in runs] == ["MSFT", "ACN", "NFLX"]
    assert runs[1].outcome == "failed: RuntimeError('vendor down')" and runs[1].usd is None
    out = capsys.readouterr().out
    assert "cost unknown, see the cost log" in out
    assert "total: $0.320 + unknown" in out


@pytest.mark.anyio
async def test_the_total_cost_is_printed(capsys):
    async def run_one(ticker, thread):
        return _finished(ticker, 0.25 if ticker == "NFLX" else 0.16)

    await batch.run_batch(["MSFT", "NFLX"], AS_OF, run_one)
    out = capsys.readouterr().out
    assert "MSFT   verdict hold" in out and "$0.160" in out
    assert "total: $0.410" in out


def test_an_aborted_or_refused_run_says_so():
    aborted = {
        "run_terminated_by": RunTermination.BUDGET_EXCEEDED,
        "cost_events": [_cost(0.6, "a")],
    }
    assert batch.describe(aborted) == "no memo: budget_exceeded"
    assert batch.spend(aborted) == pytest.approx(0.6)
    assert batch.describe(None) == "refused: see its message above"
    assert batch.spend(None) == 0.0


@pytest.mark.anyio
async def test_a_retry_runs_on_new_threads():
    calls = []

    async def run_one(ticker, thread):
        calls.append(thread)
        return _finished(ticker)

    await batch.run_batch(["MSFT"], AS_OF, run_one, suffix="-r2")
    assert calls == ["track-MSFT-2026-12-31-r2"]


def test_dry_names_each_run_and_its_estimate_and_runs_nothing(monkeypatch, capsys):
    # Recorded, not raised: the batch reports a run that raises and goes on.
    calls = []

    async def run_and_save(*a, **k):
        calls.append(a)

    monkeypatch.setattr(batch, "run_and_save", run_and_save)
    monkeypatch.setattr(sys, "argv", ["batch", "--as-of", "2026-12-31", *SIX, "--dry"])
    batch.main()

    assert calls == []
    out = capsys.readouterr().out
    assert "Would run 6 as of 2026-12-31, each capped at $0.60:" in out
    assert "  FIG    thread track-FIG-2026-12-31  ~$0.17" in out
    assert "Estimated total: $1.02" in out


def test_each_run_is_the_command_lines_own_capped_at_sixty_cents(monkeypatch):
    calls = []

    loops = set()

    async def run_and_save(ticker, thread_id, as_of, analysts, max_usd):
        calls.append((ticker, thread_id, as_of, analysts, max_usd))
        loops.add(id(asyncio.get_running_loop()))
        return _finished(ticker)

    monkeypatch.setattr(batch, "run_and_save", run_and_save)
    monkeypatch.setattr(batch, "server_problem", lambda: None)
    monkeypatch.setattr(sys, "argv", ["batch", "--as-of", "2026-06-12", "msft", "nflx"])
    batch.main()

    assert calls == [
        ("MSFT", "track-MSFT-2026-06-12", date(2026, 6, 12), None, 0.60),
        ("NFLX", "track-NFLX-2026-06-12", date(2026, 6, 12), None, 0.60),
    ]
    # One event loop for the whole batch: clients a run leaves behind are
    # closed on the loop that is running when they are collected.
    assert len(loops) == 1


def test_a_stale_server_stops_the_batch_before_any_run(monkeypatch):
    """Step 4's pilot ran on a server 63 files behind; only a warning said so."""
    calls = []

    async def run_and_save(*a, **k):
        calls.append(a)

    monkeypatch.setattr(batch, "run_and_save", run_and_save)
    monkeypatch.setattr(batch, "server_problem", lambda: "the API server runs 7fd608f")
    monkeypatch.setattr(sys, "argv", ["batch", "--as-of", "2026-06-12", "MSFT"])

    with pytest.raises(SystemExit, match="Not started: the API server runs 7fd608f"):
        batch.main()
    assert calls == []


@pytest.mark.parametrize(
    ("as_of", "today", "refused"),
    [
        (date(2026, 12, 31), date(2026, 12, 13), True),  # asked 2026-12-13
        (date(2026, 12, 11), date(2026, 12, 11), True),  # not closed until tonight
        (date(2026, 12, 11), date(2026, 12, 12), False),  # a Saturday run, as_of Friday
        (date(2026, 6, 12), date(2026, 12, 13), False),  # backdated
    ],
)
def test_a_date_not_yet_closed_is_refused(as_of, today, refused):
    problem = batch.date_problem(as_of, today)
    assert (problem is not None) is refused
    if refused:
        assert problem == f"{as_of} has not closed yet (today is {today}); run it after"


def test_a_date_not_yet_closed_stops_the_batch_before_any_run(monkeypatch):
    """Asked 2026-12-13 to run the batch as of 2026-12-31: nothing stopped it."""
    calls = []

    async def run_and_save(*a, **k):
        calls.append(a)

    monkeypatch.setattr(batch, "run_and_save", run_and_save)
    monkeypatch.setattr(batch, "server_problem", lambda: None)
    monkeypatch.setattr(sys, "argv", ["batch", "--as-of", "2999-12-31", "MSFT"])

    with pytest.raises(SystemExit, match="Not started: 2999-12-31 has not closed yet"):
        batch.main()
    assert calls == []
