"""The track record file, and the two facts an entry needs from outside the
run: the most recent close when it is logged, and the git commit it ran on."""

from __future__ import annotations

import subprocess
from datetime import date, timedelta
from pathlib import Path

import yfinance as yf

from app.trading.domain.track_record import TrackRecordEntry

REPO_ROOT = Path(__file__).resolve().parents[3]
TRACK_RECORD = REPO_ROOT / "docs" / "track-record.jsonl"
# The benchmark's bars are the trading calendar (D46): its last bar is the
# most recent close.
BENCHMARK = "QQQ"


def append_entry(entry: TrackRecordEntry, path: Path = TRACK_RECORD) -> None:
    with path.open("a") as f:
        f.write(entry.model_dump_json() + "\n")


def read_entries(path: Path = TRACK_RECORD) -> list[TrackRecordEntry]:
    if not path.exists():
        return []
    lines = path.read_text().splitlines()
    return [TrackRecordEntry.model_validate_json(line) for line in lines if line.strip()]


def latest_close_date(on: date | None = None) -> date:
    """The date of the benchmark's last daily bar on or before `on` (today
    by default): the most recent close when a run made that day is logged."""
    on = on or date.today()
    bars = yf.Ticker(BENCHMARK).history(
        start=on - timedelta(days=10), end=on + timedelta(days=1), interval="1d"
    )
    return bars.index[-1].date()


def git_commit() -> str:
    """The checkout's commit, with "-dirty" when tracked files other than the
    track record have changes: a batch appends to it between runs, and that
    is not a change to the code that ran."""
    commit = _git("rev-parse", "--short=12", "HEAD")
    own = f":!{TRACK_RECORD.relative_to(REPO_ROOT)}"
    changed = _git("status", "--porcelain", "--untracked-files=no", "--", ".", own)
    return commit + "-dirty" if changed else commit


def _git(*args: str) -> str:
    out = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, check=True)
    return out.stdout.strip()


def adjusted_closes(ticker: str, start: date) -> dict[date, float]:
    """Daily closes adjusted for splits and dividends (D40), from `start` to
    the latest bar."""
    bars = yf.Ticker(ticker).history(start=start, interval="1d", auto_adjust=True)
    return {ts.date(): float(close) for ts, close in zip(bars.index, bars["Close"], strict=True)}
