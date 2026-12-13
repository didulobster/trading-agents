from datetime import date
from enum import Enum

from pydantic import BaseModel, Field

from app.trading.domain.budget import CostEvent
from app.trading.domain.proposal import Ruling, Side, TransactionProposal


class Verdict(str, Enum):
    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"
    # Added 2026-08-26 (code review, post-fix AVGO+ASML re-measurement):
    # NEVER emitted by a single Risk Judge call, which rules approve, halve
    # or reject (step 3, D32). `UNRESOLVED` is computed in Python by
    # `application/nodes.py`'s majority-of-N sampling: N independent (panel,
    # Risk Judge) trials are run over the same fixed debate and proposal,
    # and the memo's verdict follows the majority of their rulings, or is
    # UNRESOLVED when there is none (D33). This exists because post-fix determinism
    # measurement showed the split is real, not an identity artifact: two
    # tickers (AVGO, ASML), both re-measured after slate-identity and
    # threshold-brittleness fixes, still split verdict direction at
    # temperature=0 and at production temperature. See
    # trading-agent-known-gaps.md.
    UNRESOLVED = "unresolved"


def verdict_of(final: TransactionProposal) -> Verdict:
    """The memo's verdict is the side left after the manager's ruling (D38):
    a buy or a sell as itself, no trade as hold."""
    return {Side.BUY: Verdict.BUY, Side.SELL: Verdict.SELL}.get(final.side, Verdict.HOLD)


class ResearchManagerPayload(BaseModel):
    """EXACTLY what the Research Manager LLM returns. It synthesizes the
    bull/bear DEBATE ONLY — it never sees the risk-panel ledger, and it
    issues no verdict (see the field-level comment below for why not — the
    Risk Judge is the pipeline's sole decision maker). No numbers, no
    quotes: every narrative field cites `[C:claim_id]`; Python resolves
    those and renders their evidence, never retyping a figure the model
    wrote. See infrastructure/synthesis_port.py.
    """

    bull_case: str = Field(description="<=150 words. Cite claims as [C:claim_id].")
    bear_case: str = Field(description="<=150 words. Cite claims as [C:claim_id].")
    thesis: str = Field(
        description=(
            "<=200 words. The debate-level synthesis: which side's evidence is "
            "stronger and why, on the debate alone. Every load-bearing sentence "
            "carries a citation."
        )
    )
    # Deliberately NO verdict field here. Removed 2026-08-26 (code review):
    # a `preliminary_verdict` was an intermediate discrete emission nothing
    # downstream required — the Risk Judge is the only agent whose verdict
    # is used — and it was shown to the Judge as prior context
    # (`_render_research_output` in synthesis_port.py), which is an
    # anchoring effect on the agent that actually decides. Measured live
    # (ASML, 2026-08-26): the preliminary verdict alone flip-flopped
    # sell/hold/sell across three production-temperature samples of the
    # SAME fixed debate, making it a pure noise source with nothing
    # downstream requiring it to exist. The Research Manager's job is
    # cases, not a verdict — that's the Risk Judge's.


class RiskJudgePayload(BaseModel):
    """EXACTLY what the Risk Judge LLM returns. As the manager (D26), it
    reviews the trader's proposal against the risk-panel ledger and the
    Research Manager's thesis, and rules on it from a closed list (D32);
    Python applies the ruling, so the model writes no size. Cites `[RFnn]`
    for risk factors; may also cite `[C:claim_id]` in `reasoning` when
    drawing on the underlying debate. No numbers, no quotes, same rule as
    the Research Manager.
    """

    risk_narrative: str = Field(description="<=200 words. Cite factors as [RF1A2B].")
    reasoning: str = Field(
        description=(
            "<=250 words. The reasoning behind `ruling` — weigh the risk ledger "
            "against the proposal and the Research Manager's thesis, and state "
            "plainly why this ruling follows. Every load-bearing sentence cited."
        )
    )
    watch_items: list[str] = Field(
        default_factory=list,
        max_length=5,
        description="Observables that would change this read. Each must cite [RF1A2B].",
    )
    ruling: Ruling = Field(
        description=(
            "approve: keep the proposal as it is. halve: halve its size. reject: no trade."
        )
    )


