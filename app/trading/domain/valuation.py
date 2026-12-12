"""The valuation report: a ticker's current multiples against its own past.

Pure: every input is passed in, nothing is fetched. Terms are defined in
app/trading/CONTEXT.md (Valuation report, Valuation band); formulas and band
rules in docs/plan-valuation-to-paper-trading.md, Step 1.

"Current" multiples take the latest 10-K's figures at the `as_of` close.
"History" takes each earlier 10-K's figures at the close the same number of
days after that 10-K was filed (decision D12 in the plan), so current and past
figures are equally stale against their prices. A multiple gets a band only with
at least MIN_HISTORY usable past years, i.e. three fiscal years in all, and a
positive median (decision D10 in the plan).
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from app.trading.domain.financial_facts import AnnualFacts, Fact
from app.trading.domain.price_point import PricePoint

MIN_HISTORY = 2
LOW_RATIO = 0.8  # current / median at or below this: CHEAP (EXPENSIVE for FCF yield)
HIGH_RATIO = 1.2  # at or above this: EXPENSIVE (CHEAP for FCF yield)
MIN_BANDS_FOR_OVERALL = 2


class ValuationBand(StrEnum):
    CHEAP = "CHEAP"
    FAIR = "FAIR"
    EXPENSIVE = "EXPENSIVE"


class MultipleName(StrEnum):
    FCF_YIELD = "FCF yield"
    EV_EBIT = "EV/EBIT"
    PE = "P/E"


HIGHER_IS_CHEAPER = {MultipleName.FCF_YIELD}


class Multiple(BaseModel):
    """One multiple now and in each past fiscal year (keyed by period end).
    None wherever it is not meaningful; the report's `gaps` say why."""

    model_config = ConfigDict(frozen=True)

    name: MultipleName
    current: float | None
    history: dict[date, float | None]
    median: float | None
    band: ValuationBand | None


class ValuationReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    ticker: str
    as_of: date
    price: PricePoint | None
    shares: Fact | None
    years: list[AnnualFacts]
    year_prices: dict[date, PricePoint | None]  # keyed by fiscal year end
    multiples: list[Multiple]
    band: ValuationBand | None
    gaps: list[str]


def build_valuation_report(
    ticker: str,
    as_of: date,
    years: list[AnnualFacts],
    price: PricePoint | None,
    shares: Fact | None,
    year_prices: dict[date, PricePoint | None],
) -> ValuationReport:
    """`years` newest first, as `annual_facts` returns them; `price` is the
    `as_of` close; `shares` the latest cover-page count on or before it;
    `year_prices` the close on each past year's `pricing_dates` date."""
    gaps: list[str] = []
    multiples: list[Multiple] = []
    if not years:
        gaps.append("no US-GAAP 10-K filed on or before as_of")
    else:
        latest, past = years[0], years[1:]
        current = _multiples_at(
            latest, shares, price, f"current (FY ending {latest.period_end})", gaps
        )
        history = {
            y.period_end: _multiples_at(
                y,
                y.shares_outstanding,
                year_prices.get(y.period_end),
                f"FY ending {y.period_end}",
                gaps,
            )
            for y in past
        }
        multiples = [
            _multiple(name, current[name], {d: m[name] for d, m in history.items()}, gaps)
            for name in MultipleName
        ]
    band = overall_band([m.band for m in multiples])
    if band is None:
        gaps.append(
            f"no overall valuation band: fewer than {MIN_BANDS_FOR_OVERALL} multiples have a band"
        )
    return ValuationReport(
        ticker=ticker,
        as_of=as_of,
        price=price,
        shares=shares,
        years=years,
        year_prices=year_prices,
        multiples=multiples,
        band=band,
        gaps=gaps,
    )


def pricing_dates(years: list[AnnualFacts], as_of: date) -> dict[date, date]:
    """The date to price each past year at, keyed by fiscal year end: as many
    days after its 10-K was filed as `as_of` is after the latest 10-K. Never
    after `as_of`, since every past 10-K was filed before the latest."""
    if not years:
        return {}
    lag = as_of - years[0].filed
    return {y.period_end: y.filed + lag for y in years[1:]}


