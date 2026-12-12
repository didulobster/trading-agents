"""As-printed closes on given dates: split adjustment undone, bounded at as_of."""

import asyncio
from datetime import date

import pandas as pd
import pytest

from app.trading.domain.errors import VendorError
from app.trading.infrastructure import price_data_port as pdp

NY = "America/New_York"


def _bars(closes: dict[str, float]) -> pd.DataFrame:
    """Daily bars shaped like yfinance's: a tz-aware index, Close and Volume."""
    idx = pd.DatetimeIndex([pd.Timestamp(d, tz=NY) for d in closes])
    return pd.DataFrame({"Close": list(closes.values()), "Volume": 100}, index=idx)


def _splits(ratios: dict[str, float]) -> pd.Series:
    idx = pd.DatetimeIndex([pd.Timestamp(f"{d} 09:30", tz=NY) for d in ratios])
    return pd.Series(list(ratios.values()), index=idx, dtype=float)


NO_SPLITS = _splits({})
WEEK = _bars({"2023-12-13": 108.97, "2023-12-14": 110.65, "2023-12-15": 112.97})


def test_takes_the_close_on_a_trading_day():
    point = pdp._close_on(WEEK, NO_SPLITS, date(2023, 12, 14))
    assert point is not None

    assert (point.traded, point.close) == (date(2023, 12, 14), 110.65)


def test_a_closed_market_day_takes_the_last_close_before_it_and_says_which():
    point = pdp._close_on(WEEK, NO_SPLITS, date(2023, 12, 17))  # a Sunday
    assert point is not None

    assert (point.requested, point.traded) == (date(2023, 12, 17), date(2023, 12, 15))


def test_a_later_split_is_multiplied_back_in():
    """AVGO, 2023-12-14: Yahoo gives 110.65 after its 10-for-1 split of
    2024-07-15; the close that printed that day was 1,106.50."""
    point = pdp._close_on(WEEK, _splits({"2024-07-15": 10.0}), date(2023, 12, 14))
    assert point is not None

    assert point.close == pytest.approx(1_106.5)


def test_a_split_on_the_trading_day_itself_is_already_in_that_close():
    bars = _bars({"2024-07-15": 160.0})

    point = pdp._close_on(bars, _splits({"2024-07-15": 10.0}), date(2024, 7, 15))
    assert point is not None

    assert point.close == 160.0


def test_every_later_split_is_applied():
    point = pdp._close_on(WEEK, _splits({"2024-01-10": 2.0, "2025-06-02": 3.0}), date(2023, 12, 14))
    assert point is not None

    assert point.close == pytest.approx(110.65 * 6)


def test_a_date_before_the_first_bar_has_no_price():
    assert pdp._close_on(WEEK, NO_SPLITS, date(2023, 12, 12)) is None


def test_a_close_older_than_the_staleness_limit_is_not_used():
    assert pdp._close_on(WEEK, NO_SPLITS, date(2023, 12, 21)) is None


def test_asking_for_a_date_after_as_of_is_refused():
    with pytest.raises(ValueError, match="Lookahead"):
        asyncio.run(pdp.get_closes_on("TICK", [date(2024, 1, 2)], as_of=date(2024, 1, 1)))


class _FakeTicker:
    """Stands in for yf.Ticker; records how history() was called."""

    def __init__(self, bars, splits):
        self._bars, self.splits, self.calls = bars, splits, []

    def history(self, **kwargs):
        self.calls.append(kwargs)
        return self._bars


def test_fetch_asks_for_closes_not_adjusted_for_dividends(monkeypatch):
    fake = _FakeTicker(WEEK, NO_SPLITS)
    monkeypatch.setattr(pdp.yf, "Ticker", lambda ticker: fake)

    closes = asyncio.run(pdp.get_closes_on("TICK", [date(2023, 12, 14)], as_of=date(2023, 12, 14)))

    assert fake.calls[0]["auto_adjust"] is False
    point = closes[date(2023, 12, 14)]
    assert point is not None
    assert point.close == 110.65


def test_no_bars_at_all_is_a_vendor_error(monkeypatch):
    monkeypatch.setattr(pdp.yf, "Ticker", lambda ticker: _FakeTicker(_bars({}), NO_SPLITS))

    with pytest.raises(VendorError):
        asyncio.run(pdp.get_closes_on("TICK", [date(2023, 12, 14)], as_of=date(2023, 12, 14)))
