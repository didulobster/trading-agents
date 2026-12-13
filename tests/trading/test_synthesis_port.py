"""Synthesis port tests — Research Manager + Risk Judge, the two-call split
(Phase 6 gap closure). Phase 6 exit criteria 4 and 5 (reference integrity,
fabrication guard) still apply, now to each call independently, plus the
new override/affirm bookkeeping between them.

Mocked LLM throughout, same fake-client pattern as test_debate_port.py and
test_risk_port.py — no network, no cost.
"""

from __future__ import annotations

from datetime import date

import pytest

import app.trading.infrastructure.synthesis_port as port
from app.trading.domain.debate import (
    DebateClaim,
    DebateTurn,
    DebateTurnPayload,
    canonical_claims,
)
from app.trading.domain.decision_memo import (
    EvidenceQuality,
    Verdict,
)
from app.trading.domain.fundamentals_report import FundamentalsReport
from app.trading.domain.proposal import Side, TransactionProposal
from app.trading.domain.risk import RiskLedgerEntry
from tests.trading.stubs import schema_types


class _Block:
    type = "tool_use"

    def __init__(self, payload: dict):
        self.input = payload
        self.id = "toolu_stub"


class _Usage:
    def __init__(self):
        self.input_tokens = 1000
        self.output_tokens = 200
        self.cache_creation_input_tokens = 0
        self.cache_read_input_tokens = 0


class _Response:
    def __init__(self, payload: dict | None):
        self.content = [] if payload is None else [_Block(payload)]
        self.usage = _Usage()
        self.stop_reason = "tool_use" if payload is not None else "end_turn"


class _FakeMessages:
    def __init__(self, payloads: list[dict | None]):
        self._payloads = list(payloads)
        self.calls: list[dict] = []

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return _Response(self._payloads.pop(0))


class _FakeClient:
    """One client, one shared payload queue — mirrors how `run_synthesis`
    actually uses a single client across both the Research Manager and the
    Risk Judge calls, so tests can supply payloads in call order."""

    def __init__(self, payloads: list[dict | None]):
        self.messages = _FakeMessages(payloads)


NO_TRADE = TransactionProposal(chosen=Side.NO_TRADE, side=Side.NO_TRADE, reasons="r")


def _research_payload(**overrides) -> dict:
    base = {
        "bull_case": "Margins are stable [C:margin-hold].",
        "bear_case": "Growth is slowing [C:margin-hold].",
        "thesis": "The bull case rests on stable margins [C:margin-hold], on balance a hold.",
    }
    base.update(overrides)
    return base


def _risk_payload(**overrides) -> dict:
    base = {
        "risk_narrative": "Customer concentration is the key risk [RF00].",
        "reasoning": "Affirming the Research Manager's hold [RF00] [C:margin-hold].",
        "watch_items": ["Watch for a break below the trigger level [RF00]."],
        "ruling": "approve",
    }
    base.update(overrides)
    return base


def _debate_turns() -> list[DebateTurn]:
    return [
        DebateTurn(
            turn_index=0,
            round_num=1,
            side="bull",
            payload=DebateTurnPayload(
                stance="hold",
                argument="a",
                claims=[
                    DebateClaim(
                        claim_id="margin-hold",
                        text="Operating margin is stable.",
                        evidence_ref="fundamentals",
                        evidence_quote="operating margin of 34.1%",
                    )
                ],
            ),
        )
    ]


def _ledger() -> list[RiskLedgerEntry]:
    return [
        RiskLedgerEntry(
            factor_id="RF00",
            text="Customer concentration risk.",
            trigger="top customer exceeds 25% of revenue",
            horizon="quarters",
            evidence_ref="none",
            evidence_quote="",
            proposed_by="neutral",
            scores={"aggressive": (4, 3), "conservative": (2, 3)},
            severity_spread=2,
            likelihood_spread=0,
            contested=True,
            missing_scores=["neutral"],
        )
    ]


