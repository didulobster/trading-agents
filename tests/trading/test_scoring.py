"""Step 4.2: excess return, the bar and the report (D40, D41, D46, D47, D50)."""

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

import app.trading.infrastructure.track_record_port as port
from app.trading.domain.decision_memo import Verdict
from app.trading.domain.scoring import Score, excess_return, read_bar, render_report, score
from app.trading.domain.track_record import RunKind, TrackRecordEntry

START = date(2026, 1, 5)
MODELS = {"bull_turn": "gpt-6-luna"}


def _calendar(n: int) -> list[date]:
    return [START + timedelta(days=i) for i in range(n)]


def _line(first: float, last: float, n: int = 64) -> dict[date, float]:
    """Closes moving straight from `first` to `last` over n bars."""
    days = _calendar(n)
    return {d: first + (last - first) * i / (n - 1) for i, d in enumerate(days)}


def _entry(
    verdict=Verdict.HOLD, kind: RunKind = "live", models=MODELS, as_of=START
) -> TrackRecordEntry:
    return TrackRecordEntry(
        ticker="MSFT",
        as_of=as_of,
        run_at=datetime(2026, 1, 5, tzinfo=UTC),
        thread_id="t",
        kind=kind,
        verdict=verdict,
        ruling=None,
        proposal=None,
        as_of_close=None,
        models=models,
        git_commit="c",
    )


def _scored(verdict, excess, kind: RunKind = "live", models=MODELS) -> Score:
    return Score(entry=_entry(verdict, kind, models), excess={21: excess, 63: excess, 126: None})


def test_excess_return_is_the_tickers_change_less_the_benchmarks():
    # 100 -> 110 is +10%, QQQ 100 -> 105 is +5%: 5 points over 63 trading days.
    assert excess_return(_line(100, 110), _line(100, 105), START, 63) == pytest.approx(0.05)


def test_a_horizon_not_reached_has_no_score_not_zero():
    assert excess_return(_line(100, 110), _line(100, 105), START, 64) is None


def test_horizons_count_the_benchmarks_trading_days_from_the_last_close():
    friday, monday, tuesday = date(2026, 12, 11), date(2026, 12, 14), date(2026, 12, 15)
    benchmark = {friday: 100.0, monday: 102.0, tuesday: 104.0}
    ticker = {friday: 50.0, monday: 55.0, tuesday: 60.0}
    # as_of Saturday starts from Friday's close; one trading day on is Monday.
    assert excess_return(ticker, benchmark, date(2026, 12, 12), 1) == pytest.approx(0.10 - 0.02)
    assert excess_return(ticker, benchmark, date(2026, 12, 12), 2) == pytest.approx(0.20 - 0.04)


def test_a_score_covers_every_horizon():
    scored = score(_entry(), _line(100, 110), _line(100, 105))
    assert set(scored.excess) == {21, 63, 126}
    assert scored.excess[63] == pytest.approx(0.05)
    assert scored.excess[126] is None


def test_seven_buys_are_not_readable():
    scores = [_scored(Verdict.BUY, 0.05)] * 7 + [_scored(Verdict.HOLD, 0.0)]
    assert read_bar(scores).status == "not readable"
    assert read_bar(scores).buys == 7


def test_eight_buys_above_zero_and_above_holds_pass():
    scores = [_scored(Verdict.BUY, 0.02)] * 8 + [_scored(Verdict.HOLD, 0.01)]
    bar = read_bar(scores)
    assert (bar.status, bar.buys) == ("pass", 8)
    assert bar.buy_mean == pytest.approx(0.02) and bar.hold_mean == pytest.approx(0.01)


def test_buys_above_zero_but_below_holds_fail():
    scores = [_scored(Verdict.BUY, 0.02)] * 8 + [_scored(Verdict.HOLD, 0.03)]
    assert read_bar(scores).status == "fail"


def test_buys_below_zero_fail_even_above_holds():
    scores = [_scored(Verdict.BUY, -0.01)] * 8 + [_scored(Verdict.HOLD, -0.03)]
    assert read_bar(scores).status == "fail"