def overall_band(bands: list[ValuationBand | None]) -> ValuationBand | None:
    """The band most multiples agree on; FAIR when no band has a majority,
    since disagreeing multiples single out neither side (decision D9 in the
    plan). None with fewer than MIN_BANDS_FOR_OVERALL usable bands."""
    usable = [b for b in bands if b is not None]
    if len(usable) < MIN_BANDS_FOR_OVERALL:
        return None
    top, count = Counter(usable).most_common(1)[0]
    return top if count > len(usable) / 2 else ValuationBand.FAIR


def band_for(name: MultipleName, current: float, median: float) -> ValuationBand:
    """Where `current` sits against the historical `median` (which must be
    positive), ±20%. FCF yield runs the other way: higher is cheaper."""
    ratio = current / median
    low, high = (
        (ValuationBand.EXPENSIVE, ValuationBand.CHEAP)
        if name in HIGHER_IS_CHEAPER
        else (ValuationBand.CHEAP, ValuationBand.EXPENSIVE)
    )
    if ratio <= LOW_RATIO:
        return low
    if ratio >= HIGH_RATIO:
        return high
    return ValuationBand.FAIR


def _multiple(
    name: MultipleName, current: float | None, history: dict[date, float | None], gaps: list[str]
) -> Multiple:
    usable = [v for v in history.values() if v is not None]
    median = statistics.median(usable) if len(usable) >= MIN_HISTORY else None
    band = None
    if median is None:
        gaps.append(f"{name}: {len(usable)} usable past year(s), need {MIN_HISTORY} for a band")
    elif median <= 0:
        gaps.append(f"{name}: historical median is zero or negative, no band")
    elif current is not None:
        band = band_for(name, current, median)
    return Multiple(name=name, current=current, history=history, median=median, band=band)


def _multiples_at(
    year: AnnualFacts, shares: Fact | None, price: PricePoint | None, label: str, gaps: list[str]
) -> dict[MultipleName, float | None]:
    if shares is None or price is None:
        gaps.append(
            f"{label}: no market cap ({'share count' if shares is None else 'price'} missing)"
        )
        return dict.fromkeys(MultipleName)
    market_cap = shares.value * price.close
    values = {
        MultipleName.FCF_YIELD: _fcf_yield(year, market_cap),
        MultipleName.EV_EBIT: _ev_ebit(year, market_cap),
        MultipleName.PE: _pe(year, market_cap),
    }
    for name, (_, reason) in values.items():
        if reason:
            gaps.append(f"{label} {name}: {reason}")
    return {name: value for name, (value, _) in values.items()}


def _fcf_yield(y: AnnualFacts, market_cap: float) -> tuple[float | None, str | None]:
    missing = _missing(
        ("operating cash flow", y.operating_cash_flow),
        ("capital expenditure", y.capital_expenditure),
    )
    if missing:
        return None, missing
    return (y.operating_cash_flow.value - y.capital_expenditure.value) / market_cap, None


def _ev_ebit(y: AnnualFacts, market_cap: float) -> tuple[float | None, str | None]:
    missing = _missing(
        ("total debt", y.total_debt), ("cash", y.cash), ("operating income", y.operating_income)
    )
    if missing:
        return None, missing
    if y.operating_income.value <= 0:
        return None, "operating income is zero or negative"
    return (market_cap + y.total_debt.value - y.cash.value) / y.operating_income.value, None


def _pe(y: AnnualFacts, market_cap: float) -> tuple[float | None, str | None]:
    missing = _missing(("net income", y.net_income))
    if missing:
        return None, missing
    if y.net_income.value <= 0:
        return None, "net income is zero or negative"
    return market_cap / y.net_income.value, None


def _missing(*figures: tuple[str, Fact | None]) -> str | None:
    names = [name for name, fact in figures if fact is None]
    return f"{', '.join(names)} not reported" if names else None
