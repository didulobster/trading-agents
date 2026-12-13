"""Append a finished run from its checkpoint to the track record (D48).

For runs made before the runner logged them. `run_at` is the checkpoint's
time, and live or backdated is judged against the close current then.

    uv run python -m scripts.backfill_track_record THREAD_ID GIT_COMMIT
"""

import asyncio
import sys
from datetime import datetime

from app.shared.config import load_env

load_env()
from langchain_core.runnables import RunnableConfig  # noqa: E402

from app.trading.domain.track_record import entry_from_run  # noqa: E402
from app.trading.infrastructure.checkpointer import build_checkpointer  # noqa: E402
from app.trading.infrastructure.graph import build_trading_graph  # noqa: E402
from app.trading.infrastructure.track_record_port import (  # noqa: E402
    append_entry,
    latest_close_date,
)


async def backfill(thread_id: str, commit: str) -> None:
    config: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    async with build_checkpointer() as checkpointer:
        snapshot = await build_trading_graph(checkpointer).aget_state(config)
    assert snapshot.values and not snapshot.next, f"{thread_id} has not finished"
    assert snapshot.created_at is not None
    run_at = datetime.fromisoformat(snapshot.created_at)
    entry = entry_from_run(
        snapshot.values,
        thread_id=thread_id,
        run_at=run_at,
        latest_close=latest_close_date(run_at.date()),
        git_commit=commit,
    )
    assert entry is not None, f"{thread_id} has no finished memo"
    append_entry(entry)
    print(entry.model_dump_json(indent=2))


if __name__ == "__main__":
    asyncio.run(backfill(sys.argv[1], sys.argv[2]))
