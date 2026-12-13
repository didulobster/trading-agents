"""Scoring the track record against the benchmark (step 4, D40, D41, D46, D47, D50).

Pure: closes are passed in as {date: adjusted close}, nothing is fetched.
An excess return is a fraction (0.05 is 5 points); a horizon not reached
yet has no score, which is not zero.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping
from datetime import date
from statistics import mean
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.trading.domain.decision_memo import Verdict
from app.trading.domain.track_record import RunKind, TrackRecordEntry

HORIZONS = (21, 63, 126)  # trading days: about 1, 3 and 6 months
DECIDING = 63  # 3 months, as the proposal's horizon (D31)
MIN_BUYS = 8

Closes = Mapping[date, float]


class Score(BaseModel):
    model_config = ConfigDict(frozen=True)

    entry: TrackRecordEntry
    excess: dict[int, float | None]


class Bar(BaseModel):
    status: Literal["pass", "fail", "not readable"]
    buys: int
    buy_mean: float | None = None
    hold_mean: float | None = None


def excess_return(ticker: Closes, benchmark: Closes, as_of: date, horizon: int) -> float | None:
    """The ticker's return minus the benchmark's, from the last close on or
    before `as_of` to the close `horizon` trading days later. The benchmark's
    bars are the trading calendar."""
    days = sorted(benchmark)
    start = bisect_right(days, as_of) - 1
    assert start >= 0, f"no benchmark close on or before {as_of}"
    if start + horizon >= len(days):
        return None
    first, last = days[start], days[start + horizon]
    return _change(ticker, first, last) - _change(benchmark, first, last)


def _change(closes: Closes, first: date, last: date) -> float:
    return closes[last] / closes[first] - 1


def score(entry: TrackRecordEntry, ticker: Closes, benchmark: Closes) -> Score:
    return Score(
        entry=entry,
        excess={h: excess_return(ticker, benchmark, entry.as_of, h) for h in HORIZONS},
    )


def group_series(scores: list[Score]) -> list[tuple[dict[str, str], list[Score]]]:
    """Entries are scored apart when a node they both ran used a different
    model (D47). A node missing from one entry's map is not a difference: a
    node that spent nothing has no cost event (no news to read, or a cached
    fundamentals report), so its model is not recorded."""
    groups: list[tuple[dict[str, str], list[Score]]] = []
    for s in scores:
        for models, members in groups:
            if all(models.get(node, model) == model for node, model in s.entry.models.items()):
                models.update(s.entry.models)
                members.append(s)
                break
        else:
            groups.append((dict(s.entry.models), [s]))
    return groups


def read_bar(scores: list[Score]) -> Bar:
    """Step 5's bar over one series (D50): at least 8 live buys with a
    63-day score, their mean excess return above 0 and above the holds'.
    Backdated runs never count (D39)."""
    live = [s for s in scores if s.entry.kind == "live" and s.excess[DECIDING] is not None]
    buys = _scored(live, Verdict.BUY)
    holds = _scored(live, Verdict.HOLD)
    if len(buys) < MIN_BUYS or not holds:
        return Bar(status="not readable", buys=len(buys))
    buy_mean, hold_mean = mean(buys), mean(holds)
    passed = buy_mean > 0 and buy_mean > hold_mean
    return Bar(
        status="pass" if passed else "fail",
        buys=len(buys),
        buy_mean=buy_mean,
        hold_mean=hold_mean,
    )


def _scored(scores: list[Score], verdict: Verdict, horizon: int = DECIDING) -> list[float]:
    values = [s.excess[horizon] for s in scores if s.entry.verdict is verdict]
    return [v for v in values if v is not None]


def render_report(scores: list[Score]) -> str:
    """Per series and kind: counts by verdict, mean excess return by verdict
    at each horizon, and, for live runs, the bar."""
    lines: list[str] = []
    for number, (models_by_node, members) in enumerate(group_series(scores), start=1):
        models = ", ".join(sorted(set(models_by_node.values())))
        lines.append(f"Series {number} ({models})")
        for kind in ("live", "backdated"):
            of_kind = [s for s in members if s.entry.kind == kind]
            if of_kind:
                lines += _render_kind(kind, of_kind)
    return "\n".join(lines) if lines else "The track record is empty."


def _render_kind(kind: RunKind, scores: list[Score]) -> list[str]:
    label = "live" if kind == "live" else "backdated: an upper bound, not evidence"
    lines = [f"  {label}: {len(scores)} memos"]
    for verdict in Verdict:
        members = [s for s in scores if s.entry.verdict is verdict]
        if not members:
            continue
        row = f"    {verdict.value:<10} {len(members):>3}   "
        if verdict is Verdict.UNRESOLVED:
            lines.append(row + "counted, not scored")
            continue
        cells = [_cell(_scored(members, verdict, h), h) for h in HORIZONS]
        lines.append(row + "   ".join(cells))
    if kind == "live":
        bar = read_bar(scores)
        lines.append(
            f"    bar: {bar.status}, {bar.buys} of {MIN_BUYS} buys scored at {DECIDING} days"
        )
    return lines


def _cell(values: list[float], horizon: int) -> str:
    if not values:
        return f"{horizon}d: not reached"
    return f"{horizon}d: {mean(values) * 100:+.1f} pts (n={len(values)})"