def test_without_a_scored_hold_the_bar_is_not_readable():
    assert read_bar([_scored(Verdict.BUY, 0.05)] * 8).status == "not readable"


def test_backdated_runs_never_count_toward_the_bar():
    scores = [_scored(Verdict.BUY, 0.05, kind="backdated")] * 8 + [_scored(Verdict.HOLD, 0.0)]
    assert read_bar(scores).status == "not readable"
    assert read_bar(scores).buys == 0


def test_buys_without_a_63_day_score_do_not_count():
    unscored = Score(entry=_entry(Verdict.BUY), excess={21: 0.05, 63: None, 126: None})
    scores = [unscored] * 8 + [_scored(Verdict.HOLD, 0.0)]
    assert read_bar(scores).buys == 0


def test_series_with_different_models_are_reported_apart():
    other = {"bull_turn": "another-model"}
    report = render_report([_scored(Verdict.HOLD, 0.01), _scored(Verdict.HOLD, 0.02, models=other)])
    assert "Series 1 (gpt-6-luna)" in report
    assert "Series 2 (another-model)" in report


def test_a_node_that_spent_nothing_does_not_split_a_series():
    """Step 4's pilot: MSFT's news returned no articles, so its run has no
    news cost event and no news model, yet nothing ran on another model."""
    full = {"bull_turn": "gpt-6-luna", "news": "gpt-6-luna"}
    no_news = {"bull_turn": "gpt-6-luna"}
    report = render_report(
        [_scored(Verdict.HOLD, 0.01, models=full), _scored(Verdict.HOLD, 0.02, models=no_news)]
    )
    assert "Series 1 (gpt-6-luna)" in report
    assert "Series 2" not in report


def test_a_shared_node_on_another_model_splits_a_series():
    a = {"bull_turn": "gpt-6-luna", "trader": "claude-haiku-5-5"}
    b = {"bull_turn": "gpt-6-luna", "trader": "gpt-6-luna"}
    report = render_report(
        [_scored(Verdict.HOLD, 0.01, models=a), _scored(Verdict.HOLD, 0.02, models=b)]
    )
    assert "Series 1 (claude-haiku-5-5, gpt-6-luna)" in report
    assert "Series 2 (gpt-6-luna)" in report


def test_the_report_labels_backdated_scores_an_upper_bound():
    report = render_report([_scored(Verdict.BUY, 0.05, kind="backdated")])
    assert "backdated: an upper bound, not evidence: 1 memos" in report
    assert "bar:" not in report  # the bar is read on live runs only


def test_the_report_shows_means_counts_and_the_bar():
    report = render_report(
        [_scored(Verdict.BUY, 0.04), _scored(Verdict.BUY, 0.02), _scored(Verdict.HOLD, -0.01)]
    )
    assert (
        "buy          2   21d: +3.0 pts (n=2)   63d: +3.0 pts (n=2)   126d: not reached" in report
    )
    assert "hold         1   21d: -1.0 pts (n=1)" in report
    assert "bar: not readable, 2 of 8 buys scored at 63 days" in report


def test_unresolved_is_counted_not_scored():
    report = render_report([_scored(Verdict.UNRESOLVED, 0.5)])
    assert "unresolved   1   counted, not scored" in report


def test_an_empty_track_record_says_so():
    assert render_report([]) == "The track record is empty."


def test_adjusted_closes_ask_the_vendor_for_split_and_dividend_adjusted_bars(monkeypatch):
    index = pd.DatetimeIndex(["2026-12-10", "2026-12-11"], tz="America/New_York")
    asked = []

    def ticker(symbol):
        def history(**kw):
            asked.append((symbol, kw))
            return pd.DataFrame({"Close": [1.5, 2.5]}, index=index)

        return SimpleNamespace(history=history)

    monkeypatch.setattr(port.yf, "Ticker", ticker)
    closes = port.adjusted_closes("NFLX", date(2026, 12, 1))
    assert closes == {date(2026, 12, 10): 1.5, date(2026, 12, 11): 2.5}
    assert asked[0][0] == "NFLX" and asked[0][1]["auto_adjust"] is True
