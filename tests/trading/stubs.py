"""Stub models shared by tests that run the graph. Tests never call a model."""

import app.trading.application.nodes as nodes
from app.trading.domain.budget import CostEvent
from app.trading.domain.decision_memo import ResearchManagerPayload

STUB_RESEARCH = ResearchManagerPayload(
    bull_case="stub bull", bear_case="stub bear", thesis="stub thesis"
)


def stub_research_manager(monkeypatch, calls: list | None = None) -> None:
    """Replaces the Research Manager's model call at the seam
    research_manager_node calls through; appends each call's state to `calls`."""

    async def fake(state, *, claims, client=None, temperature=None):
        if calls is not None:
            calls.append(state)
        event = CostEvent(
            event_id=f"research-{len(calls or [])}",
            node="research_manager",
            model="stub",
            input_tokens=0,
            output_tokens=0,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
            usd=0.01,
        )
        return STUB_RESEARCH, 0.01, [], event

    monkeypatch.setattr(nodes, "run_research_manager", fake)
