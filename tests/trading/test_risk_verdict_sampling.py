"""Majority-of-N risk verdict sampling (added 2026-08-26, code review).

Post-fix determinism measurement on two tickers (AVGO, ASML — see
trading-agent-known-gaps.md) showed the risk panel's verdict genuinely
splits direction across independent samples of the same fixed debate, and a
fixed-ledger repeat of the Risk Judge alone came back unanimous — which
localizes the variance to the PANEL, not the Judge. `synthesizer_node` now
samples the whole (panel, Research Manager, Risk Judge) trial
`RISK_VERDICT_SAMPLES` times and reports the majority verdict, or
`Verdict.UNRESOLVED` when there is no majority — rather than reporting
whichever single trial happened to run.

These tests exercise `synthesizer_node` directly (not the full graph),
monkeypatching the same two seams the existing debate/checkpoint graph
tests already use: `risk_nodes.run_risk_turn` for the extra panel samples,
`nodes.run_synthesis` for the LLM synthesis call — so no network call
happens and the sample-to-sample content is fully controlled.
"""

from __future__ import annotations

from datetime import date
from typing import cast

import pytest

import app.trading.application.nodes as nodes
import app.trading.application.risk_nodes as risk_nodes
from app.trading.domain.decision_memo import DecisionMemo, EvidenceQuality, Verdict
from app.trading.domain.proposal import Ruling, Side, TransactionProposal
from app.trading.domain.risk import (
    PERSONAS,
    Persona,
    RiskFactor,
    RiskTurn,
    RiskTurnPayload,
)
from app.trading.domain.trading_state import TradingState
from app.trading.infrastructure.synthesis_port import (
    MemoVerificationError,
    SynthesisFabricationError,
    SynthesisReferenceError,
)


@pytest.fixture(autouse=True)
def _three_verdict_samples(monkeypatch):
    """These scenarios are written as 3-sample votes. Pinned so they keep
    testing what they say when the production sample count changes."""
    monkeypatch.setattr(nodes, "RISK_VERDICT_SAMPLES", 3)


# Read at import, before the fixture above pins the module to 3.
PRODUCTION_SAMPLES = nodes.RISK_VERDICT_SAMPLES

AS_OF = date(2026, 8, 22)


