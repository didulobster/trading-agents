"""Insider trades, from the Form 4s an issuer's insiders file with the SEC.

Pure: every input is passed in, nothing is fetched. Terms are defined in
app/trading/CONTEXT.md (Insider report, Insider trade, Discretionary trade,
Plan trade); rules in docs/plans/PLAN.md, Step 2.

Only open-market purchases (P) and sales (S) of non-derivative securities are
insider trades (decision D13); every other row is counted, never classified.
A trade whose footnote says the insider did not direct it is undirected (D22).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

TRADE_CODES = {"P": "buy", "S": "sell"}
FILING_DEADLINE_BUSINESS_DAYS = 2
# D22: footnote phrases that say the insider did not decide the trade.
UNDIRECTED = re.compile(
    r"broker[- ]initiated|without the reporting person'?s (direction|knowledge)"
    r"|to cover (the )?(withholding )?tax",
    re.IGNORECASE,
)
SECTION_16B = re.compile(r"16\(b\)|short[- ]swing", re.IGNORECASE)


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
    holds afterwards in the row's `ownership`: "direct", or the indirect
    holding's name as filed, e.g. "By Family Trust". `unchanged_holdings` are
    the filing's holdings with no transaction, as (security, ownership, shares).
    `footnotes` are the row's own; `remarks` are the filing's, e.g. why it was
    filed late."""

    model_config = ConfigDict(frozen=True)

    accession: str
    filed: date
    owner: str
    role: str
    trade_date: date
    code: str
    derivative: bool
    acquired: bool
    security: str
    ownership: str
    shares: float
    price: float | None
    shares_after: float | None
    unchanged_holdings: tuple[tuple[str, str, float | None], ...]
    plan: bool | None
    footnotes: tuple[str, ...]
    remarks: str | None


class TradeKind(StrEnum):
    DISCRETIONARY_BUY = "discretionary buy"
    DISCRETIONARY_SELL = "discretionary sell"
    PLAN_BUY = "plan buy"
    PLAN_SELL = "plan sell"
    UNDIRECTED_BUY = "undirected buy"
    UNDIRECTED_SELL = "undirected sell"


class InsiderTrade(BaseModel):
    """One insider's buys or sales of one kind in one Form 4 (decision D19).
    Filers often list a single trade as several rows, one per price bracket.

    `value` is None when a row has no price. `share_of_holding` is shares
    traded ÷ every holding of the security the filing lists, direct and
    indirect, just before the trade (D23); None when one is unknown or the
    total is zero."""

    model_config = ConfigDict(frozen=True)

    rows: tuple[InsiderTransaction, ...]
    kind: TradeKind
    value: float | None
    share_of_holding: float | None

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

    @property
    def days_to_file(self) -> int:
        """Calendar days from the first trade date to the filing."""
        return (self.first.filed - self.first_date).days

    @property
    def filed_late(self) -> bool:
        """Filed more than two business days after the trade, the Form 4
        deadline (D25). Holidays count as business days, so a filing over one
        can be flagged when it was on time: the flag asks for a check, and the
        text states the days, never "late"."""
        weekdays = sum(
            1
            for d in range(1, self.days_to_file + 1)
            if (self.first_date + timedelta(d)).weekday() < 5
        )
        return weekdays > FILING_DEADLINE_BUSINESS_DAYS

    @property
    def mentions_section_16b(self) -> bool:
        """A footnote or the filing's remarks mention Section 16(b) or
        short-swing profit, as a broker error's filing typically does."""
        texts = [f for r in self.rows for f in r.footnotes] + [self.first.remarks or ""]
        return any(SECTION_16B.search(text) for text in texts)

    @property
    def to_check(self) -> bool:
        """For a reader to check by hand: the phrase list of D22 cannot catch
        every wording, and these are where an exception usually shows (D24)."""
        return self.filed_late or self.mentions_section_16b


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
    filings: dict[str, list[InsiderTransaction]] = {}
    groups: dict[tuple[str, TradeKind], list[InsiderTransaction]] = {}
    for t in transactions:
        filings.setdefault(t.accession, []).append(t)
        if is_insider_trade(t):
            groups.setdefault((t.accession, classify(t)), []).append(t)
    trades = [_trade(kind, rows, filings[acc]) for (acc, kind), rows in groups.items()]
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
    """Undirected when a footnote says the insider did not decide it (D22);
    else plan when the 10b5-1 box is ticked; else discretionary, including
    filings from before the box existed (the report's gaps count those)."""
    side = TRADE_CODES[t.code]
    if any(UNDIRECTED.search(f) for f in t.footnotes):
        return TradeKind(f"undirected {side}")
    return TradeKind(f"{'plan' if t.plan else 'discretionary'} {side}")


