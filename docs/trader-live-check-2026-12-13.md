# Trader live check, 2026-12-13

Step 3.6 of `docs/plans/PLAN.md`. `as_of` 2026-12-12 (a Saturday; the last bar is
Friday 2026-12-11).

## Free: ATR and sizes on six tickers

Prices from the pipeline's own `get_price_history`, indicators from `compute_indicators`,
the buy proposal from `propose`; ATR checked against a textbook Wilder loop that shares no
code with `pandas_ta_classic`. No model call. To rerun:

    uv run python -m scripts.trader_atr_check

| Ticker | Close | ATR(14) | Independent ATR | Stop | Below entry | Size | Plan's table |
|---|---|---|---|---|---|---|---|
| MSFT | 439.91 | 15.9252 | 15.9252 | 408.06 | 7.24% | 10.00% | 10% (cap) |
| AVGO | 350.80 | 19.2845 | 19.2845 | 312.23 | 10.99% | 9.10% | 9.1% |
| ACN | 238.93 | 10.7356 | 10.7356 | 217.46 | 8.99% | 10.00% | 10% (cap) |
| NFLX | 61.89 | 2.0341 | 2.0341 | 57.82 | 6.57% | 10.00% | 10% (cap) |
| ASML | 1313.11 | 61.3055 | 61.3055 | 1190.50 | 9.34% | 10.00% | 10% (cap) |
| FIG | 15.58 | 1.1306 | 1.1306 | 13.32 | 14.51% | 6.89% | 6.9% |

ATRs agree to within 1e-14; every size equals the table. MSFT's stop is 408.06 at full
precision; the unit tests' 408.05 uses ATR rounded to 15.93.

## Paid: one MSFT run

Approved by the user, run once on 2026-12-13: thread `trader-check-msft-2026-12-12`,
`as_of` 2026-12-12, cap $0.60. The first full run on gpt-6-luna (the seven luna roles
moved to it that day; the branch was rebased onto main for its pricing first).

| | |
|---|---|
| Outcome | completed, 454 s |
| Cost | $0.162 (63 events, no ledger gap); fundamentals $0.110 of it, trader $0.0006 |
| Trader | **no trade** |
| Manager | approve, 5 of 5 |
| Verdict | HOLD (the final side: no trade, approved) |
| Memo | proposal section present in markdown and JSON |

**What the plan asked, checked against the checkpoint.**

- *The proposal's numbers match the technical report.* Not exercised: a no-trade proposal
  has no size, entry, stop or horizon, and the checkpoint's has none. The report the
  trader would have sized from is the one the free check used (close 439.91, ATR(14)
  15.9252), so a buy would have been 10% with a stop at 408.06.
- *The risk panel addresses the proposal.* 6 of 9 turns name it ("For the no-trade
  proposal, the central concern is…", "I continue to support the no-trade proposal…").
  None names a size, stop or horizon, since this proposal has none; the word "horizon"
  that turn 0 used is its risk factors' own field.
- *The ruling is applied as D32–D33 say.* `ruling_samples` is approve ×5, the ruling is
  approve, the final proposal is no trade and the verdict hold, as the rule settled while
  building says (a no-trade proposal is hold whatever the ruling).

**What this shows.** Every new node ran live and in order, and its output reached the
memo. The trader's reasons cite debate claims only, with no unbacked number. The buy path,
where Python's size and stop meet a live model and the panel reviews them, did not run:
it is covered only by the stub-model tests (3.3–3.5) and the free ATR check above.

Other gaps the memo lists are the pipeline's usual ones (a quote not found in its report,
reused claim ids, the debate's round cap, unfalsifiable triggers); none comes from step 3.

## Paid: one ACN run

The MSFT run never reached the buy path, so the user approved a second run on ACN:
thread `trader-check-acn-2026-12-12`, `as_of` 2026-12-12, cap $0.60.

| | |
|---|---|
| Outcome | completed, 538 s |
| Cost | $0.168 (63 events, no ledger gap); fundamentals $0.123 of it, trader $0.0005 |
| Trader | **no trade** ("a genuine balance rather than a clear edge") |
| Manager | approve, 5 of 5 |
| Verdict | HOLD |

The same result as MSFT. 6 of 9 risk turns name the no-trade proposal, and the neutral
opener frames the panel's job around it ("what could make that restraint costly as well
as what could validate it"). The ruling is applied as D32–D33 say. A buy would have been
10% with a stop at 217.46 (the free check's figures; the checkpointed report has close
238.93 and ATR(14) 10.7356).

Both runs are HOLD, as the step 2 runs on the same tickers and date were before the
trader existed, so the trader's no trade agrees with the pipeline's verdict. Two runs say
nothing about whether it ever buys. The buy path is still unrun live.

## Paid: the risk panel and the manager replayed on a buy

With no buy from two runs, the user approved a replay of only the stages after the
trader: ACN's state right after its trader (thread `trader-check-acn-2026-12-12`) copied
to a new thread `trader-replay-acn-buy-2026-12-12`, with Python's buy proposal in place of
the trader's no trade, then the risk panel, `risk_close` and the synthesizer run live. To
rerun on a new thread:

    uv run python -m scripts.replay_risk_on_buy trader-check-acn-2026-12-12 NEW_THREAD

The trader's choice is what this skips: the buy is forced, and its reasons reuse three
claims ACN's trader itself cited for the case in favour. Nothing was written to the vault.

| | |
|---|---|
| Cost | $0.034 (risk panel $0.024, Risk Judge $0.010) |
| Proposal | buy, 10% (cap), entry 238.93, stop 217.46, 3 months |
| Manager | halve 4, reject 1: **halve** |
| Final | buy 5%, same entry, stop and horizon; verdict **BUY** |

**What the plan asked, checked against the checkpoint.**

- *The proposal's numbers match the technical report.* The checkpointed report has close
  238.93 and ATR(14) 10.7356. Stop 238.93 − 2 × 10.7356 = 217.46, 8.99% below the entry;
  1% ÷ 8.99% = 11.1%, capped at 10%. The pack opens with exactly those figures.
- *The risk panel addresses the proposal.* 8 of 9 turns name its stop or horizon. The
  neutral opener: "reaching the stop would terminate the position, while the three-month
  horizon may not encompass longer-running legal or leverage developments"; the
  conservative: "The stop makes the proposed loss boundary explicit but does not remove
  gap or post-horizon risk." No turn discusses the 10% size itself.
- *The ruling is applied as D32–D33 say.* 4 of 5 is a majority for halve; Python halved
  10% to 5% and kept the stop and horizon; verdict buy (approved or halved). The manager's
  reasoning names why halve rather than reject: the AFS investigation against cash
  generation and a cheap valuation versus its own history.

**What this shows.** With live models, the panel reviews a sized proposal's stop and
horizon, and the manager's ruling changes the size as the rules say. What has not run
live is the trader choosing buy: in two runs it chose no trade, agreeing with the
pipeline's HOLD on both tickers.
