"""The insider report as text, with every trade traceable to its Form 4.

Each trade names its filed date and accession, so it can be found on SEC's
site; shares and prices are printed as filed. Buys and discretionary sales
carry their footnotes (decision D14); each filing's remarks appear once.
"""

from __future__ import annotations

from app.trading.domain.insider import InsiderReport, InsiderTrade, TradeKind, headline, money

ROW_FORMAT = "trade date | insider (role) | kind | shares @ price = value | share of holding | filed, accession"


def render_insider(report: InsiderReport) -> str:
    lines = [
        f"INSIDER TRADES: {report.ticker} as of {report.as_of}",
        "Form 4s filed in the 12 months up to as of; open-market buys and sales only.",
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
    t = trade.transaction
    price = "no price" if t.price is None else f"${_number(t.price)}"
    value = "value unknown" if trade.value is None else money(trade.value)
    return (
        f"  {t.trade_date} | {t.owner} ({t.role}) | {trade.kind} | "
        f"{_number(t.shares)} @ {price} = {value} | {_share(trade.share_of_holding)} | "
        f"filed {t.filed}, {t.accession}"
    )


def _share(share: float | None) -> str:
    if share is None:
        return "holding before unknown"
    return "<0.1% of holding" if share < 0.001 else f"{share:.1%} of holding"


def _notes(trade: InsiderTrade, remarked: set[str]) -> list[str]:
    """Footnotes for all but plan sales; the filing's remarks the first time
    one of its trades is shown."""
    t = trade.transaction
    notes = [] if trade.kind is TradeKind.PLAN_SELL else [f"    Footnote: {f}" for f in t.footnotes]
    if t.remarks and t.accession not in remarked:
        remarked.add(t.accession)
        notes.append(f"    Remarks: {t.remarks}")
    return notes


def _number(value: float) -> str:
    """As filed: thousands separated, up to four decimals, no trailing zeros."""
    return f"{value:,.4f}".rstrip("0").rstrip(".")