def _state(**extra) -> dict:
    state = {
        "ticker": "ACN",
        "as_of_date": date(2026, 8, 19),
        "fundamentals_report": FundamentalsReport(
            ticker="ACN",
            summary="Revenue grew to 64.9 billion with an operating margin of 34.1%.",
            input_tokens=0,
            cache_write_tokens=0,
            cache_read_tokens=0,
            output_tokens=0,
            generated_at=date(2026, 8, 19),
        ),
        "debate_turns": _debate_turns(),
        "risk_turns": [],
        "proposal": NO_TRADE,
    }
    state.update(extra)
    return state


@pytest.fixture(autouse=True)
def _no_cost_log(monkeypatch):
    monkeypatch.setattr(port, "log_cost", lambda *a, **k: 0.02)


async def _research_then_synthesis(state, client, temperature=None):
    """The production order (D26): the Research Manager's node runs once and
    puts its output in state; synthesis reads it from there."""
    research, _, gaps, _ = await port.run_research_manager(
        state,
        claims=canonical_claims(state["debate_turns"]),
        client=client,
        temperature=temperature,
    )
    return await port.run_synthesis(
        {**state, "research": research, "research_gaps": gaps},
        ledger=_ledger(),
        base_gaps=["a base gap"],
        base_evidence=["a base evidence line"],
        as_of=state["as_of_date"],
        client=client,
        risk_temperature=temperature,
    )


def _run(payloads, **state_extra):
    """payloads are consumed in call order: research (+ retries), then risk
    judge (+ retries)."""
    client = _FakeClient(payloads)
    return _research_then_synthesis(_state(**state_extra), client), client


# ---------------------------------------------------------------------------
# Pure functions: extract_refs / resolve_refs
# ---------------------------------------------------------------------------


def test_extract_refs_finds_both_reference_forms():
    refs = port.extract_refs("cites [C:margin-hold]", "and [RF00]")
    assert "margin-hold" in refs
    assert "RF00" in refs


def test_resolve_refs_is_empty_when_every_citation_is_real():
    claims = {c.claim_id: c for t in _debate_turns() for c in t.payload.claims}
    ledger_by_id = {e.factor_id: e for e in _ledger()}
    texts = ["cites [C:margin-hold] and [RF00]"]
    assert port.resolve_refs(texts, claims, ledger_by_id) == []


def test_resolve_refs_names_the_unresolved_id():
    claims = {c.claim_id: c for t in _debate_turns() for c in t.payload.claims}
    ledger_by_id = {e.factor_id: e for e in _ledger()}
    texts = ["a latent risk exists [RF99]"]
    assert port.resolve_refs(texts, claims, ledger_by_id) == ["RF99"]


# The three below use HEX factor ids on purpose. `_content_id` (risk_port)
# mints `RF` + a 4-char SHA-1 prefix in uppercase hex, so a real slate looks
# like RF487E/RFC50B/RF6ECA — while every other fixture in this file (and in
# test_risk_ledger/test_risk_port) still says RF00, the shape ids had before
# the 2026-08-26 content-hash change. That gap is exactly how `RF\d+` in
# _REF_PATTERN survived: the suite only ever fed it the ~15% of the id space
# that happens to be all digits. Live NFLX memo, 2026-08-26: five factors
# cited, four hex, and one rendered.


def _hex_ledger():
    """A ledger whose ids are shaped the way `_content_id` really makes them."""
    return [_ledger()[0].model_copy(update={"factor_id": "RF487E"})]


def test_extract_refs_finds_a_hex_factor_id():
    refs = port.extract_refs("structural downtrend intact [RFC50B]")
    assert refs == ["RFC50B"]


def test_resolve_refs_flags_an_unresolved_hex_factor_id():
    ledger_by_id = {e.factor_id: e for e in _hex_ledger()}
    texts = ["cites a real one [RF487E] and an invented one [RFDEAD]"]
    assert port.resolve_refs(texts, {}, ledger_by_id) == ["RFDEAD"]


def test_render_evidence_includes_a_hex_id_factor():
    ledger_by_id = {e.factor_id: e for e in _hex_ledger()}
    lines = port._render_evidence(["the decisive risk is [RF487E]"], {}, ledger_by_id)
    assert len(lines) == 1
    assert lines[0].startswith("[RF487E]")


