"""SEC XBRL companyfacts: the reported figures a valuation report is computed from.

`fetch_companyfacts` is the only network call. Selection (`annual_facts`,
`latest_shares`) is pure, so it is tested on a fixture, and point-in-time:
nothing filed after `as_of` is ever returned.

companyfacts lists every fact a company has tagged, each with the filing
(`accn`, `form`, `filed`) that reported it. A 10-K also repeats prior years
as comparatives, and some filers tag Q4's three months in it too, so a
figure is matched on its filing, its period end AND its duration.
"""

from __future__ import annotations

from datetime import date
from typing import Callable

import httpx

from app.trading.domain.errors import VendorError
from app.trading.domain.financial_facts import AnnualFacts, Fact

TICKER_MAP_URL = "https://www.sec.gov/files/company_tickers.json"
COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

ANNUAL_FORM = "10-K"
ANNUAL_DAYS = range(350, 381)  # 52/53-week fiscal years run 364 or 371 days

# Tried in order; the first tag the filing reports for the period wins.
OPERATING_CASH_FLOW_TAGS = (
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
)
CAPITAL_EXPENDITURE_TAGS = (
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PaymentsToAcquireProductiveAssets",
)
OPERATING_INCOME_TAGS = ("OperatingIncomeLoss",)
# ProfitLoss includes minority interests; AVGO has tagged only it since 2019.
NET_INCOME_TAGS = ("NetIncomeLoss", "ProfitLoss")
CASH_TAGS = ("CashAndCashEquivalentsAtCarryingValue",)

# Total debt is one tag (MSFT: LongTermDebt includes the current portion) or,
# failing that, a non-current part plus a current part, each the first of its
# list the filing reports: AVGO, ACN and NFLX all report it in two parts.
TOTAL_DEBT_TAGS = ("LongTermDebt",)
NONCURRENT_DEBT_TAGS = ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations")
CURRENT_DEBT_TAGS = ("LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings")

# The cover-page count; failing that, the year's diluted weighted average from
# the income statement. ACN tags no cover count since 2010: it reports one per
# share class, and companyfacts leaves out figures split by class.
COVER_SHARES_TAGS = ("EntityCommonStockSharesOutstanding",)
AVERAGE_SHARES_TAGS = ("WeightedAverageNumberOfDilutedSharesOutstanding",)

Match = Callable[[dict], bool]


async def fetch_companyfacts(ticker: str, user_agent: str) -> dict:
    """The raw companyfacts JSON for `ticker`. SEC requires a contact
    User-Agent on every request."""
    async with httpx.AsyncClient(headers={"User-Agent": user_agent}, timeout=30.0) as client:
        tickers = await _get_json(client, TICKER_MAP_URL)
        cik = next(
            (e["cik_str"] for e in tickers.values() if e["ticker"].upper() == ticker.upper()),
            None,
        )
        if cik is None:
            raise VendorError(f"{ticker} is not in SEC's ticker map")
        return await _get_json(client, COMPANYFACTS_URL.format(cik=str(cik).zfill(10)))


async def _get_json(client: httpx.AsyncClient, url: str) -> dict:
    resp = await client.get(url)
    resp.raise_for_status()
    return resp.json()


def annual_facts(companyfacts: dict, as_of: date, years: int = 6) -> list[AnnualFacts]:
    """The latest `years` 10-Ks filed on or before `as_of`, newest first,
    each holding its own fiscal year as originally reported. Empty for a
    filer with no US-GAAP 10-K (e.g. a 20-F filer reporting under IFRS)."""
    filings = sorted(_annual_filings(companyfacts, as_of).items(), key=lambda kv: kv[1][0], reverse=True)
    return [_annual(companyfacts, accn, filed, end) for accn, (filed, end) in filings[:years]]


