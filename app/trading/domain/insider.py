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
HOLDING_TOLERANCE = 1.0  # shares: filers round fractional holdings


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
    """One insider's buys or sales of one kind in one Form 4 (decision D19).
    Filers often list a single trade as several rows, one per price bracket.

    `value` is None when a row has no price. `share_of_holding` is None when the
    holding before is unknown or zero, and when `mixed_holdings`: the rows draw
    on more than one holding, e.g. several trusts (D21)."""

    model_config = ConfigDict(frozen=True)

    rows: tuple[InsiderTransaction, ...]
    kind: TradeKind
    value: float | None
    share_of_holding: float | None
    mixed_holdings: bool

    @property
    def first(self) -> InsiderTransaction:
        """The first row; every row has its accession, filed date, owner and role."""
        return self.rows[0]

    @property
    def shares(self) -> float:
        return sum(r.shares for r in self.rows)

    @property
    def first_date(self) -> date:
        return min(r.trade_date for r in self.rows)

    @property
    def last_date(self) -> date:
        return max(r.trade_date for r in self.rows)

    @property
    def average_price(self) -> float | None:
        return None if self.value is None else self.value / self.shares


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
    """Group each filing's insider-trade rows by kind, and collect the gaps a
    reader should know about."""
    groups: dict[tuple[str, TradeKind], list[InsiderTransaction]] = {}
    for t in transactions:
        if is_insider_trade(t):
            groups.setdefault((t.accession, classify(t)), []).append(t)
    trades = [_trade(kind, rows) for (_, kind), rows in groups.items()]
    trades.sort(key=lambda t: t.last_date, reverse=True)
    return InsiderReport(
        ticker=ticker,
        as_of=as_of,
        trades=trades,
        other_transactions=len(transactions) - sum(len(t.rows) for t in trades),
        gaps=_gaps(trades, amendments_skipped),
    )


def is_insider_trade(t: InsiderTransaction) -> bool:
    return not t.derivative and t.code in TRADE_CODES


def classify(t: InsiderTransaction) -> TradeKind:
    """Plan when the 10b5-1 box is ticked; discretionary otherwise, including
    filings from before the box existed (the report's gaps count those)."""
    side = TRADE_CODES[t.code]
    return TradeKind(f"{'plan' if t.plan else 'discretionary'} {side}")


def holding_before(row: InsiderTransaction) -> float | None:
    """Shares held before the row's trade, in the row's own holding (direct,
    or e.g. a trust)."""
    if row.shares_after is None:
        return None
    return row.shares_after + row.shares if row.code == "S" else row.shares_after - row.shares


def one_holding(rows: list[InsiderTransaction]) -> bool:
    """Whether the rows run through one holding: the first row's holding
    before, less every row's shares sold (or plus every row's shares bought),
    is the last row's holding after. True when a holding is not reported."""
    before, after = holding_before(rows[0]), rows[-1].shares_after
    if before is None or after is None:
        return True
    moved = sum(r.shares for r in rows) * (-1 if rows[0].code == "S" else 1)
    return abs(before + moved - after) <= HOLDING_TOLERANCE


def share_of_holding(rows: list[InsiderTransaction]) -> float | None:
    """Shares traded ÷ shares held before the first row, for rows of one holding."""
    before = holding_before(rows[0])
    if before is None or before <= 0 or not one_holding(rows):
        return None
    return sum(r.shares for r in rows) / before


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


def _trade(kind: TradeKind, rows: list[InsiderTransaction]) -> InsiderTrade:
    values = [r.shares * r.price for r in rows if r.price is not None]
    return InsiderTrade(
        rows=tuple(rows),
        kind=kind,
        value=sum(values) if len(values) == len(rows) else None,
        share_of_holding=share_of_holding(rows),
        mixed_holdings=not one_holding(rows),
    )


def _summary(kind: TradeKind, trades: list[InsiderTrade]) -> str:
    noun = f"{kind}s" if len(trades) != 1 else str(kind)
    if not trades:
        return f"0 {noun}"
    total = money(sum(t.value for t in trades if t.value is not None))
    insiders = len({t.first.owner for t in trades})
    return f"{len(trades)} {noun} ({total}) by {insiders} insider{'s' if insiders != 1 else ''}"


def _gaps(trades: list[InsiderTrade], amendments_skipped: int) -> list[str]:
    gaps = [
        f"{t.first.owner} {t.kind} of {t.last_date} ({t.first.accession}): "
        "a row has no price, value unknown"
        for t in trades
        if t.value is None
    ]
    unboxed = sum(1 for t in trades if t.first.plan is None)
    if unboxed:
        gaps.append(
            f"{unboxed} trade(s) filed before the 10b5-1 checkbox existed: counted as "
            "discretionary; their footnotes may say they were under a plan"
        )
    if amendments_skipped:
        gaps.append(f"{amendments_skipped} amended Form 4 filing(s) (4/A) not read")
    return gaps
