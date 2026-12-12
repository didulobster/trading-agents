"""The trader's transaction proposal and the manager's ruling on it.

Pure: every input is passed in, nothing is fetched. Terms are defined in
app/trading/CONTEXT.md (Transaction proposal, Manager's ruling); rules in
docs/plans/PLAN.md, Step 3 (D26-D38).

The trader model chooses only the side; every number here is computed from
the technical report (D28).
"""

from __future__ import annotations

from collections import Counter
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.trading.domain.technical_report import TechnicalReport

RISK_PER_TRADE = 0.01  # of the portfolio, lost if the stop is hit (D29)
STOP_ATRS = 2.0  # the stop sits this many ATR(14) below the entry
MAX_POSITION = 0.10  # of the portfolio
HORIZON_MONTHS = 3  # D31


class Side(StrEnum):
    """Long only (D27): buy opens or adds; sell closes any position held."""

    BUY = "buy"
    SELL = "sell"
    NO_TRADE = "no trade"


class Ruling(StrEnum):
    APPROVE = "approve"
    HALVE = "halve"
    REJECT = "reject"


class TraderPayload(BaseModel):
    """EXACTLY what the trader model returns: a side and its reasons, and no
    number (D28). Reasons come first, as in every payload here."""

    reasons: str = Field(
        description=(
            "Why this side, in two to four sentences of words only. Cite the "
            "debate as [C:claim_id]. No numbers."
        )
    )
    side: Side


class TransactionProposal(BaseModel):
    """What the trader proposes. `size` is a fraction of the portfolio (D30);
    `entry` is the as-of close, `stop` the price that ends the trade. A buy
    that cannot be sized becomes no trade, and `chosen` keeps what the trader
    chose (D36). A sell has no size, stop or horizon until step 5 (D37)."""

    model_config = ConfigDict(frozen=True)

    chosen: Side
    side: Side
    size: float | None = None
    entry: float | None = None
    stop: float | None = None
    horizon_months: int | None = None
    reasons: str = ""
    gaps: list[str] = []


def propose(
    chosen: Side, technical: TechnicalReport | None, reasons: str = ""
) -> TransactionProposal:
    """Size the trader's side from the technical report (D29-D31, D36, D37)."""
    if chosen is not Side.BUY:
        return TransactionProposal(chosen=chosen, side=chosen, reasons=reasons)
    if technical is None:
        return _unsized("no technical report", reasons)
    atr, entry = technical.indicators.atr_14, technical.indicators.last_close
    if atr is None:
        return _unsized("too little price history for an ATR(14)", reasons)
    stop = entry - STOP_ATRS * atr
    if stop <= 0:
        return _unsized(
            f"a stop {STOP_ATRS:g} x ATR(14) below the entry is at or below zero", reasons
        )
    size = min(RISK_PER_TRADE / ((entry - stop) / entry), MAX_POSITION)
    return TransactionProposal(
        chosen=chosen,
        side=Side.BUY,
        size=size,
        entry=entry,
        stop=stop,
        horizon_months=HORIZON_MONTHS,
        reasons=reasons,
    )


def apply_ruling(proposal: TransactionProposal, ruling: Ruling) -> TransactionProposal:
    """The proposal as the manager ruled (D32): approve keeps it, halve halves
    a buy's size, reject turns it into no trade. A sell has no size yet, so
    halving it leaves it a sell; step 5 decides what half a sale is."""
    if ruling is Ruling.REJECT:
        return proposal.model_copy(update={"side": Side.NO_TRADE, "size": None})
    if ruling is Ruling.HALVE and proposal.size is not None:
        return proposal.model_copy(update={"size": proposal.size / 2})
    return proposal


def combine_rulings(rulings: list[Ruling]) -> Ruling | None:
    """The ruling more than half the samples chose; None when none did (D33)."""
    if not rulings:
        return None
    ruling, count = Counter(rulings).most_common(1)[0]
    return ruling if count * 2 > len(rulings) else None


def _unsized(why: str, reasons: str) -> TransactionProposal:
    return TransactionProposal(
        chosen=Side.BUY,
        side=Side.NO_TRADE,
        reasons=reasons,
        gaps=[f"proposal: the buy cannot be sized: {why}"],
    )
