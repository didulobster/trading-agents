# Plan: from fundamentals to paper trading

**Goal.** A personal multi-agent trading framework, after the TradingAgents layout
(analysts → bull/bear debate → trader → risk team → manager → execution), that ends in
**paper-trading execution with a human approving each order**. Not shared, not advice.

**Status (2026-12-12).** Step 1 agreed in detail and approved to build. Steps 2–5 are
outlined; each gets its own design session before it starts.

| Step | What | Status |
|---|---|---|
| 1 | Valuation report, own-history benchmark | Agreed, approved to build |
| 2 | Insider transactions (Form 4) | Outline |
| 3 | Trader: a transaction proposal the risk panel reviews | Outline |
| 4 | Track record: score verdicts at 1/3/6 months, replay past dates | Outline |
| 5 | Paper-trading execution, human approves each order | Outline |

Out of scope: social-media sentiment.

Each step: small increments, free checks first, at most one paid run, approved before
it is spent, one PR per increment.

---

## Step 1 — Valuation report

Terms (`app/trading/CONTEXT.md`): **Valuation report**, **Valuation band**
(CHEAP / FAIR / EXPENSIVE *relative to the ticker's own history* — never
"undervalued").

### Decisions

| # | Decision |
|---|---|
| D1 | A new trading analyst, computed in Python. No LLM, no change to the EDGAR checklist. |
| D2 | Figures from SEC XBRL companyfacts (`data.sec.gov/api/xbrl/companyfacts`). Free, structured, each fact carries its filed date. |
| D3 | Scope v1: US-GAAP filers with ≥3 fiscal years of history. Others (ASML: IFRS; FIG: one year) get "insufficient data", recorded in `data_gaps`. |
| D4 | Three multiples from the latest fiscal year's 10-K. TTM later. |
| D5 | Benchmark: the same multiple at each of the past 5 fiscal years, priced at that 10-K's filing-date close. Band against the 5-year median, ±20%. |
| D6 | Enters the evidence pack as a `valuation` section; runs after `technical`. Synthesis rules unchanged. |
| D7 | Fetch lives in trading (`app/trading/infrastructure/financial_facts_port.py`), reusing the shared SEC User-Agent. `CONTEXT-MAP.md`'s single trading → EDGAR edge is untouched. |
| D8 | Each concept has a short, ordered list of XBRL tags to try. None found → that multiple is "not meaningful", with a data gap. |

### Definitions

| Input | Meaning |
|---|---|
| Market cap | shares outstanding (cover page, latest filing on or before the date) × close price |
| Free cash flow | operating cash flow − capital expenditure |
| Enterprise value | market cap + total debt − cash and equivalents |

| Multiple | Formula | Cheaper when |
|---|---|---|
| FCF yield | FCF ÷ market cap | higher |
| EV/EBIT | enterprise value ÷ operating income | lower |
| P/E | market cap ÷ net income | lower |

A zero or negative denominator makes the multiple "not meaningful".

**Band per multiple.** For EV/EBIT and P/E: CHEAP if current ≤ 0.8 × median,
EXPENSIVE if ≥ 1.2 × median, else FAIR. FCF yield runs the other way: CHEAP if ≥ 1.2 ×
median, EXPENSIVE if ≤ 0.8 × median.
**Overall band**: majority of the usable multiples; fewer than 2 usable → insufficient data.
No majority (e.g. CHEAP + FAIR, or one of each) → FAIR: disagreeing multiples single
out neither side.

A multiple gets a band only with at least 2 usable past years (3 fiscal years in all,
matching D3) and a positive historical median. FCF yield can be negative and stays in
the median; a negative current yield against a positive median reads EXPENSIVE.

### Point-in-time rule

A run dated `as_of` uses only facts whose filed date is on or before `as_of`, and only
prices on or before `as_of`. Same rule as `get_price_history` and `filed_before`.

### Increments

Every increment is free (no LLM) until 1.7.

1. **Facts port.** Fetch companyfacts; pick each concept's value from the latest 10-K
   filed on or before `as_of`, plus the previous 5 fiscal years. Unit tests on a saved
   JSON fixture.
2. **Prices at given dates.** Closing price on `as_of` and on each historical filing
   date, bounded at `as_of`. (Today's `get_price_history` only covers 400 days.)
3. **Domain.** `ValuationReport` type and pure functions: multiples, median, band.
   Unit tests with hand-computed values, including the not-meaningful and
   insufficient-data cases.
4. **Look-ahead test.** `as_of` one day before a 10-K's filed date must use the
   previous year's figures.
5. **Audit trail and check sheet.** The report shows each input with its tag,
   accession and filed date, and each price with its date and source. A script writes
   one CSV per ticker with the multiples as spreadsheet formulas.
6. **Live check, 4 tickers** (MSFT, AVGO, ACN, NFLX). Fix tag lists where needed.
   Compare each multiple with one outside source (e.g. Yahoo); gaps over 25% are
   flagged with a written explanation (definition difference, or bug), not failed.
7. **Wire into the pipeline.** Node after `technical`, `valuation` section in
   `evidence.py`, insufficient data → `data_gaps`. Tests.
8. **One paid run** (~$0.14, asked first). Judges only that bull, bear and synthesis
   cite the valuation report's figures correctly and the grounding check flags none.

### How step 1 is judged

| Check | Pass when |
|---|---|
| Inputs | The user checks one ticker by hand: every input matches its 10-K exactly |
| Arithmetic | The check-sheet formulas reproduce the report's multiples |
| Point in time | No input is dated after `as_of`; look-ahead test passes |
| Outside comparison | Every gap over 25% has a written explanation |
| Pipeline | The paid run cites the report correctly, with no grounding flags |

Whether CHEAP *predicts* anything is not judged here; that is step 4.

### PRs

- A: increments 1–6 (no pipeline change)
- B: increment 7
- C: increment 8 findings, if any change follows

---

## Steps 2–5 (outline)

Each opens with its own design session; the open questions below are where it starts.

### Step 2 — Insider transactions

Form 4 filings, also free from EDGAR. Open questions: which transactions count
(open-market buys and sells only, or grants and option exercises too), the lookback
window, and whether it is a section of the valuation report or its own analyst report.

### Step 3 — Trader

Turns the debate's outcome into a **transaction proposal**: side, position size, entry,
stop-loss, horizon. The risk panel reviews that proposal instead of the general memo.
Open questions: the sizing rule (fixed fraction, volatility-scaled), where the
proposal's numbers come from (Python from the reports, not the model), and how the
manager rejects or amends it.

### Step 4 — Track record

Log every decision memo with its date and price; score it against the price at 1, 3
and 6 months, relative to a benchmark index. Replay past dates using the existing
point-in-time bounds. Open questions: the benchmark, how many runs make the result mean
anything given run-to-run variance and API cost, and the bar step 5 has to clear.

### Step 5 — Paper-trading execution

A broker's paper account. The manager's decision becomes an order the user approves
before it is sent; no order is sent without approval. Open questions: which broker,
portfolio state (positions, cash) as an input to the trader, and the rule for ever
moving past paper money.

Step 5 starts only after step 4 shows the verdicts beat the benchmark often enough to
matter.