# ---------------------------------------------------------------------------
# Criterion 4 — reference integrity, through run_synthesis end to end.
# Each unresolved-reference case below supplies research payloads that
# validate cleanly (so only the field under test varies) to isolate which
# call's guard fires.
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_an_injected_unresolvable_reference_in_the_risk_judge_raises_not_drops():
    bad_risk = _risk_payload(risk_narrative="A latent risk exists [RF99].")
    coro, client = _run([_research_payload(), bad_risk, bad_risk])

    with pytest.raises(port.SynthesisReferenceError, match="RF99"):
        await coro

    # 1 research call + 2 risk judge attempts (initial + one correction retry)
    assert len(client.messages.calls) == 3


@pytest.mark.anyio
async def test_an_injected_unresolvable_reference_in_the_research_manager_raises_not_drops():
    bad_research = _research_payload(thesis="Cites a nonexistent claim [C:does-not-exist].")
    coro, client = _run([bad_research, bad_research])

    with pytest.raises(port.SynthesisReferenceError, match="does-not-exist"):
        await coro

    assert len(client.messages.calls) == 2  # research only — risk judge never runs


@pytest.mark.anyio
async def test_a_corrected_reference_on_retry_succeeds():
    bad_risk = _risk_payload(risk_narrative="A latent risk exists [RF99].")
    coro, _ = _run([_research_payload(), bad_risk, _risk_payload()])

    memo = await coro

    assert memo.verdict == Verdict.HOLD
    assert any("RF00" in e or "Customer concentration" in e for e in memo.evidence)


@pytest.mark.anyio
async def test_the_risk_judge_may_cite_a_debate_claim_too():
    """RiskJudgePayload.reasoning may cite [C:id] as well as [RFnn] — the
    Risk Judge sees the debate, not just the ledger."""
    coro, _ = _run(
        [
            _research_payload(),
            _risk_payload(reasoning="Affirming based on [C:margin-hold] and [RF00]."),
        ]
    )

    memo = await coro

    assert any("margin-hold" in e or "Operating margin" in e for e in memo.evidence)


# ---------------------------------------------------------------------------
# Criterion 5 — fabrication guard, per role
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_an_unbacked_number_in_the_research_thesis_blocks_the_run():
    bait = _research_payload(thesis="Revenue could reach $9,999 million [C:margin-hold].")
    coro, _ = _run([bait])

    with pytest.raises(port.SynthesisFabricationError, match="9999|9,999"):
        await coro


@pytest.mark.anyio
async def test_an_unbacked_number_in_risk_judge_reasoning_blocks_the_run():
    bait = _risk_payload(reasoning="Losses could hit $12,345 thousand [RF00].")
    coro, _ = _run([_research_payload(), bait])

    with pytest.raises(port.SynthesisFabricationError):
        await coro


@pytest.mark.anyio
async def test_a_blocked_research_manager_call_still_logs_its_cost(monkeypatch):
    """log_cost must run before the fabrication guard's raise: the guard
    fires only after the LLM call already spent real tokens, and logging
    after the raise meant a blocked call's spend never reached
    cost-log.jsonl (trading-agent-known-gaps.md, FIG, 2026-08-26)."""
    logged = []
    monkeypatch.setattr(port, "log_cost", lambda *a, **k: logged.append(a[:2]) or 0.02)

    bait = _research_payload(thesis="Revenue could reach $9,999 million [C:margin-hold].")
    coro, _ = _run([bait])

    with pytest.raises(port.SynthesisFabricationError):
        await coro

    assert ("ACN", "trading-research-manager") in logged


@pytest.mark.anyio
async def test_a_blocked_risk_judge_call_still_logs_its_cost(monkeypatch):
    logged = []
    monkeypatch.setattr(port, "log_cost", lambda *a, **k: logged.append(a[:2]) or 0.02)

    bait = _risk_payload(reasoning="Losses could hit $12,345 thousand [RF00].")
    coro, _ = _run([_research_payload(), bait])

    with pytest.raises(port.SynthesisFabricationError):
        await coro

    assert ("ACN", "trading-research-manager") in logged  # the earlier, clean call
    assert ("ACN", "trading-risk-judge") in logged  # the blocked call itself


