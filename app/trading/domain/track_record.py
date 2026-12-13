"""The track record: one entry per finished decision memo (step 4, D42).

Pure: every input is passed in, nothing is fetched. Terms are defined in
app/trading/CONTEXT.md (Track record, Live run, Backdated run); rules in
docs/plans/PLAN.md, Step 4 (D39-D51).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.trading.domain.budget import RunTermination
from app.trading.domain.decision_memo import DecisionMemo, Verdict
from app.trading.domain.proposal import Ruling, TransactionProposal

RunKind = Literal["live", "backdated"]


class TrackRecordEntry(BaseModel):
    """One finished run. `as_of_close` is the technical report's last close,
    None when the run had no technical report; scores use adjusted closes
    fetched when scoring, never this. `models` maps each node to the model
    its cost events name."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    as_of: date
    run_at: datetime
    thread_id: str
    kind: RunKind
    verdict: Verdict
    ruling: Ruling | None
    proposal: TransactionProposal | None
    as_of_close: float | None
    models: dict[str, str]
    git_commit: str


def run_kind(as_of: date, latest_close: date) -> RunKind:
    """Live when no close exists after `as_of` when the run is logged: a
    Saturday run as of the Friday is live, as of the Thursday backdated."""
    return "backdated" if latest_close > as_of else "live"


def finished_memo(state: dict) -> DecisionMemo | None:
    """The run's memo, or None when the run did not finish: an aborted run,
    or one stopped by its cost cap or deadline, is not in the track record."""
    terminated = state.get("run_terminated_by")
    if terminated not in (None, RunTermination.COMPLETED):
        return None
    return state.get("decision_memo")


def entry_from_run(
    state: dict,
    *,
    thread_id: str,
    run_at: datetime,
    latest_close: date,
    git_commit: str,
) -> TrackRecordEntry | None:
    """The entry for a finished run's final state, or None if it did not finish."""
    memo = finished_memo(state)
    if memo is None:
        return None
    as_of: date = state["as_of_date"]
    report = state.get("technical_report")
    return TrackRecordEntry(
        ticker=state["ticker"],
        as_of=as_of,
        run_at=run_at,
        thread_id=thread_id,
        kind=run_kind(as_of, latest_close),
        verdict=memo.verdict,
        ruling=memo.ruling,
        proposal=memo.proposal,
        as_of_close=report.indicators.last_close if report else None,
        models={e.node: e.model for e in state.get("cost_events") or []},
        git_commit=git_commit,
    )
