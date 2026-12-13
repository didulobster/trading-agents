"""Step 3.5: the manager rules on the proposal and the memo shows it (D32,
D33, D38). The real synthesizer and Risk Judge code run; only the model calls
are stubbed, so no network and no cost."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pandas as pd
import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver

import app.trading.application.nodes as nodes
import app.trading.application.risk_nodes as risk_nodes
import app.trading.infrastructure.price_data_port as pdp
import app.trading.infrastructure.synthesis_port as synthesis_port
from app.trading.domain.decision_memo import Verdict
from app.trading.domain.proposal import Ruling, Side, TransactionProposal
from app.trading.infrastructure.decision_memo_port import _format_memo_markdown
from app.trading.infrastructure.graph import build_trading_graph
from app.trading.interface.api import TradingAnalysisResponse
from tests.trading.states import partial_state
from tests.trading.stubs import STUB_RESEARCH, stub_research_manager, stub_trader
from tests.trading.test_debate_graph import _stub_debate, _stub_fundamentals
from tests.trading.test_risk_verdict_sampling import _panel
from tests.trading.test_risk_verdict_sampling import _turn as sampling_turn
from tests.trading.test_synthesis_port import _FakeClient
from tests.trading.test_synthesis_port import _state as synthesis_state

BUY = TransactionProposal(
    chosen=Side.BUY,
    side=Side.BUY,
    size=0.1,
    entry=439.91,
    stop=408.05,
    horizon_months=3,
    reasons="Margins hold [C:margin-hold].",
)


def _judge(ruling: str) -> dict:
    return {
        "risk_narrative": "Customer concentration is the key risk [RF0001].",
        "reasoning": f"The ledger supports a ruling to {ruling} [RF0001] [C:margin-hold].",
        "watch_items": ["Watch the top customer's share [RF0001]."],
        "ruling": ruling,
    }


@pytest.fixture(autouse=True)
def _stubbed_models(monkeypatch):
    """The extra samples' risk panels name one factor, RF0001; cost logging
    is off."""

    async def panel_turn(state, persona, turn_index):
        return sampling_turn(turn_index, persona, propose=turn_index == 0)

    monkeypatch.setattr(risk_nodes, "run_risk_turn", panel_turn)
    monkeypatch.setattr(synthesis_port, "log_cost", lambda *a, **k: 0.01)


def _judge_answers(monkeypatch, rulings: list[str]) -> _FakeClient:
    client = _FakeClient([_judge(r) for r in rulings])
    monkeypatch.setattr(synthesis_port, "get_client", lambda *a, **k: client)
    monkeypatch.setattr(nodes, "get_client", lambda *a, **k: client)
    return client


async def _rule(monkeypatch, rulings: list[str], proposal=BUY):
    client = _judge_answers(monkeypatch, rulings)
    state = partial_state(
        **synthesis_state(research=STUB_RESEARCH, proposal=proposal, risk_turns=_panel())
    )
    memo = (await nodes.synthesizer_node(state))["decision_memo"]
    assert len(client.messages.calls) == len(rulings)
    return memo


@pytest.mark.anyio
async def test_approve_five_times_keeps_the_proposals_size(monkeypatch):
    memo = await _rule(monkeypatch, ["approve"] * 5)

    assert memo.ruling is Ruling.APPROVE and memo.verdict == Verdict.BUY
    assert memo.final_proposal == BUY
    assert memo.ruling_samples == [Ruling.APPROVE] * 5


@pytest.mark.anyio
async def test_halve_three_times_halves_it(monkeypatch):
    memo = await _rule(monkeypatch, ["approve", "halve", "halve", "reject", "halve"])

    assert memo.ruling is Ruling.HALVE and memo.verdict == Verdict.BUY
    # The memo is a halve sample's own, so its reasoning argues its ruling.
    assert "a ruling to halve" in memo.reasoning
    # Agreement counts the rulings, 3 of 5 shrunk to (3+1)/(5+2) = 0.57; the
    # verdicts would be 4 of 5, (4+1)/(5+2) = 0.71, since approve and halve
    # both leave a buy.
    assert memo.verdict_agreement == 0.57
    assert memo.final_proposal is not None and memo.final_proposal.size == 0.05
    assert "majority halve" in " ".join(memo.data_gaps)


@pytest.mark.anyio
async def test_reject_three_times_is_hold(monkeypatch):
    memo = await _rule(monkeypatch, ["reject", "halve", "reject", "approve", "reject"])

    assert memo.ruling is Ruling.REJECT and memo.verdict == Verdict.HOLD
    assert memo.final_proposal is not None and memo.final_proposal.side is Side.NO_TRADE


@pytest.mark.anyio
async def test_a_two_two_one_split_is_unresolved_and_shows_the_split(monkeypatch):
    memo = await _rule(monkeypatch, ["approve", "halve", "approve", "halve", "reject"])

    assert memo.verdict == Verdict.UNRESOLVED and memo.ruling is None
    assert memo.final_proposal is not None and memo.final_proposal.side is Side.NO_TRADE
    split = "['approve', 'halve', 'approve', 'halve', 'reject'] — no majority, so no trade"
    assert any(split in g for g in memo.data_gaps)
    assert "**Manager's ruling:** none (no majority, so no trade)" in _format_memo_markdown(memo)


@pytest.mark.anyio
async def test_no_majority_on_a_no_trade_proposal_is_hold(monkeypatch):
    """Nothing to rule on: no trade whatever the ruling."""
    no_trade = TransactionProposal(chosen=Side.NO_TRADE, side=Side.NO_TRADE)
    memo = await _rule(monkeypatch, ["approve", "halve", "approve", "halve", "reject"], no_trade)

    assert memo.verdict == Verdict.HOLD and memo.ruling is None


@pytest.mark.anyio
async def test_the_memo_shows_the_proposal_and_the_api_carries_it(monkeypatch):
    memo = await _rule(monkeypatch, ["halve"] * 5)

    markdown = _format_memo_markdown(memo)
    assert (
        "\n".join(
            [
                "## Proposal",
                "",
                "**Trader's side:** buy",
                "**Manager's ruling:** halve (samples: halve, halve, halve, halve, halve)",
                "**After the ruling:** buy",
                "**Size:** 10.00% of the portfolio proposed; 5.00% after the ruling",
                "**Entry:** 439.91 (the last close)",
                "**Stop-loss:** 408.05",
                "**Horizon:** 3 months",
                "",
                "Trader's reasons: Margins hold [C:margin-hold].",
            ]
        )
        in markdown
    )
    assert '"final_proposal": {' in markdown  # the raw JSON in the vault file

    response = TradingAnalysisResponse(
        ticker="ACN", thread_id="t", status="completed", decision_memo=memo
    ).model_dump(mode="json")
    assert response["decision_memo"]["final_proposal"]["size"] == 0.05
    assert response["decision_memo"]["ruling"] == "halve"


@pytest.mark.anyio
async def test_a_full_graph_run_goes_from_analysts_to_a_memo_with_a_proposal(monkeypatch):
    """Prices stubbed at the vendor: every bar spans 99-101 around a close of
    100, so ATR(14) is 2.00, the stop 96.00 (4% down), and the size 25% capped
    at 10%. The Risk Judge approves 5 times."""
    as_of = date(2026, 8, 19)

    class _Prices:
        def __init__(self, ticker):
            pass

        def history(self, start=None, end=None, interval=None):
            idx = pd.date_range(as_of - timedelta(days=400), as_of, freq="D")
            bars = {"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.0, "Volume": 1e6}
            return pd.DataFrame(bars, index=idx)

    async def interpret(ticker, indicators, run_id=None):
        return "stub interpretation, no numbers.", [], [], None, None

    monkeypatch.setattr(pdp.yf, "Ticker", _Prices)
    monkeypatch.setattr(nodes, "interpret_indicators", interpret)
    monkeypatch.setattr(nodes, "save_technical_report", lambda report, cost_usd=None: None)
    _stub_fundamentals(monkeypatch)
    _stub_debate(monkeypatch)
    stub_research_manager(monkeypatch)
    stub_trader(monkeypatch, Side.BUY)
    judge = _FakeClient([_judge("approve") | {"reasoning": "Approve [RF0001] [C:c0]."}] * 5)
    monkeypatch.setattr(synthesis_port, "get_client", lambda *a, **k: judge)
    monkeypatch.setattr(nodes, "get_client", lambda *a, **k: judge)

    graph = build_trading_graph(InMemorySaver(), analysts=["fundamentals", "technical"])
    config: RunnableConfig = {"configurable": {"thread_id": f"ruling-{uuid.uuid4()}"}}
    result = await graph.ainvoke({"ticker": "ACN", "as_of_date": as_of}, config=config)

    memo = result["decision_memo"]
    assert memo.verdict == Verdict.BUY and memo.ruling is Ruling.APPROVE
    assert memo.final_proposal is not None
    assert memo.final_proposal.size == 0.10
    assert memo.final_proposal.stop == pytest.approx(96.0)
    assert len(judge.messages.calls) == 5
