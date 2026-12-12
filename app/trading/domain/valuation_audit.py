"""The valuation report as text, with every input traceable to its source.

Each reported figure names its XBRL tag and the filing it came from; each
price names its trading day and vendor. Money is shown in USD millions, the
unit most 10-K tables use, so a figure can be found in the filing as printed.
"""

from __future__ import annotations

from app.trading.domain.financial_facts import AnnualFacts, Fact
from app.trading.domain.price_point import PricePoint
from app.trading.domain.valuation import MultipleName, ValuationReport

INPUTS = (
    ("Operating cash flow", "operating_cash_flow"),
    ("Capital expenditure", "capital_expenditure"),
    ("Operating income", "operating_income"),
    ("Net income", "net_income"),
    ("Total debt", "total_debt"),
    ("Cash", "cash"),
)


def render_valuation(report: ValuationReport) -> str:
    band = report.band or "none (insufficient data)"
    lines = [
        f"VALUATION: {report.ticker} as of {report.as_of}",
        f"Band against its own history: {band}",
        "",
        f"Price: {_price(report.price)}",
        f"Shares outstanding: {_shares(report.shares)}",
    ]
    if report.years:
        lines += ["", *_inputs(report.years[0])]
        lines += ["", "Multiples: current | median of past years | band", *_multiples(report)]
        lag = (report.as_of - report.years[0].filed).days
        lines += [
            "",
            f"Past years, each priced {lag} days after its 10-K was filed, as today is after the latest:",
            *_history(report),
        ]
    if report.gaps:
        lines += ["", "Gaps:", *(f"- {g}" for g in report.gaps)]
    return "\n".join(lines)


def format_multiple(name: MultipleName, value: float | None) -> str:
    if value is None:
        return "n/m"
    return f"{value:.2%}" if name == MultipleName.FCF_YIELD else f"{value:.1f}x"


def _inputs(year: AnnualFacts) -> list[str]:
    head = f"Latest 10-K: fiscal year ending {year.period_end}, accession {year.accession}, filed {year.filed}"
    return [head, *(f"  {label}: {_money(getattr(year, field))}" for label, field in INPUTS)]


def _multiples(report: ValuationReport) -> list[str]:
    return [
        f"  {m.name}: {format_multiple(m.name, m.current)} | {format_multiple(m.name, m.median)} | {m.band or 'no band'}"
        for m in report.multiples
    ]


def _history(report: ValuationReport) -> list[str]:
    by_name = {m.name: m for m in report.multiples}
    lines = []
    for year in report.years[1:]:
        values = ", ".join(
            f"{name} {format_multiple(name, by_name[name].history[year.period_end])}"
            for name in MultipleName
        )
        lines.append(
            f"  FY ending {year.period_end} (price {_price(report.year_prices.get(year.period_end))}): {values}"
        )
    return lines


def _money(fact: Fact | None) -> str:
    if fact is None:
        return "not reported"
    return f"${fact.value / 1e6:,.0f}M ({fact.tag}, {fact.accession}, filed {fact.filed})"


def _shares(fact: Fact | None) -> str:
    if fact is None:
        return "not reported"
    return f"{fact.value:,.0f} ({fact.tag}, {fact.accession}, filed {fact.filed})"


def _price(point: PricePoint | None) -> str:
    if point is None:
        return "none"
    return f"${point.close:,.2f} close on {point.traded} ({point.source})"