@pytest.mark.anyio
async def test_an_unbacked_number_in_bull_case_is_a_gap_not_a_block():
    bait = _research_payload(bull_case="Upside could reach $7,777 million [C:margin-hold].")
    coro, _ = _run([bait, _risk_payload()])

    memo = await coro

    assert any("7777" in g or "7,777" in g for g in memo.data_gaps)


@pytest.mark.anyio
async def test_an_unbacked_number_in_watch_items_is_a_gap_not_a_block():
    bait = _risk_payload(watch_items=["A move past $8,888 would change this [RF00]."])
    coro, _ = _run([_research_payload(), bait])

    memo = await coro

    assert any("8888" in g or "8,888" in g for g in memo.data_gaps)


@pytest.mark.anyio
async def test_a_faithfully_cited_number_from_the_pack_is_not_flagged():
    clean_research = _research_payload(thesis="Margins hold at 34.1 [C:margin-hold].")
    clean_risk = _risk_payload(reasoning="Affirming at 34.1 margin [C:margin-hold] [RF00].")
    coro, _ = _run([clean_research, clean_risk])

    memo = await coro

    assert not any("34.1" in g for g in memo.data_gaps)


# ---------------------------------------------------------------------------
# The Research Manager issues no verdict — removed 2026-08-26 (code review):
# it was shown to the Judge as prior context and measured live (ASML) to
# flip-flop sell/hold/sell across production-temperature samples of the
# SAME fixed debate, a pure noise source with nothing downstream requiring
# it. The Risk Judge's `verdict` is now the pipeline's only verdict.
# ---------------------------------------------------------------------------


BUY = TransactionProposal(
    chosen=Side.BUY, side=Side.BUY, size=0.1, entry=439.91, stop=408.05, horizon_months=3
)
SELL = TransactionProposal(chosen=Side.SELL, side=Side.SELL)


@pytest.mark.parametrize(
    "proposal, ruling, verdict, size",
    [
        (BUY, "approve", Verdict.BUY, 0.1),
        (BUY, "halve", Verdict.BUY, 0.05),
        (BUY, "reject", Verdict.HOLD, None),
        (SELL, "approve", Verdict.SELL, None),
        (SELL, "halve", Verdict.SELL, None),
        (SELL, "reject", Verdict.HOLD, None),
        (NO_TRADE, "approve", Verdict.HOLD, None),
        (NO_TRADE, "halve", Verdict.HOLD, None),
    ],
)
@pytest.mark.anyio
async def test_the_verdict_is_the_side_left_after_the_ruling(proposal, ruling, verdict, size):
    """D38: Python applies the manager's ruling to the trader's proposal, and
    the memo's verdict is the side that is left."""
    coro, _ = _run([_research_payload(), _risk_payload(ruling=ruling)], proposal=proposal)

    memo = await coro

    assert memo.verdict == verdict
    assert (memo.proposal, memo.ruling) == (proposal, ruling)
    assert memo.final_proposal is not None and memo.final_proposal.size == size


def test_the_risk_judge_tool_schema_offers_only_approve_halve_and_reject():
    """D32: the manager rules from a closed list and writes no size. Read off
    the schema `_risk_judge_tool()` actually sends, not the Python type. No
    verdict field either: UNRESOLVED stays a Python aggregate (D33)."""
    schema = port._risk_judge_tool()["input_schema"]

    assert schema["properties"]["ruling"]["enum"] == ["approve", "halve", "reject"]
    assert "verdict" not in schema["properties"]
    assert schema_types(schema) <= {"object", "string", "array"}


@pytest.mark.anyio
async def test_the_manager_is_shown_the_proposal_first():
    coro, client = _run([_research_payload(), _risk_payload()], proposal=BUY)
    await coro

    system = "\n".join(b["text"] for b in client.messages.calls[1]["system"])
    pack = client.messages.calls[1]["system"][1]["text"]
    assert pack.startswith("TRADER'S PROPOSAL (computed in code from the trader's chosen side):")
    assert "Stop-loss: 408.05" in pack
    assert "`ruling` is approve, halve or reject" in system


