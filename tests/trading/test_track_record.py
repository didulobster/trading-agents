"""Step 4.1: the track record entry, and the runner appending it (D42)."""

import re
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pandas as pd
import pytest

import app.trading.infrastructure.track_record_port as port
from app.trading.domain.budget import CostEvent, RunTermination
from app.trading.domain.decision_memo import DecisionMemo, EvidenceQuality, Verdict
from app.trading.domain.proposal import Ruling, Side, propose
from app.trading.domain.technical_report import TechnicalIndicators, TechnicalReport
from app.trading.domain.track_record import entry_from_run, run_kind
from app.trading.interface.runner import RunOutcome, record_finished_run

AS_OF = date(2026, 12, 11)  # a Friday
RUN_AT = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)


def _technical(close: float = 439.91) -> TechnicalReport:
    return TechnicalReport(
        ticker="MSFT",
        as_of_date=AS_OF,
        data_source="yfinance",
        bars_used=250,
        indicators=TechnicalIndicators(last_close=close, atr_14=15.93),
        interpretation="",
    )


def _cost(node: str, model: str) -> CostEvent:
    return CostEvent(
        event_id=f"{node}:1",
        node=node,
        model=model,
        input_tokens=1,
        output_tokens=1,
        cache_creation_input_tokens=0,
        cache_read_input_tokens=0,
        usd=0.001,
    )


def _state(**overrides) -> dict:
    proposal = propose(Side.BUY, _technical(), "reasons")
    memo = DecisionMemo(
        ticker="MSFT",
        bull_case="",
        bear_case="",
        research_thesis="",
        risk_debate_summary="",
        technical_signal="",
        reasoning="",
        verdict=Verdict.BUY,
        proposal=proposal,
        ruling=Ruling.HALVE,
        evidence_quality=EvidenceQuality(
            score=0.0, analyst_coverage=1.0, panel_dispersion=0.0, guard_flags=0
        ),
        data_as_of_date=AS_OF,
    )
    state = {
        "ticker": "MSFT",
        "as_of_date": AS_OF,
        "technical_report": _technical(),
        "decision_memo": memo,
        "cost_events": [
            _cost("fundamentals", "claude-haiku-5-5"),
            _cost("bull", "gpt-6-luna"),
            _cost("bull", "gpt-6-luna"),
        ],
    }
    return {**state, **overrides}


def test_an_entry_holds_every_field_of_d42():
    entry = entry_from_run(
        _state(), thread_id="t1", run_at=RUN_AT, latest_close=AS_OF, git_commit="abc123"
    )

    assert entry is not None
    assert (entry.ticker, entry.as_of, entry.run_at, entry.thread_id) == (
        "MSFT",
        AS_OF,
        RUN_AT,
        "t1",
    )
    assert (entry.kind, entry.verdict, entry.ruling) == ("live", Verdict.BUY, Ruling.HALVE)
    assert entry.proposal is not None and entry.proposal.size == pytest.approx(0.10)
    assert entry.as_of_close == 439.91
    assert entry.models == {"fundamentals": "claude-haiku-5-5", "bull": "gpt-6-luna"}
    assert entry.git_commit == "abc123"


def test_a_run_without_a_technical_report_has_no_close():
    entry = entry_from_run(
        _state(technical_report=None),
        thread_id="t1",
        run_at=RUN_AT,
        latest_close=AS_OF,
        git_commit="abc123",
    )
    assert entry is not None and entry.as_of_close is None


@pytest.mark.parametrize(
    ("as_of", "latest_close", "kind"),
    [
        # Run on Saturday 2026-12-12: the most recent close is Friday's.
        (date(2026, 12, 11), date(2026, 12, 11), "live"),
        (date(2026, 12, 10), date(2026, 12, 11), "backdated"),
        # as_of on the weekend itself starts from Friday's close: still live.
        (date(2026, 12, 12), date(2026, 12, 11), "live"),
        # Run on Thanksgiving (2026-11-26, market shut): Wednesday is the last close.
        (date(2026, 11, 25), date(2026, 11, 25), "live"),
        (date(2026, 11, 24), date(2026, 11, 25), "backdated"),
    ],
)
def test_live_means_no_close_after_as_of(as_of, latest_close, kind):
    assert run_kind(as_of, latest_close) == kind


