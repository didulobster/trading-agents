"""Replay a saved run from the Research Manager on, live: tries a changed
Research Manager prompt on a debate that already ran.

Copies the source run's state as it stood right after the debate closed
into a new thread and runs the graph on: Research Manager, trader, risk
panel, manager. Prints the source's thesis and trader choice next to the
replay's. About $0.04. Nothing is written to the vault or the track record
(both are the command line's, not the graph's).

    uv run python -m scripts.replay_from_research_manager SOURCE_THREAD NEW_THREAD [--dry]
"""

if __name__ == "__main__":
    from app.shared.config import load_env

    load_env()

import asyncio
import sys
from datetime import UTC, datetime, timedelta

from langchain_core.runnables import RunnableConfig

from app.trading.domain.budget import RunBudget
from app.trading.infrastructure.checkpointer import build_checkpointer
from app.trading.infrastructure.graph import build_trading_graph
from app.trading.interface.runner import RECURSION_LIMIT

MAX_USD = 0.60


def after_debate(history) -> dict | None:
    """The source's state when the Research Manager was next: the debate is
    closed and nothing after it has run. `history` is newest first."""
    for snap in history:
        if snap.next == ("research_manager",):
            return dict(snap.values)
    return None


def seed(values: dict, now: datetime) -> dict:
    """The source's state with a budget of its own: the source's deadline
    passed long ago and would abort the replay."""
    return {
        **values,
        "budget": RunBudget(max_usd=MAX_USD, deadline_utc=now + timedelta(minutes=30)),
    }


def total_usd(values: dict) -> float:
    return sum({e.event_id: e.usd for e in values.get("cost_events") or []}.values())


def show(label: str, values: dict) -> None:
    memo, proposal = values["decision_memo"], values["proposal"]
    print(f"\n=== {label} ===")
    print(f"THESIS: {values['research'].thesis}")
    print(f"TRADER: {proposal.chosen}: {proposal.reasons}")
    print(f"RULING: {memo.ruling} {[str(r) for r in memo.ruling_samples]}; VERDICT: {memo.verdict}")


async def main(source: str, target: str, dry: bool) -> None:
    async with build_checkpointer() as checkpointer:
        graph = build_trading_graph(checkpointer)
        source_config: RunnableConfig = {"configurable": {"thread_id": source}}
        history = [s async for s in graph.aget_state_history(source_config)]
        values = after_debate(history)
        assert values is not None, f"{source} has no state right after its debate"
        config: RunnableConfig = {
            "configurable": {"thread_id": target},
            "recursion_limit": RECURSION_LIMIT,
        }
        assert not (await graph.aget_state(config)).values, f"thread {target} already exists"
        print(f"Replaying {source} from the Research Manager into {target}")
        if dry:
            return
        await graph.aupdate_state(config, seed(values, datetime.now(UTC)), as_node="debate_close")
        result = await graph.ainvoke(None, config=config)

    show(f"source {source}", history[0].values)
    show(f"replay {target}", result)
    print(f"\nReplay cost: ${total_usd(result) - total_usd(values):.4f}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], "--dry" in sys.argv))