@pytest.mark.anyio
async def test_research_manager_never_sees_the_risk_ledger():
    """build_research_pack must not leak [RFnn] ids into what the Research
    Manager is shown — it's a structural guarantee (the pack function simply
    never calls _render_ledger), asserted here against the actual system
    prompt content sent on the first call."""
    coro, client = _run([_research_payload(), _risk_payload()])
    await coro

    research_call = client.messages.calls[0]
    system_text = "\n".join(b["text"] for b in research_call["system"])
    assert "RISK LEDGER" not in system_text


@pytest.mark.anyio
async def test_risk_judge_is_shown_the_research_managers_output():
    coro, client = _run([_research_payload(), _risk_payload()])
    await coro

    risk_judge_call = client.messages.calls[1]
    system_text = "\n".join(b["text"] for b in risk_judge_call["system"])
    assert "RESEARCH MANAGER'S SYNTHESIS" in system_text
    assert _research_payload()["thesis"] in system_text
    assert "Preliminary verdict" not in system_text  # the field no longer exists


# ---------------------------------------------------------------------------
# Happy path — memo assembly
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_happy_path_assembles_a_complete_memo():
    coro, _ = _run([_research_payload(), _risk_payload()])
    memo = await coro

    assert memo.ticker == "ACN"
    assert memo.verdict == Verdict.HOLD
    assert memo.data_as_of_date == date(2026, 8, 19)
    assert "a base gap" in memo.data_gaps
    assert "a base evidence line" in memo.evidence
    assert 0.0 <= memo.evidence_quality.score <= 1.0
    assert memo.watch_items == _risk_payload()["watch_items"]
    assert memo.bull_case == _research_payload()["bull_case"]
    assert memo.research_thesis == _research_payload()["thesis"]


# ---------------------------------------------------------------------------
# Post-hoc memo verification (Phase 7) — verify_decision_memo re-checks the
# FULLY ASSEMBLED memo, independent of the per-call guards above that only
# ever see one call's own payload fields. Same containment methodology
# (_numeric_guard/evidence.unbacked_figures), not a second implementation.
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_clean_assembled_memo_passes_post_hoc_verification():
    coro, _ = _run([_research_payload(), _risk_payload()])
    memo = await coro

    result = port.verify_decision_memo(memo, _state(), _ledger(), _debate_turns())

    assert result.passed
    assert result.unbacked_numbers == []
    assert result.unresolved_references == []


@pytest.mark.anyio
async def test_a_number_spliced_into_the_assembled_memo_fails_verification():
    """The per-call guards already passed on the way to `memo` — this
    proves the post-hoc check catches a fabrication introduced AFTER
    generation (e.g. by assembly or rendering), not just re-deriving what
    the guard already knew."""
    coro, _ = _run([_research_payload(), _risk_payload()])
    memo = await coro
    corrupted = memo.model_copy(
        update={"reasoning": memo.reasoning + " Margin could reach 91.4 next year."}
    )

    result = port.verify_decision_memo(corrupted, _state(), _ledger(), _debate_turns())

    assert not result.passed
    assert "91.4" in result.unbacked_numbers


# ---------------------------------------------------------------------------
# Corpus tiering (2026-08-27). `_numeric_corpus` used to merge the analyst
# reports with the debate's own claims and the risk ledger, so a figure the
# DEBATE invented was already "somewhere upstream" by the time the memo
# cited it -- which is the whole of what exact containment tests. The
# post-hoc check now runs twice, against grounded-only and against
# grounded+derived, and the difference is the finding.
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_figure_only_the_debate_states_is_reported_as_debate_originated():
    """The number has an antecedent (the debate said it), so it is NOT
    unbacked -- but no analyst report contains it, so its only source is a
    model. That distinction is invisible against a merged corpus."""
    coro, _ = _run([_research_payload(), _risk_payload()])
    memo = await coro
    turns = _debate_turns()
    invented = turns[0].model_copy(deep=True)
    invented.payload.claims[0].text += " Financing could reach 88.6 billion."
    corrupted = memo.model_copy(
        update={"reasoning": memo.reasoning + " Financing could reach 88.6 billion."}
    )

    result = port.verify_decision_memo(
        corrupted,
        _state(debate_turns=[invented, *turns[1:]]),
        _ledger(),
        [invented, *turns[1:]],
    )

    assert "88.6" in result.debate_originated_numbers
    assert "88.6" not in result.unbacked_numbers