def latest_shares(companyfacts: dict, as_of: date, since: date) -> Fact | None:
    """The cover-page share count from the latest filing (10-K or 10-Q)
    filed between `since` and `as_of`. Pass the latest 10-K's filed date as
    `since`: an older count would not match that 10-K's figures. ACN's last
    cover count is from 2010, and was being paired with 2026 figures."""
    candidates = [
        (tag, f)
        for tag in COVER_SHARES_TAGS
        for f in _facts(companyfacts, "dei", tag, "shares")
        if since <= date.fromisoformat(f["filed"]) <= as_of
    ]
    if not candidates:
        return None
    tag, f = max(candidates, key=lambda c: (c[1]["filed"], c[1]["end"]))
    return _fact(tag, f)


def _annual_filings(companyfacts: dict, as_of: date) -> dict[str, tuple[date, date]]:
    """accession -> (filed, period end) for every 10-K filed on or before
    `as_of`. The period end is the latest annual period the 10-K reports,
    which is its own fiscal year rather than a comparative."""
    found: dict[str, tuple[date, date]] = {}
    for concept in companyfacts.get("facts", {}).get("us-gaap", {}).values():
        for facts in concept["units"].values():
            for f in facts:
                if f["form"] != ANNUAL_FORM or not _is_annual(f):
                    continue
                filed, end = date.fromisoformat(f["filed"]), date.fromisoformat(f["end"])
                if filed > as_of:
                    continue
                if f["accn"] not in found or end > found[f["accn"]][1]:
                    found[f["accn"]] = (filed, end)
    return found


def _annual(companyfacts: dict, accn: str, filed: date, end: date) -> AnnualFacts:
    def flow(f: dict) -> bool:
        return f["accn"] == accn and _is_annual(f) and f["end"] == end.isoformat()

    def instant(f: dict) -> bool:
        return f["accn"] == accn and "start" not in f and f["end"] == end.isoformat()

    def cover(f: dict) -> bool:
        return f["accn"] == accn

    def usd(tags: tuple[str, ...], match: Match) -> Fact | None:
        return _first(companyfacts, "us-gaap", "USD", tags, match)

    return AnnualFacts(
        accession=accn,
        filed=filed,
        period_end=end,
        operating_cash_flow=usd(OPERATING_CASH_FLOW_TAGS, flow),
        capital_expenditure=usd(CAPITAL_EXPENDITURE_TAGS, flow),
        operating_income=usd(OPERATING_INCOME_TAGS, flow),
        net_income=usd(NET_INCOME_TAGS, flow),
        total_debt=usd(TOTAL_DEBT_TAGS, instant) or _sum(usd(NONCURRENT_DEBT_TAGS, instant), usd(CURRENT_DEBT_TAGS, instant)),
        cash=usd(CASH_TAGS, instant),
        shares_outstanding=(
            _first(companyfacts, "dei", "shares", COVER_SHARES_TAGS, cover)
            or _first(companyfacts, "us-gaap", "shares", AVERAGE_SHARES_TAGS, flow)
        ),
    )


def _sum(noncurrent: Fact | None, current: Fact | None) -> Fact | None:
    """Non-current plus current debt as one fact; its tag names both parts.
    A filer with no current portion tags none, so it is not required."""
    if noncurrent is None:
        return None
    if current is None:
        return noncurrent
    return noncurrent.model_copy(update={"tag": f"{noncurrent.tag}+{current.tag}", "value": noncurrent.value + current.value})


def _first(companyfacts: dict, taxonomy: str, unit: str, tags: tuple[str, ...], match: Match) -> Fact | None:
    for tag in tags:
        for f in _facts(companyfacts, taxonomy, tag, unit):
            if match(f):
                return _fact(tag, f)
    return None


def _facts(companyfacts: dict, taxonomy: str, tag: str, unit: str) -> list[dict]:
    return companyfacts.get("facts", {}).get(taxonomy, {}).get(tag, {}).get("units", {}).get(unit, [])


def _is_annual(f: dict) -> bool:
    if "start" not in f:
        return False
    return (date.fromisoformat(f["end"]) - date.fromisoformat(f["start"])).days in ANNUAL_DAYS


def _fact(tag: str, f: dict) -> Fact:
    return Fact(tag=tag, value=f["val"], accession=f["accn"], filed=date.fromisoformat(f["filed"]))
