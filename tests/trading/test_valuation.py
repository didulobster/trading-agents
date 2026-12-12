"""Valuation report rules, on figures small enough to check by hand.

Every year below reports the same fundamentals, so only the price moves:
  operating cash flow 150, capex 50  -> FCF 100
  operating income 200, net income 160, debt 300, cash 100
  100 shares on every cover page

  year        price  market cap  FCF yield   EV/EBIT            P/E
  FY2022      20     2000        0.05        (2000+200)/200=11   12.5
  FY2023      30     3000        0.0333      16                 18.75
  FY2024      25     2500        0.04        13.5               15.625
  medians                        0.04        13.5               15.625
  current     20     2000        0.05        11                 12.5
  current / median               1.25        0.815              0.8
  band                           CHEAP       FAIR               CHEAP (boundary)
"""

from datetime import date

import pytest

from app.trading.domain.financial_facts import AnnualFacts, Fact
from app.trading.domain.price_point import PricePoint
from app.trading.domain.valuation import MultipleName as M
from app.trading.domain.valuation import ValuationBand as B
from app.trading.domain.valuation import (
    band_for,
    build_valuation_report,
    overall_band,
    pricing_dates,
)

AS_OF = date(2025, 12, 1)


def _fact(value):
    return Fact(tag="Tag", value=value, accession="A", filed=date(2025, 1, 1))


def _year(
    fy: int,
    *,
    ocf: float | None = 150,
    capex: float | None = 50,
    oi: float | None = 200,
    ni: float | None = 160,
    debt: float | None = 300,
    cash: float | None = 100,
    shares: float | None = 100,
):
    """A 10-K for fiscal year `fy`, ending 30 June and filed 30 July."""
    f = lambda v: None if v is None else _fact(v)  # noqa: E731
    return AnnualFacts(
        accession=f"A{fy}",
        filed=date(fy, 7, 30),
        period_end=date(fy, 6, 30),
        operating_cash_flow=f(ocf),
        capital_expenditure=f(capex),
        operating_income=f(oi),
        net_income=f(ni),
        total_debt=f(debt),
        cash=f(cash),
        shares_outstanding=f(shares),
    )


def _price(day, close):
    return PricePoint(requested=day, traded=day, close=close, source="test")


def _report(years, current_price=20, year_closes=None):
    year_closes = year_closes or {2024: 25, 2023: 30, 2022: 20}
    return build_valuation_report(
        "TICK",
        AS_OF,
        years,
        price=_price(AS_OF, current_price),
        shares=_fact(100),
        year_prices={date(fy, 6, 30): _price(date(fy, 7, 30), c) for fy, c in year_closes.items()},
    )


YEARS = [_year(2025), _year(2024), _year(2023), _year(2022)]


def _by_name(report):
    return {m.name: m for m in report.multiples}


def test_hand_worked_example():
    report = _report(YEARS)
    m = _by_name(report)

    assert m[M.FCF_YIELD].current == pytest.approx(0.05)
    assert m[M.EV_EBIT].current == pytest.approx(11)
    assert m[M.PE].current == pytest.approx(12.5)
    assert m[M.FCF_YIELD].median == pytest.approx(0.04)
    assert m[M.EV_EBIT].median == pytest.approx(13.5)
    assert m[M.PE].median == pytest.approx(15.625)
    assert [m[n].band for n in M] == [B.CHEAP, B.FAIR, B.CHEAP]
    assert report.band == B.CHEAP
    assert report.gaps == []


def test_history_is_keyed_by_period_end_and_priced_at_each_filing_date():
    pe = _by_name(_report(YEARS))[M.PE]

    assert pe.history == pytest.approx(
        {
            date(2024, 6, 30): 15.625,
            date(2023, 6, 30): 18.75,
            date(2022, 6, 30): 12.5,
        }
    )


@pytest.mark.parametrize(
    "name, current, band",
    [
        (M.PE, 8.0, B.CHEAP),  # exactly 0.8x the median
        (M.PE, 8.1, B.FAIR),
        (M.PE, 11.9, B.FAIR),
        (M.PE, 12.0, B.EXPENSIVE),  # exactly 1.2x
        (M.FCF_YIELD, 12.0, B.CHEAP),  # higher yield is cheaper
        (M.FCF_YIELD, 8.0, B.EXPENSIVE),
        (M.FCF_YIELD, -1.0, B.EXPENSIVE),  # negative FCF now, positive before
    ],
)
def test_band_edges_against_a_median_of_ten(name, current, band):
    assert band_for(name, current, 10.0) == band


