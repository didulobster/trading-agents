from pathlib import Path

import pandas as pd
import pytest

from app.trading.application.technical_indicators import compute_indicators, derive_relations
from app.trading.domain.technical_report import TechnicalIndicators

FIXTURE = Path(__file__).resolve().parents[2] / "tests/fixtures/avgo_ohlcv_sample.csv"


def test_compute_indicators_known_values():
    """Deterministic regression test: the expected values below were recorded
    by running compute_indicators() once against the frozen fixture on
    2026-08-16, using pandas_ta_classic==0.6.52. This catches regressions in
    the indicator math or a library upgrade silently changing column
    names/output (see technical_indicators.py's module docstring flag on
    pandas-ta-classic column naming).

    It pins that the numbers are *stable*, not that they are *right* — a
    library computing RSI by the wrong convention would be frozen in here
    just as faithfully. The independent-implementation tests below cover
    that second question.
    """
    df = pd.read_csv(FIXTURE, index_col=0, parse_dates=True)
    result = compute_indicators(df)

    assert result.sma_50 == pytest.approx(390.3289, abs=0.01)
    assert result.sma_200 == pytest.approx(368.2457, abs=0.01)
    assert result.rsi_14 == pytest.approx(46.5099, abs=0.01)
    assert result.macd == pytest.approx(6.7920, abs=0.01)
    assert result.macd_signal == pytest.approx(6.2253, abs=0.01)
    assert result.macd_histogram == pytest.approx(0.5667, abs=0.01)
    assert result.bb_upper == pytest.approx(434.5317, abs=0.01)
    assert result.bb_mid == pytest.approx(399.4885, abs=0.01)
    assert result.bb_lower == pytest.approx(364.4453, abs=0.01)
    assert result.last_close == pytest.approx(392.9900, abs=0.01)
    assert result.volume_vs_20d_avg == pytest.approx(1.6262, abs=0.01)
    assert result.atr_14 == pytest.approx(16.6224, abs=0.01)  # recorded 2026-12-13


def test_compute_indicators_handles_insufficient_history_for_sma_200():
    """sma_200 should be None, not raise, when fewer than 200 valid bars exist —
    the _last_valid guard's actual reason for existing."""
    df = pd.read_csv(FIXTURE, index_col=0, parse_dates=True).tail(60)
    result = compute_indicators(df)

    assert result.sma_200 is None
    assert result.sma_50 is not None


def test_too_short_for_the_bands_gives_none_not_a_crash():
    """pandas_ta_classic returns None, not a frame, for Bollinger bands under
    20 bars. The SMAs already came back None in that case; the bands raised."""
    df = pd.read_csv(FIXTURE, index_col=0, parse_dates=True).tail(19)
    result = compute_indicators(df)

    assert result.bb_upper is None and result.bb_mid is None and result.bb_lower is None
    assert result.last_close == df["Close"].iloc[-1]


# ---------------------------------------------------------------------------
# Independent verification of the indicator math.
#
# The regression test above pins pandas-ta-classic's output against itself, so
# it cannot tell a correct calculation from a consistently wrong one. These
# recompute the same indicators from their textbook definitions using nothing
# but pandas, and compare.
#
# Cross-checked once against the `ta` package (a separate codebase, not another
# call into pandas-ta-classic) on 2026-08-19: RSI, MACD line/signal/histogram,
# both SMAs and all three Bollinger bands agreed to six decimal places. `ta` is
# deliberately not a project dependency — these hand-rolled versions give the
# same independence permanently, without one.
# ---------------------------------------------------------------------------


def _wilder_rsi(close: pd.Series, length: int = 14) -> float:
    """RSI from Wilder's original definition: seed the average gain/loss with a
    simple mean of the first `length` periods, then smooth recursively by
    ((prev * (length - 1)) + current) / length.

    Written as an explicit loop rather than a pandas one-liner because the
    point is to share no code path, and no convention assumption, with the
    library under test.
    """
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.iloc[1 : length + 1].mean()
    avg_loss = loss.iloc[1 : length + 1].mean()
    for i in range(length + 1, len(close)):
        avg_gain = (avg_gain * (length - 1) + gain.iloc[i]) / length
        avg_loss = (avg_loss * (length - 1) + loss.iloc[i]) / length

    return 100 - 100 / (1 + avg_gain / avg_loss)


