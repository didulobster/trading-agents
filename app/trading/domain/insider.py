"""Insider trades, from the Form 4s an issuer's insiders file with the SEC.

Pure: every input is passed in, nothing is fetched. Terms are defined in
app/trading/CONTEXT.md (Insider report, Insider trade, Discretionary trade,
Plan trade); rules in docs/plan-valuation-to-paper-trading.md, Step 2.

Only open-market purchases (P) and sales (S) of non-derivative securities are
insider trades (decision D13); every other row is counted, never classified.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

TRADE_CODES = {"P": "buy", "S": "sell"}


@dataclass(frozen=True)
class Form4Filing:
    """One entry of the issuer's SEC filing list. `document` is the filing's
    primary document as listed, e.g. "xslF345X06/form4.xml"."""

    accession: str
    filed: date
    document: str


class InsiderTransaction(BaseModel):
    """One transaction row of a Form 4, as reported.

    `plan` is the filing's 10b5-1 checkbox: None when the filing predates it.
    `price` is None when the row gives none; `shares_after` is what the owner
    holds afterwards in the same form of ownership. `footnotes` are the row's
    own; `remarks` are the filing's, e.g. why it was filed late."""

    model_config = ConfigDict(frozen=True)

    accession: str
    filed: date
    owner: str
    role: str
    trade_date: date
    code: str
    derivative: bool
    shares: float
    price: float | None
    shares_after: float | None
    plan: bool | None
    footnotes: tuple[str, ...]
    remarks: str | None


class TradeKind(StrEnum):
    DISCRETIONARY_BUY = "discretionary buy"
    DISCRETIONARY_SELL = "discretionary sell"
    PLAN_BUY = "plan buy"
    PLAN_SELL = "plan sell"


class InsiderTrade(BaseModel):
    """An insider trade with its derived figures. `value` is None when the row
    has no price; `share_of_holding` is None when the holding before the trade
    is unknown or zero."""

    model_config = ConfigDict(frozen=True)

    transaction: InsiderTransaction
    kind: TradeKind
    value: float | None
    share_of_holding: float | None


class InsiderReport(BaseModel):
    """Insider trades in the Form 4s filed in the year up to `as_of`, newest
    trade first, plus a count of every other transaction row."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    as_of: date
    trades: list[InsiderTrade]
    other_transactions: int
    gaps: list[str]


def build_insider_report(
    ticker: str, as_of: date, transactions: list[InsiderTransaction], amendments_skipped: int
) -> InsiderReport:
    """Classify each row and collect the gaps a reader should know about."""
    trades = [_trade(t) for t in transactions if is_insider_trade(t)]
    trades.sort(key=lambda t: t.transaction.trade_date, reverse=True)
    return InsiderReport(
        ticker=ticker,
        as_of=as_of,
        trades=trades,
        other_transactions=len(transactions) - len(trades),
        gaps=_gaps(trades, amendments_skipped),
    )


def is_insider_trade(t: InsiderTransaction) -> bool:
    return not t.derivative and t.code in TRADE_CODES


def classify(t: InsiderTransaction) -> TradeKind:
    """Plan when the 10b5-1 box is ticked; discretionary otherwise, including
    filings from before the box existed (the report's gaps count those)."""
    side = TRADE_CODES[t.code]
    return TradeKind(f"{'plan' if t.plan else 'discretionary'} {side}")


def share_of_holding(t: InsiderTransaction) -> float | None:
    """Shares traded ÷ shares held before the trade, in the row's own form of
    ownership (direct, or e.g. a trust)."""
    if t.shares_after is None:
        return None
    before = t.shares_after + t.shares if t.code == "S" else t.shares_after - t.shares
    return t.shares / before if before > 0 else None


def headline(report: InsiderReport) -> str:
    """Counts and dollar totals per kind of trade, e.g. "2 discretionary buys
    ($3.4M) by 2 insiders; ...". Plan buys appear only when there are some."""
    kinds = [TradeKind.DISCRETIONARY_BUY, TradeKind.DISCRETIONARY_SELL, TradeKind.PLAN_SELL]
    if any(t.kind is TradeKind.PLAN_BUY for t in report.trades):
        kinds.insert(2, TradeKind.PLAN_BUY)
    parts = [_summary(kind, [t for t in report.trades if t.kind is kind]) for kind in kinds]
    parts.append(
        f"{report.other_transactions} other transactions (grants, tax withholding, gifts, exercises)"
    )
    return "; ".join(parts) + "."


def money(amount: float) -> str:
    for size, suffix in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if amount >= size:
            return f"${amount / size:.1f}{suffix}"
    return f"${amount:.0f}"


def _trade(t: InsiderTransaction) -> InsiderTrade:
    value = None if t.price is None else t.shares * t.price
    return InsiderTrade(
        transaction=t, kind=classify(t), value=value, share_of_holding=share_of_holding(t)
    )


def _summary(kind: TradeKind, trades: list[InsiderTrade]) -> str:
    noun = f"{kind}s" if len(trades) != 1 else str(kind)
    if not trades:
        return f"0 {noun}"
    total = money(sum(t.value for t in trades if t.value is not None))
    insiders = len({t.transaction.owner for t in trades})
    return f"{len(trades)} {noun} ({total}) by {insiders} insider{'s' if insiders != 1 else ''}"


def _gaps(trades: list[InsiderTrade], amendments_skipped: int) -> list[str]:
    gaps = [
        f"{t.transaction.owner} {t.kind} of {t.transaction.trade_date} "
        f"({t.transaction.accession}): no price, value unknown"
        for t in trades
        if t.value is None
    ]
    unboxed = sum(1 for t in trades if t.transaction.plan is None)
    if unboxed:
        gaps.append(
            f"{unboxed} trade(s) filed before the 10b5-1 checkbox existed: counted as "
            "discretionary; their footnotes may say they were under a plan"
        )
    if amendments_skipped:
        gaps.append(f"{amendments_skipped} amended Form 4 filing(s) (4/A) not read")
    return gaps