def test_a_loss_makes_pe_not_meaningful_and_says_why():
    report = _report([_year(2025, ni=-5), *YEARS[1:]])
    pe = _by_name(report)[M.PE]

    assert (pe.current, pe.band) == (None, None)
    assert "current (FY ending 2025-06-30) P/E: net income is zero or negative" in report.gaps
    assert report.band == B.FAIR  # FCF yield CHEAP, EV/EBIT FAIR: 1 of 2 is not a majority


def test_an_operating_loss_makes_ev_ebit_not_meaningful_and_says_why():
    report = _report([_year(2025, oi=-20), *YEARS[1:]])

    assert _by_name(report)[M.EV_EBIT].current is None
    assert (
        "current (FY ending 2025-06-30) EV/EBIT: operating income is zero or negative"
        in report.gaps
    )


def test_two_bands_that_disagree_give_fair():
    assert overall_band([B.CHEAP, B.EXPENSIVE, None]) == B.FAIR


def test_no_band_with_a_majority_gives_fair():
    assert overall_band([B.CHEAP, B.FAIR, B.EXPENSIVE]) == B.FAIR


def test_fewer_than_two_bands_gives_no_overall_band():
    assert overall_band([B.CHEAP, None, None]) is None


def test_a_missing_figure_is_named_in_the_gaps():
    report = _report([_year(2025, debt=None), *YEARS[1:]])

    assert _by_name(report)[M.EV_EBIT].current is None
    assert "current (FY ending 2025-06-30) EV/EBIT: total debt not reported" in report.gaps


def test_a_past_year_without_a_price_drops_out_of_the_median():
    report = _report(YEARS, year_closes={2024: 25, 2023: 30})
    pe = _by_name(report)[M.PE]

    assert pe.history[date(2022, 6, 30)] is None
    assert pe.median == pytest.approx((15.625 + 18.75) / 2)
    assert "FY ending 2022-06-30: no market cap (price missing)" in report.gaps


def test_one_usable_past_year_is_too_few_for_a_band():
    report = _report(YEARS[:2])

    assert all(m.band is None for m in report.multiples)
    assert report.band is None
    assert "P/E: 1 usable past year(s), need 2 for a band" in report.gaps


def test_a_negative_historical_fcf_median_gives_no_band():
    burning = [_year(2025), *(_year(fy, ocf=10, capex=50) for fy in (2024, 2023, 2022))]

    fcf = _by_name(_report(burning))[M.FCF_YIELD]

    assert fcf.median is not None
    assert fcf.median < 0 and fcf.band is None


def test_no_10k_at_all_is_reported_not_raised():
    report = _report([])

    assert report.multiples == [] and report.band is None
    assert report.gaps[0] == "no US-GAAP 10-K filed on or before as_of"


def test_missing_current_shares_leaves_every_current_multiple_empty():
    report = build_valuation_report(
        "TICK",
        AS_OF,
        YEARS,
        price=_price(AS_OF, 20),
        shares=None,
        year_prices={
            date(fy, 6, 30): _price(date(fy, 7, 30), c)
            for fy, c in {2024: 25, 2023: 30, 2022: 20}.items()
        },
    )

    assert all(m.current is None for m in report.multiples)
    assert "current (FY ending 2025-06-30): no market cap (share count missing)" in report.gaps


def test_past_years_are_priced_at_the_same_lag_after_filing_as_as_of():
    """as_of 2025-12-01 is 124 days after the latest 10-K (filed 2025-07-30)."""
    assert pricing_dates(YEARS, AS_OF) == {
        date(2024, 6, 30): date(2024, 12, 1),
        date(2023, 6, 30): date(2023, 12, 1),
        date(2022, 6, 30): date(2022, 12, 1),
    }


def test_on_the_latest_filing_day_past_years_are_priced_on_their_own_filing_days():
    assert pricing_dates(YEARS, date(2025, 7, 30))[date(2024, 6, 30)] == date(2024, 7, 30)


def test_no_pricing_date_is_after_as_of():
    late_filer = [YEARS[0], YEARS[1].model_copy(update={"filed": date(2025, 3, 1)})]

    assert all(d <= AS_OF for d in pricing_dates(late_filer, AS_OF).values())


def test_no_years_no_pricing_dates():
    assert pricing_dates([], AS_OF) == {}