@pytest.mark.parametrize(
    "terminated", [RunTermination.DEADLINE_EXCEEDED, RunTermination.BUDGET_EXCEEDED]
)
def test_an_aborted_run_has_no_entry(terminated):
    state = _state(run_terminated_by=terminated)
    assert (
        entry_from_run(state, thread_id="t", run_at=RUN_AT, latest_close=AS_OF, git_commit="c")
        is None
    )


def test_a_run_with_no_memo_has_no_entry():
    state = _state(decision_memo=None)
    assert (
        entry_from_run(state, thread_id="t", run_at=RUN_AT, latest_close=AS_OF, git_commit="c")
        is None
    )


def test_a_finished_run_appends_one_line_that_reads_back_equal(tmp_path):
    path = tmp_path / "track-record.jsonl"
    outcome = RunOutcome("started", "t1", result=_state())

    entry = record_finished_run(
        outcome, git_commit="abc123", latest_close=lambda: date(2026, 12, 11), path=path
    )

    assert len(path.read_text().splitlines()) == 1
    assert port.read_entries(path) == [entry]


def test_a_resumed_run_is_appended_too(tmp_path):
    path = tmp_path / "track-record.jsonl"
    outcome = RunOutcome("resumed", "t1", result=_state())
    record_finished_run(outcome, git_commit="c", latest_close=lambda: AS_OF, path=path)
    assert len(port.read_entries(path)) == 1


def _never() -> date:
    raise AssertionError("the latest close is looked up only for an entry")


@pytest.mark.parametrize(
    "outcome",
    [
        RunOutcome(
            "started", "t", result=_state(run_terminated_by=RunTermination.DEADLINE_EXCEEDED)
        ),
        RunOutcome("started", "t", result=_state(run_terminated_by=RunTermination.BUDGET_EXCEEDED)),
        RunOutcome("completed", "t", result=_state()),  # a replay was logged when it ran
        RunOutcome("refused", "t", refusal="stale"),
    ],
    ids=["aborted", "over-the-cap", "replayed", "refused"],
)
def test_runs_that_did_not_just_finish_append_nothing(tmp_path, outcome):
    path = tmp_path / "track-record.jsonl"
    assert record_finished_run(outcome, git_commit="c", latest_close=_never, path=path) is None
    assert not path.exists()


def test_entries_append_after_the_existing_ones(tmp_path):
    path = tmp_path / "track-record.jsonl"
    for thread in ("t1", "t2"):
        record_finished_run(
            RunOutcome("started", thread, result=_state()),
            git_commit="c",
            latest_close=lambda: AS_OF,
            path=path,
        )
    assert [e.thread_id for e in port.read_entries(path)] == ["t1", "t2"]


def test_a_missing_track_record_reads_as_empty(tmp_path):
    assert port.read_entries(tmp_path / "none.jsonl") == []


def test_the_latest_close_is_the_benchmarks_last_bar(monkeypatch):
    index = pd.DatetimeIndex(["2026-12-10", "2026-12-11"], tz="America/New_York")
    bars = pd.DataFrame({"Close": [1.0, 2.0]}, index=index)
    asked = []

    def ticker(symbol):
        def history(**kw):
            asked.append((symbol, kw["start"], kw["end"]))
            return bars

        return SimpleNamespace(history=history)

    monkeypatch.setattr(port.yf, "Ticker", ticker)
    assert port.latest_close_date(date(2026, 12, 13)) == date(2026, 12, 11)
    # `end` is exclusive at the vendor: the day itself is included.
    assert asked == [("QQQ", date(2026, 12, 3), date(2026, 12, 14))]


def test_the_git_commit_is_this_checkout():
    assert re.fullmatch(r"[0-9a-f]{12}(-dirty)?", port.git_commit())


@pytest.mark.parametrize(("status", "commit"), [("", "abc"), (" M app/x.py", "abc-dirty")])
def test_dirty_means_a_changed_tracked_file_other_than_the_track_record(
    monkeypatch, status, commit
):
    asked = []

    def git(*args):
        asked.append(args)
        return "abc" if args[0] == "rev-parse" else status

    monkeypatch.setattr(port, "_git", git)
    assert port.git_commit() == commit
    assert asked[1][-1] == ":!docs/track-record.jsonl"
