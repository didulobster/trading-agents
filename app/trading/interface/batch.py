"""Run one batch: each ticker in turn, as of one date (step 4, D44, D45).

Each run is the command line's own (`cli.run_and_save`): capped, saved to
the vault, and appended to the track record when it finishes. A run that
fails is reported and the batch goes on. Started only on the user's yes:
nothing schedules it. It refuses to start while the EDGAR API server runs
other code than this checkout: the fundamentals tools run there. It refuses
an `as_of` that has not closed yet: the run would see data only up to today
but be logged and scored as of the later date.

    uv run python -m app.trading.interface.batch --as-of 2026-06-12 MSFT NFLX
    uv run python -m app.trading.interface.batch --as-of 2026-06-12 MSFT NFLX --dry
"""

if __name__ == "__main__":
    # Entry point: .env first, before the imports below read their settings.
    from app.shared.config import load_env

    load_env()

import argparse
import asyncio
import sys
import traceback
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date

from app.edgar_research.fundamentals_memo import server_problem
from app.shared.ticker import ticker_arg
from app.trading.domain.budget import total_spend
from app.trading.interface.cli import run_and_save

MAX_USD = 0.60  # each run's cap
# A warm run, measured 2026-12-13 (MSFT $0.162, ACN $0.168). A ticker whose
# filings are not in the corpus yet costs more on its first run.
ESTIMATE_USD = 0.17
COLD_EXTRA_USD = 0.33

RunOne = Callable[[str, str], Awaitable[dict | None]]


@dataclass
class BatchRun:
    ticker: str
    thread_id: str
    outcome: str
    usd: float | None  # None when the run failed before reporting its spend


def thread_for(ticker: str, as_of: date, suffix: str = "") -> str:
    return f"track-{ticker}-{as_of.isoformat()}{suffix}"


async def run_batch(
    tickers: list[str], as_of: date, run_one: RunOne, suffix: str = ""
) -> list[BatchRun]:
    """Run each ticker in order with `run_one(ticker, thread_id)`, all in
    the caller's event loop (see `cli.run_and_save`)."""
    runs = []
    for ticker in tickers:
        thread = thread_for(ticker, as_of, suffix)
        print(f"\n=== {ticker} as of {as_of} (thread {thread}) ===")
        try:
            result = await run_one(ticker, thread)
        except Exception as e:  # the batch goes on; this run is reported
            traceback.print_exc()
            runs.append(BatchRun(ticker, thread, f"failed: {e!r}", None))
            continue
        runs.append(BatchRun(ticker, thread, describe(result), spend(result)))
    print(summary(runs))
    return runs


def describe(result: dict | None) -> str:
    if result is None:
        return "refused: see its message above"
    memo = result.get("decision_memo")
    if memo is not None:
        return f"verdict {memo.verdict.value}"
    terminated = result.get("run_terminated_by")
    return f"no memo: {terminated.value if terminated else 'unknown'}"


def spend(result: dict | None) -> float | None:
    return total_spend(result.get("cost_events") or []) if result is not None else 0.0


def summary(runs: list[BatchRun]) -> str:
    lines = ["", "=== batch ==="]
    for r in runs:
        usd = "cost unknown, see the cost log" if r.usd is None else f"${r.usd:.3f}"
        lines.append(f"{r.ticker:<6} {r.outcome:<40} {usd}")
    known = sum(r.usd for r in runs if r.usd is not None)
    lines.append(
        f"total: ${known:.3f}" + (" + unknown" if any(r.usd is None for r in runs) else "")
    )
    return "\n".join(lines)


def date_problem(as_of: date, today: date) -> str | None:
    """Why `as_of` cannot be run today: its close is not in yet. A day
    closes only after it ends, so `as_of` today is refused too."""
    if as_of >= today:
        return f"{as_of} has not closed yet (today is {today}); run it after"
    return None


def dry_run(tickers: list[str], as_of: date, suffix: str = "") -> str:
    """What the batch would run and cost. Calls nothing."""
    lines = [f"Would run {len(tickers)} as of {as_of}, each capped at ${MAX_USD:.2f}:"]
    lines += [
        f"  {t:<6} thread {thread_for(t, as_of, suffix)}  ~${ESTIMATE_USD:.2f}" for t in tickers
    ]
    lines.append(
        f"Estimated total: ${ESTIMATE_USD * len(tickers):.2f}, plus up to "
        f"${COLD_EXTRA_USD:.2f} for each ticker whose filings are not in the corpus yet"
    )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one batch of tickers as of one date")
    parser.add_argument("tickers", nargs="+", type=ticker_arg)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True)
    parser.add_argument("--thread-suffix", default="", help="e.g. -r2 to retry on new threads")
    parser.add_argument("--dry", action="store_true", help="print the runs and estimate only")
    args = parser.parse_args()

    if args.dry:
        print(dry_run(args.tickers, args.as_of, args.thread_suffix))
        return

    problem = date_problem(args.as_of, date.today()) or server_problem()
    if problem:
        sys.exit(f"Not started: {problem}")

    asyncio.run(
        run_batch(
            args.tickers,
            args.as_of,
            lambda ticker, thread: run_and_save(ticker, thread, args.as_of, None, max_usd=MAX_USD),
            args.thread_suffix,
        )
    )


if __name__ == "__main__":
    main()
