"""Builds a valuation report from SEC companyfacts and Yahoo closes.

Two network calls: companyfacts once, then one price history covering every
date the report prices (`as_of` and each past year's `pricing_dates` date).
"""

from __future__ import annotations

from datetime import date

from app.trading.domain.financial_facts import AnnualFacts, Fact
from app.trading.domain.valuation import (
    ValuationReport,
    build_valuation_report,
    pricing_dates,
)
from app.trading.infrastructure.financial_facts_port import (
    annual_facts,
    fetch_companyfacts,
    latest_shares,
)
from app.trading.infrastructure.price_data_port import get_closes_on


async def get_valuation_report(ticker: str, as_of: date, user_agent: str) -> ValuationReport:
    facts = await fetch_companyfacts(ticker, user_agent)
    years = annual_facts(facts, as_of)
    dates = pricing_dates(years, as_of)
    closes = await get_closes_on(ticker, [as_of, *dates.values()], as_of)
    return build_valuation_report(
        ticker,
        as_of,
        years,
        price=closes[as_of],
        shares=_current_shares(facts, years, as_of),
        year_prices={end: closes[d] for end, d in dates.items()},
    )


def _current_shares(facts: dict, years: list[AnnualFacts], as_of: date) -> Fact | None:
    """The newest cover count since the latest 10-K, else that 10-K's own."""
    if not years:
        return None
    return latest_shares(facts, as_of, since=years[0].filed) or years[0].shares_outstanding
