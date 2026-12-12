"""Step 3.3: the trader chooses a side; Python sizes it (D27, D28, D34).
Stub model throughout — no network, no cost."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver

import app.trading.application.nodes as nodes
import app.trading.infrastructure.trader_port as port
from app.trading.domain.budget import RunBudget, RunTermination
from app.trading.domain.decision_memo import ResearchManagerPayload
from app.trading.domain.proposal import Side, TransactionProposal, propose
from app.trading.domain.technical_report import TechnicalIndicators, TechnicalReport
from app.trading.infrastructure.checkpointer import build_serde
from app.trading.infrastructure.graph import build_trading_graph
from app.trading.infrastructure.synthesis_port import SynthesisReferenceError
from tests.trading.states import partial_state
from tests.trading.stubs import stub_research_manager, stub_trader
from tests.trading.test_debate_graph import (
    _stub_debate,
    _stub_fundamentals,
    _stub_risk_panel,
    _stub_synthesis,
)
from tests.trading.test_synthesis_port import _FakeClient, _state

RESEARCH = ResearchManagerPayload(
    bull_case="Margins hold [C:margin-hold].",
    bear_case="Growth may slow [C:margin-hold].",
    thesis="Stable margins carry the case [C:margin-hold].",
)
TECHNICAL = TechnicalReport(
    ticker="ACN",
    as_of_date=_state()["as_of_date"],
    data_source="yfinance",
    bars_used=250,
    bars_dropped_invalid=0,
    indicators=TechnicalIndicators(last_close=439.91, atr_14=15.93),
    interpretation="",
)


def _trader_state(**extra) -> dict:
    return _state(research=RESEARCH, technical_report=TECHNICAL, **extra)


def _side(side: str, reasons: str = "Margins hold [C:margin-hold].") -> dict:
    return {"reasons": reasons, "side": side}


@pytest.fixture(autouse=True)
def _no_cost_log(monkeypatch):
    monkeypatch.setattr(port, "log_cost", lambda *a, **k: 0.02)


def _schema_types(schema) -> set[str]:
    """Every "type" anywhere in a JSON schema."""
    if isinstance(schema, dict):
        found = {schema["type"]} if isinstance(schema.get("type"), str) else set()
        return found.union(*(_schema_types(v) for v in schema.values()))
    if isinstance(schema, list):
        return set().union(*(_schema_types(v) for v in schema))
    return set()


def test_the_tool_offers_only_buy_sell_and_no_trade_and_no_number():
    schema = port._trader_tool()["input_schema"]

    assert set(schema["properties"]) == {"reasons", "side"}
    assert schema["properties"]["side"]["enum"] == ["buy", "sell", "no trade"]
    assert _schema_types(schema) <= {"object", "string"}


@pytest.mark.anyio
async def test_the_proposal_is_sized_in_code_from_the_technical_report():
    client = _FakeClient([_side("buy")])

    proposal, gaps, event = await port.run_trader(_trader_state(), client=client)

    assert proposal == propose(Side.BUY, TECHNICAL, "Margins hold [C:margin-hold].")
    assert proposal.size == 0.10 and proposal.stop == pytest.approx(408.05)
    assert gaps == []
    assert event.node == "trader"


@pytest.mark.anyio
async def test_an_unknown_claim_is_rejected_and_retried_once():
    bad = _side("sell", "Margins collapse [C:made-up].")
    client = _FakeClient([bad, _side("sell")])

    proposal, _, _ = await port.run_trader(_trader_state(), client=client)

    assert len(client.messages.calls) == 2
    assert "made-up" in json.dumps(client.messages.calls[1]["messages"])
    assert proposal.side is Side.SELL


@pytest.mark.anyio
async def test_an_unknown_claim_twice_raises():
    bad = _side("sell", "Margins collapse [C:made-up].")
    with pytest.raises(SynthesisReferenceError):
        await port.run_trader(_trader_state(), client=_FakeClient([bad, bad]))


@pytest.mark.anyio
async def test_an_unbacked_number_in_the_reasons_is_a_gap():
    client = _FakeClient([_side("no trade", "Shares could fall 37.5% [C:margin-hold].")])

    _, gaps, _ = await port.run_trader(_trader_state(), client=client)

    assert len(gaps) == 1 and "37.5" in gaps[0]


@pytest.mark.anyio
async def test_the_prompt_holds_the_synthesis_and_the_claims_not_the_evidence_pack():
    client = _FakeClient([_side("no trade")])

    await port.run_trader(_trader_state(), client=client)

    system = "\n".join(b["text"] for b in client.messages.calls[0]["system"])
    assert RESEARCH.thesis in system and RESEARCH.bear_case in system
    assert "[C:margin-hold] (bull, fundamentals) Operating margin is stable." in system
    assert "Revenue grew to 64.9 billion" not in system  # the fundamentals report


@pytest.mark.anyio
async def test_its_cost_is_logged_as_trading_trader(monkeypatch):
    logged = []
    monkeypatch.setattr(port, "log_cost", lambda *a, **k: logged.append(a[:2]) or 0.02)

    _, _, event = await port.run_trader(_trader_state(), client=_FakeClient([_side("buy")]))

    assert logged == [("ACN", "trading-trader")]
    assert event.usd == 0.02


def test_the_proposal_survives_msgpack_roundtrip():
    serde = build_serde()
    proposal = propose(Side.BUY, TECHNICAL, "Margins hold [C:margin-hold].")

    restored = serde.loads_typed(serde.dumps_typed(proposal))

    assert restored == proposal
    assert isinstance(restored, TransactionProposal) and isinstance(restored.side, Side)


def test_a_state_with_no_proposal_says_so_in_the_gaps():
    no_proposal = partial_state(ticker="ACN")
    assert nodes._proposal_caveats(no_proposal) == ["no proposal: the trader did not run"]


def _graph_stubs(monkeypatch, side=Side.NO_TRADE) -> list:
    _stub_debate(monkeypatch)
    _stub_fundamentals(monkeypatch)
    _stub_risk_panel(monkeypatch)
    _stub_synthesis(monkeypatch)
    stub_research_manager(monkeypatch)
    calls: list = []
    stub_trader(monkeypatch, side, calls)
    return calls


async def _run(graph, **state):
    config: RunnableConfig = {"configurable": {"thread_id": f"trader-{uuid.uuid4()}"}}
    return await graph.ainvoke(
        {"ticker": "ACN", "as_of_date": TECHNICAL.as_of_date, **state}, config=config
    )


@pytest.mark.anyio
async def test_an_only_run_without_prices_finishes_with_the_buy_unsized(monkeypatch):
    """`--only fundamentals` has no technical report: the trader still runs,
    and a buy becomes no trade with its reason in the memo's gaps (D36)."""
    calls = _graph_stubs(monkeypatch, Side.BUY)

    result = await _run(build_trading_graph(InMemorySaver(), analysts=["fundamentals"]))

    assert len(calls) == 1
    assert (result["proposal"].chosen, result["proposal"].side) == (Side.BUY, Side.NO_TRADE)
    gap = "proposal: the buy cannot be sized: no technical report"
    assert gap in result["decision_memo"].data_gaps
    assert [e.node for e in result["cost_events"]].count("trader") == 1


@pytest.mark.anyio
async def test_the_traders_cost_counts_toward_the_runs_cap(monkeypatch):
    """The stub debate logs no cost; the Research Manager's 0.01 is under a
    0.015 cap and the trader's takes the run to 0.02, over it, so the guarded
    edge after the trader aborts before the risk panel runs."""
    _graph_stubs(monkeypatch)
    budget = RunBudget(max_usd=0.015, deadline_utc=datetime.now(UTC) + timedelta(hours=1))

    result = await _run(
        build_trading_graph(InMemorySaver(), analysts=["fundamentals"]), budget=budget
    )

    assert result["run_terminated_by"] == RunTermination.BUDGET_EXCEEDED
    assert "proposal" in result and not result.get("risk_turns")
