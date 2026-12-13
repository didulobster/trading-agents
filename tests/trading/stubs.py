"""Stand-ins for the models, shared by tests. Tests never call a model."""

import app.trading.application.nodes as nodes
from app.trading.domain.budget import CostEvent
from app.trading.domain.decision_memo import ResearchManagerPayload
from app.trading.domain.proposal import Side, propose

STUB_RESEARCH = ResearchManagerPayload(
    bull_case="stub bull", bear_case="stub bear", thesis="stub thesis"
)


def stub_research_manager(monkeypatch, calls: list | None = None) -> None:
    """Replaces the Research Manager's model call at the seam
    research_manager_node calls through; appends each call's state to `calls`."""

    async def fake(state, *, claims, client=None, temperature=None):
        if calls is not None:
            calls.append(state)
        return STUB_RESEARCH, 0.01, [], _event("research_manager", len(calls or []))

    monkeypatch.setattr(nodes, "run_research_manager", fake)


def stub_trader(monkeypatch, side: Side = Side.NO_TRADE, calls: list | None = None) -> None:
    """Replaces the trader's model call: it chooses `side`, and the proposal
    is sized from the state's technical report as the real port does."""

    async def fake(state, *, client=None):
        if calls is not None:
            calls.append(state)
        proposal = propose(side, state.get("technical_report"), "stub reasons")
        return proposal, [], _event("trader", len(calls or []))

    monkeypatch.setattr(nodes, "run_trader", fake)


def _event(node: str, n: int) -> CostEvent:
    return CostEvent(
        event_id=f"{node}-{n}",
        node=node,
        model="stub",
        input_tokens=0,
        output_tokens=0,
        cache_creation_input_tokens=0,
        cache_read_input_tokens=0,
        usd=0.01,
    )


def schema_types(schema) -> set[str]:
    """Every "type" anywhere in a tool's JSON schema."""
    if isinstance(schema, dict):
        found = {schema["type"]} if isinstance(schema.get("type"), str) else set()
        return found.union(*(schema_types(v) for v in schema.values()))
    if isinstance(schema, list):
        return set().union(*(schema_types(v) for v in schema))
    return set()
