"""Step 1.4: a valuation run sees nothing published after its as_of date.

The fakes return everything they have, including filings and price bars from
after as_of, the way a vendor answering "now" would. The report must still be
built only from what was public on as_of.

Filings (June fiscal year-end):
  10-K A23  filed 2023-07-27  FY2023
  10-K A24  filed 2024-07-30  FY2024
  10-Q Q25  filed 2025-04-29  cover shares 7,420
  10-K A25  filed 2025-07-30  FY2025, cover shares 7,430
"""

import asyncio
from datetime import date

import pandas as pd

from app.trading.domain.financial_facts import Fact
from app.trading.infrastructure import price_data_port, valuation_port

NY = "America/New_York"
A25_FILED = date(2025, 7, 30)
DAY_BEFORE = date(2025, 7, 29)


def _filing(accn, form, filed):
    return {"accn": accn, "form": form, "filed": filed}


A23 = _filing("A23", "10-K", "2023-07-27")
A24 = _filing("A24", "10-K", "2024-07-30")
Q25 = _filing("Q25", "10-Q", "2025-04-29")
A25 = _filing("A25", "10-K", "2025-07-30")


def _year(fy, filing, val):
    return {"start": f"{fy - 1}-07-01", "end": f"{fy}-06-30", **filing, "val": val}


def _instant(end, filing, val):
    return {"end": end, **filing, "val": val}


COMPANYFACTS = {
    "facts": {
        "dei": {
            "EntityCommonStockSharesOutstanding": {
                "units": {
                    "shares": [
                        _instant("2023-07-20", A23, 7_400),
                        _instant("2024-07-20", A24, 7_410),
                        _instant("2025-04-20", Q25, 7_420),
                        _instant("2025-07-20", A25, 7_430),
                    ]
                }
            }
        },
        "us-gaap": {
            "NetIncomeLoss": {
                "units": {
                    "USD": [
                        _year(2023, A23, 70),
                        _year(2024, A24, 88),
                        _year(2025, A25, 101),
                    ]
                }
            },
        },
    }
}

# 2024-07-25 is A23's filing date plus 364 days: the lag of DAY_BEFORE
# after A24, the latest 10-K on that day.
BARS = pd.DataFrame(
    {"Close": [330.0, 400.0, 420.0, 510.0, 520.0], "Volume": 100},
    index=pd.DatetimeIndex(
        [
            pd.Timestamp(d, tz=NY)
            for d in ("2023-07-27", "2024-07-25", "2024-07-30", "2025-07-29", "2025-07-30")
        ]
    ),
)


class _Yahoo:
    """Returns every bar it has, whatever window is asked for."""

    splits = pd.Series([], dtype=float, index=pd.DatetimeIndex([], tz=NY))

    def history(self, **kwargs):
        return BARS


def _run(monkeypatch, as_of):
    async def fake_fetch(ticker, user_agent):
        return COMPANYFACTS

    monkeypatch.setattr(valuation_port, "fetch_companyfacts", fake_fetch)
    monkeypatch.setattr(price_data_port.yf, "Ticker", lambda ticker: _Yahoo())
    return asyncio.run(valuation_port.get_valuation_report("TICK", as_of, user_agent="test"))


def _dates_used(report):
    """Every filed date and trading date the report was built from."""
    facts = [report.shares] + [v for y in report.years for _, v in y if isinstance(v, Fact)]
    prices = [report.price, *report.year_prices.values()]
    return (
        [y.filed for y in report.years]
        + [f.filed for f in facts if f]
        + [p.traded for p in prices if p]
    )


def _present[T](value: T | None) -> T:
    assert value is not None
    return value


def test_one_day_before_a_10k_is_filed_the_report_uses_the_previous_year(monkeypatch):
    report = _run(monkeypatch, DAY_BEFORE)

    assert [y.accession for y in report.years] == ["A24", "A23"]
    assert report.years[0].net_income is not None
    assert report.years[0].net_income.value == 88


def test_one_day_before_the_current_share_count_is_the_10q_not_the_coming_10k(monkeypatch):
    report = _run(monkeypatch, DAY_BEFORE)

    assert report.shares is not None
    assert (report.shares.accession, report.shares.value) == ("Q25", 7_420)


def test_one_day_before_the_price_is_that_day_close_not_the_filing_day(monkeypatch):
    report = _run(monkeypatch, DAY_BEFORE)

    assert report.price is not None
    assert (report.price.traded, report.price.close) == (DAY_BEFORE, 510.0)


def test_nothing_in_the_report_is_dated_after_as_of(monkeypatch):
    report = _run(monkeypatch, DAY_BEFORE)

    assert max(_dates_used(report)) <= DAY_BEFORE


def test_past_years_are_priced_at_the_same_lag_after_their_filing(monkeypatch):
    """DAY_BEFORE is 364 days after A24 was filed; A23 + 364 days = 2024-07-25."""
    report = _run(monkeypatch, DAY_BEFORE)

    prices = {end: _present(p) for end, p in report.year_prices.items()}
    assert {end: (p.traded, p.close) for end, p in prices.items()} == {
        date(2023, 6, 30): (date(2024, 7, 25), 400.0),
    }


def test_on_the_filing_day_itself_the_new_10k_is_used(monkeypatch):
    report = _run(monkeypatch, A25_FILED)

    assert [y.accession for y in report.years] == ["A25", "A24", "A23"]
    assert report.shares is not None and report.price is not None
    assert (report.shares.accession, report.price.close) == ("A25", 520.0)
    prices = {end: _present(p) for end, p in report.year_prices.items()}
    assert {end: p.close for end, p in prices.items()} == {
        date(2024, 6, 30): 420.0,
        date(2023, 6, 30): 330.0,
    }