def _turn(turn_index: int, persona: Persona, *, propose: bool = False) -> RiskTurn:
    """One risk turn. `propose=True` on turn 0 only, matching how a real
    panel's slate is built — enough for `build_risk_ledger` to return a
    non-empty ledger, which is what makes `synthesizer_node` decide there
    is something to sample in the first place."""
    proposes = (
        [
            RiskFactor(
                factor_id="RF0001",
                text="a risk",
                trigger="a level",
                horizon="weeks",
                evidence_ref="none",
                evidence_quote="none",
            )
        ]
        if propose
        else []
    )
    return RiskTurn(
        turn_index=turn_index,
        round_num=(turn_index // len(PERSONAS)) + 1,
        persona=persona,
        payload=RiskTurnPayload(proposes=proposes, argument=f"{persona} {turn_index}"),
        estimated_cost_usd=0.01,
    )


def _panel() -> list[RiskTurn]:
    return [_turn(i, PERSONAS[i % len(PERSONAS)], propose=(i == 0)) for i in range(9)]


def _state(**over) -> TradingState:
    return cast(
        TradingState, {"ticker": "ACN", "as_of_date": AS_OF, "risk_turns": _panel(), **over}
    )


BUY_PROPOSAL = TransactionProposal(
    chosen=Side.BUY, side=Side.BUY, size=0.1, entry=100.0, stop=90.0, horizon_months=3
)
_RULING_FOR = {Verdict.BUY: Ruling.APPROVE, Verdict.SELL: Ruling.HALVE, Verdict.HOLD: Ruling.REJECT}


def _memo(
    ticker: str,
    verdict: Verdict,
    *,
    tag: str,
    data_gaps=None,
    reasoning="stub reasoning",
    quality: float = 0.5,
) -> DecisionMemo:
    """A sample's memo. Since step 3 the vote is over rulings (D33); each
    verdict here maps to one ruling, so a split of verdicts is the same split
    of rulings and these vote tests keep their meaning."""
    return DecisionMemo(
        ticker=ticker,
        bull_case=f"bull [{tag}]",
        bear_case="stub bear",
        research_thesis="stub thesis",
        risk_debate_summary="stub risk narrative",
        technical_signal="NOT RUN",
        reasoning=reasoning,
        watch_items=[],
        verdict=verdict,
        proposal=BUY_PROPOSAL,
        ruling=_RULING_FOR[verdict],
        evidence_quality=EvidenceQuality(
            score=quality, analyst_coverage=1.0, panel_dispersion=0.0, guard_flags=0
        ),
        data_as_of_date=AS_OF,
        data_gaps=list(data_gaps or []),
        assumptions=[],
        evidence=[],
    )


def _stub_extra_panel_samples(monkeypatch):
    """The 2 extra samples `_sample_additional_risk_panel` generates go
    through `risk_nodes._risk_turn` -> the module-level `run_risk_turn`
    name in `risk_nodes` — same seam `test_debate_graph.py` patches."""

    async def fake_turn(state, persona, turn_index):
        return _turn(turn_index, persona, propose=(turn_index == 0))

    monkeypatch.setattr(risk_nodes, "run_risk_turn", fake_turn)


def _stub_synthesis_sequence(monkeypatch, memos: list[DecisionMemo]):
    """Returns memos[0], memos[1], memos[2], ... in call order — one call
    per sample, regardless of what ledger/state it was given."""
    calls = iter(memos)

    async def fake_run_synthesis(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        return next(calls)

    monkeypatch.setattr(nodes, "run_synthesis", fake_run_synthesis)


@pytest.mark.anyio
async def test_no_risk_panel_means_no_sampling_at_all(monkeypatch):
    """`--only technical` (or any run where the risk panel never ran):
    `_risk_caveats` returns an empty ledger, and the single `run_synthesis`
    call's memo passes through unchanged — no extra panel samples, no
    `verdict_samples`, matching the pre-sampling behavior exactly."""
    calls = 0

    async def fake_run_synthesis(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        nonlocal calls
        calls += 1
        return _memo("ACN", Verdict.HOLD, tag="only")

    monkeypatch.setattr(nodes, "run_synthesis", fake_run_synthesis)

    memo = (await nodes.synthesizer_node(_state(risk_turns=[])))["decision_memo"]

    assert calls == 1
    assert memo.verdict == Verdict.HOLD
    assert memo.verdict_samples == []


@pytest.mark.anyio
async def test_a_majority_verdict_is_taken_from_a_sample_that_actually_agrees_with_it(monkeypatch):
    """hold/sell/hold splits 2-1 for hold. The final memo must be the
    sample that itself said hold (not sample 1 relabeled) — otherwise the
    memo's narrative (bull_case, reasoning, ...) would argue one thing
    while the verdict field said another."""
    _stub_extra_panel_samples(monkeypatch)
    _stub_synthesis_sequence(
        monkeypatch,
        [
            _memo("ACN", Verdict.HOLD, tag="a"),
            _memo("ACN", Verdict.SELL, tag="b"),
            _memo("ACN", Verdict.HOLD, tag="c"),
        ],
    )

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    assert memo.verdict == Verdict.HOLD
    assert memo.verdict_samples == ["hold", "sell", "hold"]
    # sample 1 said hold too, and is first in generation order — it's the
    # one whose narrative should have been kept
    assert memo.bull_case == "bull [a]"
    assert any("['reject', 'halve', 'reject'] — majority reject" in g for g in memo.data_gaps)


@pytest.mark.anyio
async def test_three_way_split_is_reported_as_unresolved_not_as_one_samples_guess(monkeypatch):
    """buy/sell/hold: no verdict has more than 1 of 3 votes. Reporting any
    single one of them as THE verdict would misrepresent a result that
    doesn't actually have a majority — that's the whole reason
    `Verdict.UNRESOLVED` exists."""
    _stub_extra_panel_samples(monkeypatch)
    _stub_synthesis_sequence(
        monkeypatch,
        [
            _memo("ACN", Verdict.BUY, tag="a"),
            _memo("ACN", Verdict.SELL, tag="b"),
            _memo("ACN", Verdict.HOLD, tag="c"),
        ],
    )

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    assert memo.verdict == Verdict.UNRESOLVED
    assert memo.verdict_samples == ["buy", "sell", "hold"]
    assert any("no majority" in g for g in memo.data_gaps)


@pytest.mark.anyio
async def test_unanimous_verdict_is_reported_as_a_majority_with_no_special_casing(monkeypatch):
    _stub_extra_panel_samples(monkeypatch)
    _stub_synthesis_sequence(
        monkeypatch,
        [
            _memo("ACN", Verdict.SELL, tag="a"),
            _memo("ACN", Verdict.SELL, tag="b"),
            _memo("ACN", Verdict.SELL, tag="c"),
        ],
    )

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    assert memo.verdict == Verdict.SELL
    assert memo.verdict_samples == ["sell", "sell", "sell"]


@pytest.mark.anyio
async def test_sampling_runs_exactly_risk_verdict_samples_total_trials(monkeypatch):
    """RISK_VERDICT_SAMPLES is 3: the graph-checkpointed sample plus 2 more,
    not 3 more (which would silently make live runs even more expensive
    than intended)."""
    _stub_extra_panel_samples(monkeypatch)
    call_count = 0

    async def fake_run_synthesis(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        nonlocal call_count
        call_count += 1
        return _memo("ACN", Verdict.HOLD, tag="abc"[call_count - 1])

    monkeypatch.setattr(nodes, "run_synthesis", fake_run_synthesis)

    await nodes.synthesizer_node(_state())

    assert call_count == nodes.RISK_VERDICT_SAMPLES == 3


# ---------------------------------------------------------------------------
# A trial's citation/fabrication guard tripping must not crash the whole
# node — measured live hit rate is ~1-in-8 Risk Judge calls (FIG,
# trading-agent-known-gaps.md, 2026-08-26), which gave a 3-sample run
# better-than-even odds of aborting with no memo at all, discarding every
# trial already paid for.
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_guard_dropped_sample_is_excluded_from_the_vote_not_a_crash(monkeypatch):
    """sample 2 trips the fabrication guard; samples 1 and 3 both say hold.
    The run must still produce a memo — the majority of the SURVIVING
    samples, not a crash — and must say honestly that a sample was
    dropped."""
    _stub_extra_panel_samples(monkeypatch)
    calls = iter(
        [
            _memo("ACN", Verdict.HOLD, tag="a"),
            SynthesisFabricationError("unbacked number(s) in reasoning: ['5']"),
            _memo("ACN", Verdict.HOLD, tag="c"),
        ]
    )

    async def fake_run_synthesis(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        outcome = next(calls)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(nodes, "run_synthesis", fake_run_synthesis)

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    assert memo.verdict == Verdict.HOLD
    assert memo.verdict_samples == ["hold", "hold"]
    assert any("dropped by the citation/fabrication guard" in g for g in memo.data_gaps)
    assert any("1 of 3" in g for g in memo.data_gaps)


@pytest.mark.anyio
async def test_a_dropped_reference_error_sample_is_also_excluded_not_fatal(monkeypatch):
    """SynthesisReferenceError (unresolved [C:id]/[RFnn] citation after the
    in-call retry) is a per-trial data-quality failure exactly like the
    fabrication guard — same drop-and-continue treatment, not a crash."""
    _stub_extra_panel_samples(monkeypatch)
    calls = iter(
        [
            _memo("ACN", Verdict.SELL, tag="a"),
            _memo("ACN", Verdict.SELL, tag="b"),
            SynthesisReferenceError("still cites unresolved reference(s): ['RF99']"),
        ]
    )

    async def fake_run_synthesis(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        outcome = next(calls)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(nodes, "run_synthesis", fake_run_synthesis)

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    assert memo.verdict == Verdict.SELL
    assert memo.verdict_samples == ["sell", "sell"]


@pytest.mark.anyio
async def test_all_samples_dropped_by_the_guard_raises_one_clear_aggregate_error(monkeypatch):
    """If every trial is dropped there is genuinely no memo to return — this
    must still raise, but with one message naming all the failures, not
    just whichever trial happened to run last."""
    _stub_extra_panel_samples(monkeypatch)

    async def fake_run_synthesis(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        raise SynthesisFabricationError("unbacked number(s): ['5']")

    monkeypatch.setattr(nodes, "run_synthesis", fake_run_synthesis)

    with pytest.raises(SynthesisFabricationError, match="all 3 risk-verdict samples"):
        await nodes.synthesizer_node(_state())


# ---------------------------------------------------------------------------
# Phase 7: synthesizer_node runs an independent post-hoc check over the
# memo it's about to return, distinct from the per-call guards inside
# run_synthesis (which these tests bypass entirely via the monkeypatched
# fake). A memo that slips a fabricated number past the (faked) generation
# path must still be caught here.
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_no_panel_memo_that_fails_post_hoc_verification_raises(monkeypatch):
    # save_failed_decision_memo does real file I/O (see
    # test_vault_run_folder.py for that behavior) — stubbed here so this
    # test stays focused on the raise/routing behavior.
    monkeypatch.setattr(nodes, "save_failed_decision_memo", lambda *a, **k: "stub-path")

    async def fake_run_synthesis(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        return _memo("ACN", Verdict.HOLD, tag="only", reasoning="Margin could reach 91.4%.")

    monkeypatch.setattr(nodes, "run_synthesis", fake_run_synthesis)

    with pytest.raises(MemoVerificationError, match="91.4"):
        await nodes.synthesizer_node(_state(risk_turns=[]))


@pytest.mark.anyio
async def test_the_chosen_samples_verification_failure_raises_even_with_a_majority(monkeypatch):
    """All three samples agree (hold), so voting alone would happily return
    sample 1 — but sample 1 itself carries a fabricated number, and the
    post-hoc check runs against the SAME trial the chosen memo came from."""
    monkeypatch.setattr(nodes, "save_failed_decision_memo", lambda *a, **k: "stub-path")
    _stub_extra_panel_samples(monkeypatch)
    _stub_synthesis_sequence(
        monkeypatch,
        [
            _memo("ACN", Verdict.HOLD, tag="a", reasoning="Margin could reach 91.4%."),
            _memo("ACN", Verdict.HOLD, tag="b"),
            _memo("ACN", Verdict.HOLD, tag="c"),
        ],
    )

    with pytest.raises(MemoVerificationError, match="91.4"):
        await nodes.synthesizer_node(_state())


# ---------------------------------------------------------------------------
# `verdict_agreement` — reported beside evidence quality, never folded in
#
# Until 2026-08-29 the memo carried a single `confidence` float that a reader
# took for "how likely is this verdict right". It is coverage plus WITHIN-trial
# factor agreement, computed before any vote exists, so it could report 0.97 on
# a 2-1 split (MSFT, measured) and 0.89 on samples that did not agree at all
# (AVGO, Phase 9 battery). The two quantities now have their own names.
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_a_split_verdict_reports_the_shrunk_share_of_trials_that_reached_it(monkeypatch):
    _stub_extra_panel_samples(monkeypatch)
    _stub_synthesis_sequence(
        monkeypatch,
        [
            _memo("ACN", Verdict.HOLD, tag="a", quality=0.97),
            _memo("ACN", Verdict.SELL, tag="b", quality=0.97),
            _memo("ACN", Verdict.HOLD, tag="c", quality=0.97),
        ],
    )

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    # (2+1)/(3+2): shrunk toward 0.5, so 3 trials cannot claim certainty.
    assert memo.verdict_agreement == 0.6
    # Untouched: evidence quality is not bounded by verdict agreement, it is
    # a different quantity. Clamping one with the other was the workaround
    # the rename made unnecessary.
    assert memo.evidence_quality.score == 0.97


@pytest.mark.anyio
async def test_a_unanimous_verdict_reports_shrunk_not_full_agreement(monkeypatch):
    _stub_extra_panel_samples(monkeypatch)
    _stub_synthesis_sequence(
        monkeypatch,
        [
            _memo("ACN", Verdict.SELL, tag="a", quality=0.94),
            _memo("ACN", Verdict.SELL, tag="b", quality=0.94),
            _memo("ACN", Verdict.SELL, tag="c", quality=0.94),
        ],
    )

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    # (3+1)/(3+2), not 1.0: three agreeing trials are not proof of certainty.
    assert memo.verdict_agreement == 0.8
    assert memo.evidence_quality.score == 0.94


@pytest.mark.anyio
async def test_an_unresolved_verdict_reports_its_best_agreement(monkeypatch):
    """buy/sell/hold: no verdict got more than 1 of 3. AVGO's Phase 9 memo
    reported 0.89 in exactly this shape, under a field called confidence."""
    _stub_extra_panel_samples(monkeypatch)
    _stub_synthesis_sequence(
        monkeypatch,
        [
            _memo("ACN", Verdict.BUY, tag="a", quality=0.89),
            _memo("ACN", Verdict.SELL, tag="b", quality=0.89),
            _memo("ACN", Verdict.HOLD, tag="c", quality=0.89),
        ],
    )

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    assert memo.verdict == Verdict.UNRESOLVED
    assert memo.verdict_agreement == 0.4


@pytest.mark.anyio
async def test_no_sampling_reports_none_not_full_agreement(monkeypatch):
    """`--only technical`: no vote happened. None and 1.0 are different
    states and the renderer must be able to tell them apart — a memo whose
    verdict was never put to a vote has not achieved unanimity."""

    async def fake_run_synthesis(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        return _memo("ACN", Verdict.HOLD, tag="only", quality=0.91)

    monkeypatch.setattr(nodes, "run_synthesis", fake_run_synthesis)

    memo = (await nodes.synthesizer_node(_state(risk_turns=[])))["decision_memo"]

    assert memo.verdict_samples == []
    assert memo.verdict_agreement is None


@pytest.mark.anyio
async def test_agreement_is_measured_over_surviving_trials_only(monkeypatch):
    """One trial dropped by the fabrication guard leaves 2 survivors, both
    hold. The shrunk estimate carries the weaker basis itself: 2 of 2 is
    (2+1)/(2+2) = 0.75, below the 0.80 of a full 3 of 3."""
    _stub_extra_panel_samples(monkeypatch)
    memos = iter(
        [
            _memo("ACN", Verdict.HOLD, tag="a", quality=0.90),
            SynthesisFabricationError("fabricated: 12.3"),
            _memo("ACN", Verdict.HOLD, tag="c", quality=0.90),
        ]
    )

    async def fake_run_synthesis(state, *, ledger, base_gaps, base_evidence, as_of, client=None):
        item = next(memos)
        if isinstance(item, Exception):
            item.cost_events = []
            raise item
        return item

    monkeypatch.setattr(nodes, "run_synthesis", fake_run_synthesis)

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    assert memo.verdict_samples == ["hold", "hold"]
    assert memo.verdict_agreement == 0.75
    assert any("dropped by the citation/fabrication guard" in g for g in memo.data_gaps)


# ---------------------------------------------------------------------------
# The production count: 5, so the shrunk agreement has more than three values
# ---------------------------------------------------------------------------


def test_production_runs_five_verdict_samples():
    assert PRODUCTION_SAMPLES == 5


@pytest.mark.anyio
async def test_five_samples_split_three_two_take_the_majority(monkeypatch):
    monkeypatch.setattr(nodes, "RISK_VERDICT_SAMPLES", PRODUCTION_SAMPLES)
    _stub_extra_panel_samples(monkeypatch)
    _stub_synthesis_sequence(
        monkeypatch,
        [
            _memo("ACN", v, tag=str(i), quality=0.9)
            for i, v in enumerate(
                [Verdict.SELL, Verdict.HOLD, Verdict.SELL, Verdict.HOLD, Verdict.SELL]
            )
        ],
    )

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    assert memo.verdict == Verdict.SELL
    assert memo.verdict_samples == ["sell", "hold", "sell", "hold", "sell"]
    assert memo.verdict_agreement == 0.57  # (3+1)/(5+2)


@pytest.mark.anyio
async def test_five_samples_split_two_two_one_are_unresolved(monkeypatch):
    monkeypatch.setattr(nodes, "RISK_VERDICT_SAMPLES", PRODUCTION_SAMPLES)
    _stub_extra_panel_samples(monkeypatch)
    _stub_synthesis_sequence(
        monkeypatch,
        [
            _memo("ACN", v, tag=str(i), quality=0.9)
            for i, v in enumerate(
                [Verdict.HOLD, Verdict.SELL, Verdict.HOLD, Verdict.SELL, Verdict.BUY]
            )
        ],
    )

    memo = (await nodes.synthesizer_node(_state()))["decision_memo"]

    assert memo.verdict == Verdict.UNRESOLVED
    assert memo.verdict_agreement == 0.43  # (2+1)/(5+2)