class EvidenceQuality(BaseModel):
    """What this run had to work with — NOT how likely the verdict is right.

    Renamed from `confidence` on 2026-08-29, because that name promised a
    probability and delivered an input-quality measure. `score` is
    `0.6*analyst_coverage + 0.3*(1 - panel_dispersion) + 0.1*(1 - guard_flags/10)`,
    so on any full run `analyst_coverage` is 1.0 and **0.6 of the number is
    a constant**; the informative part is roughly five points of a 0-1 scale
    that reads like a probability.

    Two live measurements of what the old name cost a reader: it moved
    0.92 -> 0.96 between two runs of the same ticker on identical input (a
    fresh panel means a different ledger, so `panel_dispersion` and the flag
    count genuinely differ), and it reported 0.97 on a 2-1 verdict split
    against 0.94 on a unanimous one — because `panel_dispersion` is
    agreement WITHIN a trial, computed before any vote exists.

    The three components ride alongside the composite so a reader can see
    which one moved instead of being handed a single number whose weights
    are, as `compute_evidence_quality` has always said, a judgement call and
    not a calibration.

    For "did independent trials agree on the verdict", read
    `verdict_agreement` and `verdict_samples`. Different question, different
    field, and the one the earlier `confidence` was most often mistaken for.
    """

    score: float
    analyst_coverage: float
    panel_dispersion: float
    guard_flags: int


class DecisionMemo(BaseModel):
    ticker: str
    bull_case: str
    bear_case: str
    # The Research Manager's own debate-level synthesis, kept distinct from
    # `reasoning` (the Risk Judge's FINAL reasoning) so a reader can see the
    # bull/bear case separately from the risk-adjusted decision, rather
    # than that decision being folded invisibly into one paragraph. See
    # synthesis_port.py's two-call split. No `research_preliminary_verdict`
    # field — removed alongside `ResearchManagerPayload.preliminary_verdict`
    # (see that class's docstring); `verdict` below is the Risk Judge's
    # alone, with nothing upstream of it to have "overridden".
    research_thesis: str
    risk_debate_summary: str
    technical_signal: str
    reasoning: str
    # Renamed from `suggested_strategy` (Phase 6 plan §8.4, option 1). The
    # project's architecture deliberately excludes trade execution and any
    # fund-manager agent; `suggested_strategy` was the field most likely to
    # drift into actionable advice and quietly reintroduce what that
    # exclusion rules out.
    watch_items: list[str] = []
    verdict: Verdict
    # The raw per-sample verdicts `verdict` was computed from — e.g.
    # ["hold", "sell", "hold"] — empty when the risk panel didn't run at
    # all (no ledger to sample) rather than when sampling ran and produced
    # only one entry; a single-element list would be a bug, not a real
    # state, since sampling always runs N>=2 when it runs. Added alongside
    # `Verdict.UNRESOLVED` so a reader sees the actual split behind an
    # UNRESOLVED (or a majority) verdict, not a bare label — see
    # `application/nodes.py`'s majority-of-N sampling.
    verdict_samples: list[str] = []
    # D38. The trader's proposal, the manager's ruling on it (None when the
    # samples reached no majority, D33), each sample's ruling (empty when no
    # sampling ran, as `verdict_samples`), and the proposal after the ruling.
    proposal: TransactionProposal | None = None
    ruling: Ruling | None = None
    ruling_samples: list[Ruling] = []
    final_proposal: TransactionProposal | None = None
    evidence_quality: EvidenceQuality
    # (k+1)/(n+2) over `verdict_samples`: how reproducible the reported
    # verdict is, shrunk toward 0.5 (see synthesis_port.verdict_agreement).
    # None when no sampling ran, which is a different state from any vote.
    verdict_agreement: float | None = None
    data_as_of_date: date
    data_gaps: list[str] = []
    assumptions: list[str] = []
    evidence: list[str] = []
    # The Research Manager's and Risk Judge's own CostEvents (Phase 8) —
    # NOT the majority-of-N sampling's other trials' cost, which the
    # synthesizer node collects separately and returns as its own state
    # delta, since a dropped/non-winning trial's spend is real even though
    # its memo never reaches this field. See application/nodes.py's
    # synthesizer_node.
    cost_events: list[CostEvent] = []
