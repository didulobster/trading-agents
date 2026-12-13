"""Audit a finished run's checkpoint for anything dated after its `as_of`.

Prints the latest date under each part of the state, any date after
`as_of`, and checks prices, whose bars the state does not keep: the
technical report's last close must be the vendor's close on the last
trading day on or before `as_of`. Free.

    uv run python -m scripts.audit_lookahead THREAD_ID
"""

import asyncio
import sys
from datetime import timedelta

from app.shared.config import load_env

load_env()
import yfinance as yf  # noqa: E402
from langchain_core.runnables import RunnableConfig  # noqa: E402

from app.trading.application.lookahead_audit import after_as_of, latest_by_source  # noqa: E402
from app.trading.infrastructure.checkpointer import build_checkpointer  # noqa: E402
from app.trading.infrastructure.graph import build_trading_graph  # noqa: E402


async def audit(thread_id: str) -> bool:
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    async with build_checkpointer() as checkpointer:
        state = (await build_trading_graph(checkpointer).aget_state(config)).values
    as_of = state["as_of_date"]
    print(f"{state['ticker']} as of {as_of} (thread {thread_id})")
    for source, latest in sorted(latest_by_source(state).items()):
        print(f"  {source:<22} latest {latest}  {'AFTER as_of' if latest > as_of else 'ok'}")
    late = after_as_of(state)
    for path, d in late:
        print(f"  LATE: {path} = {d}")
    prices_ok = check_prices(state)
    print("PASS" if not late and prices_ok else "FAIL")
    return not late and prices_ok


def check_prices(state: dict) -> bool:
    report = state.get("technical_report")
    if report is None:
        print("  prices: no technical report")
        return True
    as_of = state["as_of_date"]
    bars = yf.Ticker(state["ticker"]).history(
        start=as_of - timedelta(days=10), end=as_of + timedelta(days=1), interval="1d"
    )
    vendor = float(bars["Close"].iloc[-1])
    run = report.indicators.last_close
    same = abs(run - vendor) <= 1e-6 * vendor
    day = bars.index[-1].date()
    print(
        f"  prices: the run's last close {run:.4f}, the vendor's on {day} {vendor:.4f}"
        f"  {'ok' if same else 'DIFFERENT'}"
    )
    return same


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(audit(sys.argv[1])) else 1)
