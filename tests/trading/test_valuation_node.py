"""Step 1.7: the valuation report as a pipeline analyst.

The node, its place in the graph, its section of the evidence pack, the
debaters' citation of it, and its gaps reaching the decision memo.
"""

import asyncio
from datetime import date

import httpx
import pytest

import app.trading.application.nodes as nodes
from app.trading.domain.debate import DebateClaim
from app.trading.domain.errors import VendorError
from app.trading.domain.risk import RiskFactor
from app.trading.domain.valuation import build_valuation_report
from app.trading.infrastructure.evidence import build_evidence_pack, report_texts
from app.trading.infrastructure.graph import ALL_ANALYSTS, build_trading_graph
from tests.trading.states import partial_state

AS_OF = date(2026, 12, 11)
REPORT = build_valuation_report("ACN", AS_OF, [], price=None, shares=None, year_prices={})


@pytest.fixture
def _user_agent(monkeypatch):
    monkeypatch.setenv("EDGAR_USER_AGENT", "test")


def _patch_port(monkeypatch, outcome):
    calls = []

    async def fake(ticker, as_of, user_agent):
        calls.append((ticker, as_of, user_agent))
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(nodes, "get_valuation_report", fake)
    return calls


def test_node_puts_the_report_in_state_and_spends_nothing(monkeypatch, _user_agent):
    calls = _patch_port(monkeypatch, REPORT)

    update = asyncio.run(nodes.valuation_node(partial_state(ticker="ACN", as_of_date=AS_OF)))

    assert update == {"valuation_report": REPORT}
    assert calls == [("ACN", AS_OF, "test")]


@pytest.mark.parametrize(
    "error",
    [
        VendorError("No price data for ACN from yfinance before 2026-12-11"),
        httpx.ConnectError("SEC unreachable"),
    ],
)
def test_a_vendor_failure_degrades_to_an_analyst_failure(monkeypatch, _user_agent, error):
    _patch_port(monkeypatch, error)

    update = asyncio.run(nodes.valuation_node(partial_state(ticker="ACN", as_of_date=AS_OF)))

    assert update == {"analyst_failures": [f"valuation: {error}"]}


def test_valuation_runs_after_technical_and_before_news():
    assert ALL_ANALYSTS == ("fundamentals", "technical", "valuation", "insider", "news")


def test_valuation_can_be_selected_on_its_own():
    nodes_in_graph = build_trading_graph(None, analysts=["valuation"]).get_graph().nodes

    assert "valuation" in nodes_in_graph and "technical" not in nodes_in_graph


def test_the_pack_carries_the_valuation_section_between_technical_and_news():
    pack = build_evidence_pack(partial_state(ticker="ACN", valuation_report=REPORT))

    assert (
        pack.index("TECHNICAL:")
        < pack.index("VALUATION: ACN as of 2026-12-11")
        < pack.index("NEWS:")
    )


def test_a_missing_valuation_report_is_stated_not_omitted():
    assert report_texts(partial_state(ticker="ACN"))["valuation"].startswith("VALUATION: NOT RUN")


def test_debaters_and_risk_personas_can_cite_the_valuation_report():
    claim = DebateClaim(
        claim_id="pe",
        text="P/E is below its median.",
        evidence_ref="valuation",
        evidence_quote="P/E: 17.6x | 31.3x | CHEAP",
    )
    factor = RiskFactor(
        factor_id="unassigned",
        text="Multiple compression.",
        trigger="P/E above 31.3x",
        horizon="quarters",
        evidence_ref="valuation",
        evidence_quote="P/E: 17.6x",
    )

    assert (claim.evidence_ref, factor.evidence_ref) == ("valuation", "valuation")


def test_the_reports_gaps_become_memo_data_gaps():
    gaps = nodes._valuation_caveats(partial_state(valuation_report=REPORT))

    assert gaps[0] == "valuation: no US-GAAP 10-K filed on or before as_of"


def test_no_report_no_valuation_caveats():
    assert nodes._valuation_caveats(partial_state()) == []


class _Stop(Exception):
    pass


def test_the_synthesizer_passes_the_valuation_gaps_to_synthesis(monkeypatch):
    seen = {}

    async def capture(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        seen["base_gaps"] = base_gaps
        raise _Stop

    monkeypatch.setattr(nodes, "run_synthesis", capture)

    with pytest.raises(_Stop):
        asyncio.run(
            nodes.synthesizer_node(
                partial_state(ticker="ACN", as_of_date=AS_OF, valuation_report=REPORT)
            )
        )

    assert "valuation: no US-GAAP 10-K filed on or before as_of" in seen["base_gaps"]
