"""Step 3.6's replay: the risk panel and the manager, live, on a buy.

Copies a finished run's state as it stood right after the trader into a new
thread, puts Python's buy proposal in place of the trader's choice, and runs
the graph on: risk panel, risk_close, synthesizer. Costs the risk panel and
the Risk Judge only (about $0.035). Nothing is written to the vault.

    uv run python -m scripts.replay_risk_on_buy SOURCE_THREAD NEW_THREAD [--dry]
"""

import asyncio
import sys
from datetime import UTC, datetime, timedelta

from app.shared.config import load_env

load_env()
from langchain_core.runnables import RunnableConfig  # noqa: E402

from app.trading.domain.budget import RunBudget  # noqa: E402
from app.trading.domain.proposal import Side, propose  # noqa: E402
from app.trading.infrastructure.checkpointer import build_checkpointer  # noqa: E402
from app.trading.infrastructure.graph import build_trading_graph  # noqa: E402
from app.trading.interface.runner import RECURSION_LIMIT  # noqa: E402

MAX_USD = 0.60
# ACN's trader cited these claims for the case in favour; reused as a buy's reasons.
REASONS = (
    "Cash generation and cash conversion are solid [C:fcf-growth] "
    "[C:cash-earnings-quality], and the valuation looks cheap against the "
    "company's own history [C:cheap-history]."
)


async def after_trader(graph, thread_id: str) -> dict:
    """The state right after the trader: the earliest snapshot whose next node
    is the risk panel's first (later ones are the panel's own rounds)."""
    found = None
    async for snap in graph.aget_state_history({"configurable": {"thread_id": thread_id}}):
        if snap.next == ("neutral_turn",):
            found = snap
    assert found and not found.values.get("risk_turns"), "no checkpoint right after the trader"
    return dict(found.values)


def total_usd(values: dict) -> float:
    return sum({e.event_id: e.usd for e in values["cost_events"]}.values())


async def main(source: str, target: str, dry: bool) -> None:
    async with build_checkpointer() as checkpointer:
        graph = build_trading_graph(checkpointer)
        values = await after_trader(graph, source)
        values["proposal"] = propose(Side.BUY, values["technical_report"], REASONS)
        values["proposal_gaps"] = []
        values["budget"] = RunBudget(
            max_usd=MAX_USD, deadline_utc=datetime.now(UTC) + timedelta(minutes=30)
        )
        print("Proposal:", values["proposal"])
        config: RunnableConfig = {
            "configurable": {"thread_id": target},
            "recursion_limit": RECURSION_LIMIT,
        }
        assert not (await graph.aget_state(config)).values, f"thread {target} already exists"
        if dry:
            return
        await graph.aupdate_state(config, values, as_node="trader")
        result = await graph.ainvoke(None, config=config)

    memo = result["decision_memo"]
    print("Replay cost:", round(total_usd(result) - total_usd(values), 4))
    print("Ruling:", memo.ruling, "samples:", [str(r) for r in memo.ruling_samples])
    print("Verdict:", memo.verdict, "final:", memo.final_proposal)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], "--dry" in sys.argv))