def holding_before(row: InsiderTransaction) -> float | None:
    """Shares held before the row's transaction, in the row's own holding."""
    if row.shares_after is None:
        return None
    return row.shares_after - row.shares if row.acquired else row.shares_after + row.shares


def holdings_before(
    trade: list[InsiderTransaction], filing: list[InsiderTransaction]
) -> float | None:
    """Shares of the trade's security in every holding the filing lists, just
    before the trade's first row (D23). A holding with a row at or after it
    counts its first such row's holding before; one with rows only earlier,
    its last row's holding after; one with no row, as listed unchanged."""
    first = trade[0]
    rows = [r for r in filing if not r.derivative and r.security == first.security]
    start = next(i for i, r in enumerate(rows) if r is first)
    before: dict[str, float | None] = {}
    settled: set[str] = set()
    for i, r in enumerate(rows):
        if i < start:
            before[r.ownership] = r.shares_after
        elif r.ownership not in settled:
            before[r.ownership] = holding_before(r)
            settled.add(r.ownership)
    amounts = list(before.values()) + [
        shares for security, _, shares in first.unchanged_holdings if security == first.security
    ]
    if any(v is None for v in amounts):
        return None
    return sum(v for v in amounts if v is not None)


def share_of_holding(
    trade: list[InsiderTransaction], filing: list[InsiderTransaction]
) -> float | None:
    """Shares traded ÷ every holding the filing lists just before the trade."""
    before = holdings_before(trade, filing)
    if before is None or before <= 0:
        return None
    return sum(r.shares for r in trade) / before


def headline(report: InsiderReport) -> str:
    """Counts and dollar totals per kind of trade, e.g. "2 discretionary buys
    ($3.4M) by 2 insiders; ...". Plan buys and undirected trades appear only
    when there are some."""
    kinds = [TradeKind.DISCRETIONARY_BUY, TradeKind.DISCRETIONARY_SELL, TradeKind.PLAN_SELL]
    present = {t.kind for t in report.trades}
    if TradeKind.PLAN_BUY in present:
        kinds.insert(2, TradeKind.PLAN_BUY)
    kinds += [k for k in (TradeKind.UNDIRECTED_BUY, TradeKind.UNDIRECTED_SELL) if k in present]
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


def _trade(
    kind: TradeKind, rows: list[InsiderTransaction], filing: list[InsiderTransaction]
) -> InsiderTrade:
    values = [r.shares * r.price for r in rows if r.price is not None]
    return InsiderTrade(
        rows=tuple(rows),
        kind=kind,
        value=sum(values) if len(values) == len(rows) else None,
        share_of_holding=share_of_holding(rows, filing),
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
    to_check = sum(1 for t in trades if t.to_check)
    if to_check:
        gaps.append(
            f"{to_check} trade(s) to check by hand: filed over 2 business days after the trade or mention Section 16(b); "
            "marked on their lines"
        )
    if amendments_skipped:
        gaps.append(f"{amendments_skipped} amended Form 4 filing(s) (4/A) not read")
    return gaps
