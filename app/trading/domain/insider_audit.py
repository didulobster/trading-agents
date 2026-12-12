"""The insider report as text, with every trade traceable to its Form 4.

One line per trade, i.e. per filing and kind (decision D19); it names its filed
date and accession, so it can be found on SEC's site. A one-row trade prints
shares and price as filed; a trade of several rows prints total shares and the
average price. The price range is the trades' own, from the filer's "prices
ranging from" footnotes, else the range of the rows' prices, labelled as such
(D24). A trade to check by hand says why at the end of its line (D25). All
but plan sales carry their footnotes (D14), those differing only in their
figures shown once (D20); each filing's remarks appear once.
"""

from __future__ import annotations

import re

from app.trading.domain.insider import InsiderReport, InsiderTrade, TradeKind, headline, money

ROW_FORMAT = (
    "trade date(s) | insider (role) | kind | shares @ price = value | share of holdings | "
    "filed, accession [| check by hand: why]"
)
FIGURES = re.compile(r"\d[\d,.]*")
PRICE_RANGE = re.compile(r"ranging from \$([\d,]+(?:\.\d+)?) to \$([\d,]+(?:\.\d+)?)", re.I)


def render_insider(report: InsiderReport) -> str:
    lines = [
        f"INSIDER: {report.ticker} as of {report.as_of}",
        "Insider trades in the Form 4s filed in the 12 months up to as of; "
        "open-market buys and sales only.",
        headline(report),
    ]
    if report.trades:
        lines += ["", f"Trades, newest first: {ROW_FORMAT}"]
        remarked: set[str] = set()
        for trade in report.trades:
            lines += [_row(trade), *_notes(trade, remarked)]
    if report.gaps:
        lines += ["", "Gaps:", *(f"- {g}" for g in report.gaps)]
    return "\n".join(lines)


def _row(trade: InsiderTrade) -> str:
    first = trade.first
    dates = (
        str(trade.first_date)
        if trade.first_date == trade.last_date
        else f"{trade.first_date} to {trade.last_date}"
    )
    value = "value unknown" if trade.value is None else money(trade.value)
    line = (
        f"  {dates} | {first.owner} ({first.role}) | {trade.kind} | "
        f"{_number(trade.shares)} @ {_price(trade)} = {value} | {_share(trade)} | "
        f"filed {first.filed}, {first.accession}"
    )
    return line + _check(trade)


def _price(trade: InsiderTrade) -> str:
    """As filed for one row, else the average; then the price range."""
    if len(trade.rows) == 1:
        price = trade.first.price
        shown = "no price" if price is None else f"${_number(price)}"
    else:
        shown = "no price" if trade.average_price is None else f"avg ${trade.average_price:,.2f}"
    details = [d for d in (_range(trade), _count(trade)) if d]
    return f"{shown} ({', '.join(details)})" if details else shown


def _range(trade: InsiderTrade) -> str:
    """The trades' prices from the filer's range footnotes when every row has
    one; else the range of the rows' prices, when they differ."""
    spans = [_footnote_range(r.footnotes) for r in trade.rows]
    if all(spans):
        low = min(s[0] for s in spans if s)
        high = max(s[1] for s in spans if s)
        return f"trades ${_number(low)} to ${_number(high)}"
    prices = [r.price for r in trade.rows if r.price is not None]
    if not prices or min(prices) == max(prices):
        return ""
    return f"row prices ${_number(min(prices))} to ${_number(max(prices))}"


def _footnote_range(footnotes: tuple[str, ...]) -> tuple[float, float] | None:
    for note in footnotes:
        found = PRICE_RANGE.search(note)
        if found:
            low, high = (float(g.replace(",", "")) for g in found.groups())
            return low, high
    return None


def _count(trade: InsiderTrade) -> str:
    return f"{len(trade.rows)} rows" if len(trade.rows) > 1 else ""


def _share(trade: InsiderTrade) -> str:
    share = trade.share_of_holding
    if share is None:
        return "holdings before unknown"
    return "<0.1% of holdings" if share < 0.001 else f"{share:.1%} of holdings"


def _check(trade: InsiderTrade) -> str:
    """Why a reader should check the trade by hand, if they should (D25)."""
    reasons = []
    if trade.filed_late:
        reasons.append(
            f"filed {trade.days_to_file} days after the trade (deadline 2 business days)"
        )
    if trade.mentions_section_16b:
        reasons.append("mentions Section 16(b)")
    return f" | check by hand: {'; '.join(reasons)}" if reasons else ""


def _notes(trade: InsiderTrade, remarked: set[str]) -> list[str]:
    """Footnotes for all but plan sales; the filing's remarks the first time
    one of its trades is shown."""
    first = trade.first
    notes = [] if trade.kind is TradeKind.PLAN_SELL else _footnotes(trade)
    if first.remarks and first.accession not in remarked:
        remarked.add(first.accession)
        notes.append(f"    Remarks: {first.remarks}")
    return notes


def _footnotes(trade: InsiderTrade) -> list[str]:
    """Each wording once: footnotes that differ only in their figures (e.g. one
    price range per row) are shown by their first, with how many there were."""
    variants: dict[str, list[str]] = {}
    for note in dict.fromkeys(f for r in trade.rows for f in r.footnotes):
        variants.setdefault(FIGURES.sub("#", note), []).append(note)
    return [
        f"    Footnote: {notes[0]}"
        if len(notes) == 1
        else f"    Footnote (x{len(notes)}, figures differ): {notes[0]}"
        for notes in variants.values()
    ]


def _number(value: float) -> str:
    """As filed: thousands separated, up to four decimals, no trailing zeros."""
    return f"{value:,.4f}".rstrip("0").rstrip(".")