def _sma_rsi(close: pd.Series, length: int = 14) -> float:
    """The other RSI convention — a plain mean of the last `length` gains and
    losses, with no Wilder smoothing. Present only to show what a convention
    mismatch would look like, not as a correctness reference."""
    delta = close.diff()
    gain = delta.clip(lower=0).tail(length).mean()
    loss = (-delta.clip(upper=0)).tail(length).mean()
    return 100 - 100 / (1 + gain / loss)


def test_rsi_matches_an_independent_wilder_implementation():
    """pandas-ta-classic's RSI is Wilder-smoothed, confirmed against a
    from-scratch implementation rather than assumed from its documentation."""
    df = pd.read_csv(FIXTURE, index_col=0, parse_dates=True)
    result = compute_indicators(df)

    assert result.rsi_14 == pytest.approx(_wilder_rsi(df["Close"]), abs=1e-4)


def test_macd_matches_an_independent_ema_implementation():
    """MACD line, signal and histogram against plain pandas EWMs with
    adjust=False, the standard recursive EMA. By 251 bars any difference in
    how the initial EMA is seeded has long since decayed, so this should be
    an exact match rather than a close one."""
    df = pd.read_csv(FIXTURE, index_col=0, parse_dates=True)
    close = df["Close"]
    result = compute_indicators(df)

    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    signal = macd.ewm(span=9, adjust=False).mean()

    assert abs(result.macd - macd.iloc[-1]) < 1e-4
    assert abs(result.macd_signal - signal.iloc[-1]) < 1e-4
    assert abs(result.macd_histogram - (macd.iloc[-1] - signal.iloc[-1])) < 1e-4


def test_the_wrong_rsi_convention_would_be_caught():
    """Establishes that the check above can actually discriminate.

    A test asserting agreement proves nothing unless disagreement is
    reachable: on this fixture the SMA-smoothed convention gives ~54.5
    against Wilder's ~46.5, a gap of roughly 8 points. So if a library
    upgrade quietly switched conventions, the Wilder comparison would fail by
    a wide margin rather than drift inside its tolerance.
    """
    df = pd.read_csv(FIXTURE, index_col=0, parse_dates=True)
    close = df["Close"]

    assert abs(_wilder_rsi(close) - _sma_rsi(close)) > 5.0


def _wilder_atr(df: pd.DataFrame, length: int = 14) -> float:
    """ATR from Wilder's definition: true range is the largest of high − low,
    |high − previous close| and |low − previous close|; seed with the plain
    mean of the first `length` true ranges, then smooth recursively by
    ((prev * (length - 1)) + current) / length. A loop, sharing no code path
    with the library under test."""
    high, low, close = df["High"], df["Low"], df["Close"]
    true_ranges = [
        max(
            high.iloc[i] - low.iloc[i],
            abs(high.iloc[i] - close.iloc[i - 1]),
            abs(low.iloc[i] - close.iloc[i - 1]),
        )
        for i in range(1, len(df))
    ]
    atr = sum(true_ranges[:length]) / length
    for tr in true_ranges[length:]:
        atr = (atr * (length - 1) + tr) / length
    return atr


def test_atr_matches_an_independent_wilder_implementation():
    """Step 3 sizes positions on ATR (D29). By 251 bars any difference in
    seeding has decayed, so the match is exact to 1e-4."""
    df = pd.read_csv(FIXTURE, index_col=0, parse_dates=True)
    assert compute_indicators(df).atr_14 == pytest.approx(_wilder_atr(df), abs=1e-4)


def test_atr_of_bars_with_one_constant_range_is_that_range():
    """Hand-computed: every bar spans 2.00 around an unchanged close, so every
    true range is 2.00, and so is any average of them."""
    bars = pd.DataFrame(
        {"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.0, "Volume": 1000},
        index=pd.date_range("2026-01-01", periods=30),
    )
    assert compute_indicators(bars).atr_14 == pytest.approx(2.0)


def test_too_short_for_an_atr_gives_none():
    df = pd.read_csv(FIXTURE, index_col=0, parse_dates=True).tail(5)
    assert compute_indicators(df).atr_14 is None


def test_atr_is_stated_with_its_share_of_the_close():
    # 15.93 / 439.91 = 3.62%.
    relations = derive_relations(TechnicalIndicators(last_close=439.91, atr_14=15.93))
    assert relations == [
        "ATR(14), the average daily range over 14 days, is 15.93 (3.62% of the last close)"
    ]