@pytest.mark.anyio
async def test_debate_originated_numbers_do_not_gate():
    """Reported, never blocking. A memo that states any growth rate carries
    derived figures the reports do not contain verbatim; gating on those
    would fail nearly every real memo. Live check, three Phase 9 memos: the
    only debate-originated figures were AVGO's 78% (63,887/35,819-1) and
    5.4 (7,570-2,185), both sound derivations from grounded endpoints."""
    coro, _ = _run([_research_payload(), _risk_payload()])
    memo = await coro
    turns = _debate_turns()
    invented = turns[0].model_copy(deep=True)
    invented.payload.claims[0].text += " Growth of 88.6 percent."
    corrupted = memo.model_copy(update={"reasoning": memo.reasoning + " Growth of 88.6 percent."})

    result = port.verify_decision_memo(
        corrupted,
        _state(debate_turns=[invented, *turns[1:]]),
        _ledger(),
        [invented, *turns[1:]],
    )

    assert result.debate_originated_numbers
    assert result.passed


@pytest.mark.anyio
async def test_a_figure_the_analyst_report_states_is_neither_flag():
    coro, _ = _run([_research_payload(), _risk_payload()])
    memo = await coro
    # 34.1% is in the fundamentals summary -- see _state().
    corrupted = memo.model_copy(
        update={"reasoning": memo.reasoning + " Operating margin stands at 34.1%."}
    )

    result = port.verify_decision_memo(corrupted, _state(), _ledger(), _debate_turns())

    assert "34.1" not in result.unbacked_numbers
    assert "34.1" not in result.debate_originated_numbers


@pytest.mark.anyio
async def test_an_unresolvable_reference_spliced_into_the_assembled_memo_fails_verification():
    coro, _ = _run([_research_payload(), _risk_payload()])
    memo = await coro
    corrupted = memo.model_copy(
        update={"reasoning": memo.reasoning + " A latent risk exists [RF99]."}
    )

    result = port.verify_decision_memo(corrupted, _state(), _ledger(), _debate_turns())

    assert not result.passed
    assert result.unresolved_references == ["RF99"]


def test_verification_works_standalone_not_only_after_run_synthesis():
    """Constructs a DecisionMemo directly, never through run_synthesis —
    proves the check is a real, independent re-derivation over whatever
    memo it's handed, not something that only works because it's reusing a
    flag the generation path already computed."""
    from app.trading.domain.decision_memo import DecisionMemo

    memo = DecisionMemo(
        ticker="ACN",
        bull_case="clean",
        bear_case="clean",
        research_thesis="clean",
        risk_debate_summary="clean",
        technical_signal="clean",
        reasoning="Fabricated growth of 63.2%.",
        watch_items=[],
        verdict=Verdict.HOLD,
        evidence_quality=EvidenceQuality(
            score=0.5, analyst_coverage=1.0, panel_dispersion=0.0, guard_flags=0
        ),
        data_as_of_date=date(2026, 8, 19),
        data_gaps=[],
        assumptions=[],
        evidence=[],
    )

    result = port.verify_decision_memo(memo, _state(), _ledger(), _debate_turns())

    assert not result.passed
    assert "63.2" in result.unbacked_numbers or "63.2%" in result.unbacked_numbers


def test_memo_verification_error_is_not_caught_by_the_per_call_guard_exceptions():
    """MemoVerificationError signals a different, more serious failure
    class than SynthesisFabricationError/SynthesisReferenceError (an
    assembly-step bug vs. an ordinary bad call) — it must not be an
    instance of either, or a caller's `except SynthesisFabricationError`
    (e.g. synthesizer_node's per-trial drop-and-continue) would silently
    swallow it as if it were just another droppable trial failure."""
    assert not issubclass(port.MemoVerificationError, port.SynthesisFabricationError)
    assert not issubclass(port.MemoVerificationError, port.SynthesisReferenceError)

    err = port.MemoVerificationError("assembled memo failed verification")
    with pytest.raises(port.MemoVerificationError):
        try:
            raise err
        except (port.SynthesisFabricationError, port.SynthesisReferenceError):
            pytest.fail("MemoVerificationError was caught by the per-call guard except clause")


