"""Step 2.7: the insider report as a pipeline analyst (decision D16).

The node, its place in the graph, its section of the evidence pack, the
debaters' and risk personas' citation of it, and its gaps reaching the memo.
"""

import asyncio
from datetime import date
from pathlib import Path

import httpx
import pytest

import app.trading.application.nodes as nodes
from app.trading.domain.debate import DebateClaim
from app.trading.domain.errors import VendorError
from app.trading.domain.insider import Form4Filing, build_insider_report
from app.trading.domain.risk import RiskFactor
from app.trading.infrastructure.evidence import build_evidence_pack, report_texts
from app.trading.infrastructure.form4_port import parse_form4
from app.trading.infrastructure.graph import ALL_ANALYSTS, build_trading_graph
from tests.trading.states import partial_state

AS_OF = date(2025, 12, 12)
SMITH = Form4Filing("0000789019-25-000120", AS_OF, "xslF345X06/form4.xml")
ROWS = parse_form4(
    (Path(__file__).parent / "fixtures" / "form4" / "broker-initiated-buy.xml").read_text(), SMITH
)
REPORT = build_insider_report("MSFT", AS_OF, ROWS, amendments_skipped=1)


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

    monkeypatch.setattr(nodes, "get_insider_report", fake)
    return calls


def test_node_puts_the_report_in_state_and_spends_nothing(monkeypatch, _user_agent):
    calls = _patch_port(monkeypatch, REPORT)

    update = asyncio.run(nodes.insider_node(partial_state(ticker="MSFT", as_of_date=AS_OF)))

    assert update == {"insider_report": REPORT}
    assert calls == [("MSFT", AS_OF, "test")]


def test_node_refuses_to_run_without_an_analysis_date(monkeypatch, _user_agent):
    _patch_port(monkeypatch, REPORT)

    with pytest.raises(ValueError, match="lookahead"):
        asyncio.run(nodes.insider_node(partial_state(ticker="MSFT")))


@pytest.mark.parametrize(
    "error",
    [VendorError("Ticker MSFT not in SEC's ticker map"), httpx.ConnectError("SEC unreachable")],
)
def test_an_sec_failure_degrades_to_an_analyst_failure(monkeypatch, _user_agent, error):
    _patch_port(monkeypatch, error)

    update = asyncio.run(nodes.insider_node(partial_state(ticker="MSFT", as_of_date=AS_OF)))

    assert update == {"analyst_failures": [f"insider: {error}"]}


def test_insider_runs_after_valuation_and_before_news():
    assert ALL_ANALYSTS == ("fundamentals", "technical", "valuation", "insider", "news")


def test_insider_can_be_selected_on_its_own():
    nodes_in_graph = build_trading_graph(None, analysts=["insider"]).get_graph().nodes

    assert "insider" in nodes_in_graph and "valuation" not in nodes_in_graph


def test_the_pack_carries_the_insider_section_between_valuation_and_news():
    pack = build_evidence_pack(partial_state(ticker="MSFT", insider_report=REPORT))

    assert (
        pack.index("VALUATION:")
        < pack.index("INSIDER: MSFT as of 2025-12-12")
        < pack.index("NEWS:")
    )
    assert "broker initiated without the reporting person's direction" in pack


def test_a_missing_insider_report_is_stated_not_omitted():
    assert report_texts(partial_state(ticker="MSFT"))["insider"].startswith("INSIDER: NOT RUN")


def test_debaters_and_risk_personas_can_cite_the_insider_report():
    claim = DebateClaim(
        claim_id="smith-buy",
        text="The only buy was made by a broker without the insider's direction.",
        evidence_ref="insider",
        evidence_quote="This acquisition was broker initiated without the reporting person's direction",
    )
    factor = RiskFactor(
        factor_id="unassigned",
        text="Insiders keep selling.",
        trigger="a discretionary sell by the CEO",
        horizon="quarters",
        evidence_ref="insider",
        evidence_quote="discretionary sell",
    )

    assert (claim.evidence_ref, factor.evidence_ref) == ("insider", "insider")


def test_the_reports_gaps_become_memo_data_gaps():
    gaps = nodes._insider_caveats(partial_state(insider_report=REPORT))

    assert gaps == [
        "insider: 2 trade(s) to check by hand: filed over 2 business days after the trade or mention Section 16(b); "
        "marked on their lines",
        "insider: 1 amended Form 4 filing(s) (4/A) not read",
    ]


def test_no_report_no_insider_caveats():
    assert nodes._insider_caveats(partial_state()) == []


class _Stop(Exception):
    pass


def test_the_synthesizer_passes_the_insider_gaps_to_synthesis(monkeypatch):
    seen = {}

    async def capture(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        seen["base_gaps"] = base_gaps
        raise _Stop

    monkeypatch.setattr(nodes, "run_synthesis", capture)

    with pytest.raises(_Stop):
        asyncio.run(
            nodes.synthesizer_node(
                partial_state(ticker="MSFT", as_of_date=AS_OF, insider_report=REPORT)
            )
        )

    assert "insider: 1 amended Form 4 filing(s) (4/A) not read" in seen["base_gaps"]
