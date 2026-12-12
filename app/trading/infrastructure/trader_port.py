"""The trader: one model call chooses buy, sell or no trade; Python sizes it.

Reads the Research Manager's synthesis and the debate's claims, never the
evidence pack (D34). The model returns a side and its reasons only; every
number in the proposal comes from `domain.proposal.propose` (D28).
"""

from __future__ import annotations

from app.shared.cost import UsageSummary, log_cost
from app.shared.llm import LLMClient, get_client
from app.shared.llm.models import model_for, warn_if_unpriced
from app.trading.domain.budget import CostEvent
from app.trading.domain.debate import DebateTurn, canonical_claims
from app.trading.domain.decision_memo import ResearchManagerPayload
from app.trading.domain.proposal import TraderPayload, TransactionProposal, propose
from app.trading.domain.sanitize import EXTERNAL_TEXT_FRAMING
from app.trading.infrastructure.cost_log import new_event_id, record_cost_event
from app.trading.infrastructure.structured_call import assert_within_budget
from app.trading.infrastructure.synthesis_port import (
    _numeric_corpus,
    _numeric_guard,
    _resolve_with_retry,
    _submit_tool,
)

TRADER_MODEL = model_for("trader")
TRADER_BUDGET_USD = 0.10
warn_if_unpriced(TRADER_MODEL, "trader", TRADER_BUDGET_USD)

TRADER_SYSTEM = f"""\
You are the trader for an equity research pipeline. You are given the
Research Manager's synthesis of a bull/bear debate on one ticker, and the
claims that debate made. Choose what to do with the stock:

- buy: open a long position, or add to one.
- sell: close any position held.
- no trade: do nothing.

Long only: there is no short sale. You choose the side only. The size, entry,
stop-loss and horizon are computed in code from the price data, and a risk
panel then reviews the proposal before a manager rules on it.

HARD RULES, checked in code after you answer:

1. `reasons` is words only: never write a number, a dollar figure or a
   percentage. Cite the debate's claims as [C:claim_id], exactly as listed.
2. Every load-bearing sentence in `reasons` carries at least one citation.
3. Choose from what the synthesis and the claims support. A balanced or
   unclear case is a reason for no trade, not for a guess.

{EXTERNAL_TEXT_FRAMING}

Call `submit_trade_side` exactly once. Say nothing else."""


def _render_claims(turns: list[DebateTurn]) -> str:
    """Each claim once, at its first occurrence, with the side that made it."""
    seen: set[str] = set()
    lines = ["DEBATE CLAIMS (cite exactly as shown, e.g. [C:claim-id]):"]
    for turn in turns:
        for claim in turn.payload.claims:
            if claim.claim_id in seen:
                continue
            seen.add(claim.claim_id)
            quote = f' "{claim.evidence_quote}"' if claim.evidence_quote else ""
            lines.append(
                f"[C:{claim.claim_id}] ({turn.side}, {claim.evidence_ref}) {claim.text}{quote}"
            )
    return "\n".join(lines) if seen else "DEBATE CLAIMS: none — the debate made no claims."


def build_trader_pack(state) -> str:
    research: ResearchManagerPayload = state["research"]
    return (
        f"TICKER: {state['ticker']} (as of {state['as_of_date']})\n\n"
        "RESEARCH MANAGER'S SYNTHESIS OF THE DEBATE:\n"
        f"Bull case: {research.bull_case}\n"
        f"Bear case: {research.bear_case}\n"
        f"Thesis: {research.thesis}\n\n" + _render_claims(state.get("debate_turns") or [])
    )


def _trader_tool() -> dict:
    return _submit_tool(
        "submit_trade_side", "Submit the side and its reasons. Call exactly once.", TraderPayload
    )


async def run_trader(
    state, *, client: LLMClient | None = None
) -> tuple[TransactionProposal, list[str], CostEvent]:
    """Returns (proposal, gaps, cost_event). `gaps` names unbacked numbers in
    the reasons, as the Research Manager's bull and bear cases do."""
    ticker = state["ticker"]
    turns: list[DebateTurn] = state.get("debate_turns") or []
    claims = canonical_claims(turns)
    system_blocks = [
        {"type": "text", "text": TRADER_SYSTEM},
        {"type": "text", "text": build_trader_pack(state), "cache_control": {"type": "ephemeral"}},
    ]
    messages: list[dict] = [{"role": "user", "content": "Choose the side now."}]
    usage = UsageSummary()

    payload = await _resolve_with_retry(
        client or get_client(TRADER_MODEL),
        TRADER_MODEL,
        _trader_tool(),
        TraderPayload,
        system_blocks,
        messages,
        usage,
        None,
        texts_fn=lambda p: [p.reasons],
        claims=claims,
        ledger_by_id={},
        label="trader",
    )

    event_id = new_event_id("trader")
    cost = log_cost(
        ticker,
        "trading-trader",
        usage,
        model=TRADER_MODEL,
        run_id=state.get("run_id"),
        event_id=event_id,
    )
    cost_event = record_cost_event(event_id, "trader", usage, TRADER_MODEL, cost)
    assert_within_budget(
        cost or 0.0,
        TRADER_BUDGET_USD,
        what="trader",
        context=f" for {ticker}",
        budget="trader budget",
        check="the model routing",
    )

    _, unbacked = _numeric_guard("", payload.reasons, _numeric_corpus(state, [], turns))
    gaps = (
        [f"{len(unbacked)} number(s) in the trader's reasons appear in no source: {unbacked[:5]}"]
        if unbacked
        else []
    )
    return propose(payload.side, state.get("technical_report"), payload.reasons), gaps, cost_event