def test_an_unbacked_number_confined_to_watch_items_passes_verification():
    """Live regression (ASML, 2026-08-26): watch_items is a GAP-ONLY field
    at generation time (run_risk_judge flags an unbacked watch_items number
    into data_gaps rather than blocking on it — same test file, watch_items
    test above), so the assembled memo is legitimately allowed to carry one.
    The first version of verify_decision_memo scanned watch_items as if it
    were load-bearing and raised MemoVerificationError on exactly this case
    — a stricter standard than generation time itself applies, which is the
    assembly-step bug this function exists to catch, not a fabrication."""
    from app.trading.domain.decision_memo import DecisionMemo

    memo = DecisionMemo(
        ticker="ACN",
        bull_case="clean",
        bear_case="clean",
        research_thesis="clean",
        risk_debate_summary="clean",
        technical_signal="clean",
        reasoning="clean",
        watch_items=["Volume surge above 0.80x of 20-day average would change this."],
        verdict=Verdict.HOLD,
        evidence_quality=EvidenceQuality(
            score=0.5, analyst_coverage=1.0, panel_dispersion=0.0, guard_flags=0
        ),
        data_as_of_date=date(2026, 8, 19),
        data_gaps=[
            "1 number(s) in the Risk Judge's watch items did not appear "
            "in any source and may be fabricated: 0.80"
        ],
        assumptions=[],
        evidence=[],
    )

    result = port.verify_decision_memo(memo, _state(), _ledger(), _debate_turns())

    assert result.passed


def test_an_unbacked_number_confined_to_bull_or_bear_case_passes_verification():
    """Same principle as the watch_items case above, for the Research
    Manager's own gap-only fields (bull_case/bear_case) — see
    test_an_unbacked_number_in_bull_case_is_a_gap_not_a_block."""
    from app.trading.domain.decision_memo import DecisionMemo

    memo = DecisionMemo(
        ticker="ACN",
        bull_case="Upside could reach $7,777 million.",
        bear_case="clean",
        research_thesis="clean",
        risk_debate_summary="clean",
        technical_signal="clean",
        reasoning="clean",
        watch_items=[],
        verdict=Verdict.HOLD,
        evidence_quality=EvidenceQuality(
            score=0.5, analyst_coverage=1.0, panel_dispersion=0.0, guard_flags=0
        ),
        data_as_of_date=date(2026, 8, 19),
        data_gaps=["number 7777 did not appear in any source and may be fabricated"],
        assumptions=[],
        evidence=[],
    )

    result = port.verify_decision_memo(memo, _state(), _ledger(), _debate_turns())

    assert result.passed


def test_verification_does_not_scan_data_gaps_or_evidence():
    """data_gaps deliberately quotes already-flagged unbacked numbers (that
    IS why they're gaps); evidence is Python-rendered from resolved
    references, not model prose. Scanning either would just re-report
    numbers the pipeline already knows about, not find something new."""
    from app.trading.domain.decision_memo import DecisionMemo

    memo = DecisionMemo(
        ticker="ACN",
        bull_case="clean",
        bear_case="clean",
        research_thesis="clean",
        risk_debate_summary="clean",
        technical_signal="clean",
        reasoning="clean",
        watch_items=[],
        verdict=Verdict.HOLD,
        evidence_quality=EvidenceQuality(
            score=0.5, analyst_coverage=1.0, panel_dispersion=0.0, guard_flags=0
        ),
        data_as_of_date=date(2026, 8, 19),
        data_gaps=["number 77.7 did not appear in any source and may be fabricated"],
        assumptions=[],
        evidence=["[C:margin-hold] cites 77.7 in the debate"],
    )

    result = port.verify_decision_memo(memo, _state(), _ledger(), _debate_turns())

    assert result.passed


# ---------------------------------------------------------------------------
# Evidence quality — computed, not model-emitted
# ---------------------------------------------------------------------------


def test_evidence_quality_is_bounded_and_penalizes_contestation_and_flags():
    full_coverage_uncontested = port.compute_evidence_quality(
        _state(
            technical_report=object(),
            valuation_report=object(),
            insider_report=object(),
            news_digest=object(),
        ),
        ledger=[],
        debate_turns=[],
    )
    heavily_contested = port.compute_evidence_quality(
        _state(),
        ledger=[
            RiskLedgerEntry(
                factor_id="RF00",
                text="x",
                trigger="y",
                horizon="quarters",
                evidence_ref="none",
                evidence_quote="",
                proposed_by="neutral",
                scores={"aggressive": (5, 5), "conservative": (1, 1)},
                severity_spread=4,
                likelihood_spread=4,
                contested=True,
                # Set explicitly: `normalized_spread` is a plain field that
                # `build_risk_ledger` populates, so a hand-built entry leaves
                # it at 0.0 and the dispersion term never moves.
                normalized_spread=1.0,
            )
        ],
        debate_turns=[],
    )
    assert 0.0 <= heavily_contested.score <= 1.0
    assert 0.0 <= full_coverage_uncontested.score <= 1.0
    assert heavily_contested.score < full_coverage_uncontested.score
    # The components are carried, not just the composite — the whole point
    # of the rename is that a reader can see which term moved.
    assert heavily_contested.panel_dispersion > full_coverage_uncontested.panel_dispersion
    assert full_coverage_uncontested.analyst_coverage == 1.0


def test_evidence_quality_never_exceeds_bounds_regardless_of_inputs():
    assert 0.0 <= port.compute_evidence_quality(_state(), ledger=[], debate_turns=[]).score <= 1.0


# ---------------------------------------------------------------------------
# Temperature / model plumbing — the actual gap this rewrite closes
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_production_calls_omit_temperature_by_default():
    coro, client = _run([_research_payload(), _risk_payload()])
    await coro

    assert "temperature" not in client.messages.calls[0]
    assert "temperature" not in client.messages.calls[1]


@pytest.mark.anyio
async def test_an_explicit_temperature_is_threaded_to_both_calls_and_disables_thinking():
    client = _FakeClient([_research_payload(), _risk_payload()])

    await _research_then_synthesis(_state(), client, temperature=0.0)

    for call in client.messages.calls:
        assert call["temperature"] == 0.0
        assert "thinking" not in call


def test_research_manager_and_risk_judge_follow_the_project_wide_model_by_default():
    """Not pinned to Sonnet, despite the spec text naming it — Sonnet 5
    deprecated `temperature` outright, which undercuts the determinism
    guarantee these two roles exist to support. See synthesis_port's module
    docstring and create_with_temperature_fallback.

    Compared through the role, not against LLM_CLAUDE_MODEL: a .env that
    sets TRADING_RESEARCH_MANAGER_MODEL failed this test the day the agent's
    model stopped matching it. The fallback itself is test_model_roles'."""
    from app.shared.llm.models import model_for

    assert port.RESEARCH_MANAGER_MODEL == model_for("research_manager")
    assert port.RISK_JUDGE_MODEL == model_for("risk_judge")


@pytest.mark.anyio
async def test_verify_or_raise_returns_the_verification_for_the_caller():
    """It used to return None. `synthesizer_node` now reads
    `debate_originated_numbers` off the result to append a data gap, so a
    silent None here would be an AttributeError on every clean run -- the
    kind of break that only shows up in production because the passing path
    is the one nobody asserts on."""
    from app.trading.application import nodes

    coro, _ = _run([_research_payload(), _risk_payload()])
    memo = await coro

    result = nodes._verify_or_raise(memo, _state(), _ledger(), _debate_turns())

    assert result is not None
    assert result.passed
    assert isinstance(result.debate_originated_numbers, list)


def test_the_research_manager_is_told_the_trader_chooses_from_its_thesis():
    """Since step 3 the trader picks the side from this synthesis; the prompt
    still said the Risk Judge decides buy/sell/hold and not to lean. All six
    track-record runs' theses called the case balanced, and the trader, told
    a balanced case means no trade, chose no trade six times (2026-12-13)."""
    prompt = " ".join(port.RESEARCH_MANAGER_SYSTEM.split())
    assert "decides buy/sell/hold" not in prompt
    assert "Do not hedge" not in prompt
    assert "The trader reads your synthesis" in prompt
    assert "which side's evidence the debate supports more strongly" in prompt
