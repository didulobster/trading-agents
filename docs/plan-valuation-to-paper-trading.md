# Plan: from fundamentals to paper trading

**Goal.** A personal multi-agent trading framework, after the TradingAgents layout
(analysts → bull/bear debate → trader → risk team → manager → execution), that ends in
**paper-trading execution with a human approving each order**. Not shared, not advice.

**Status (2026-12-12).** Step 1 done: every check below passed (record in
`docs/valuation-live-check-2026-12-12.md`). Step 2 agreed in detail.
Steps 3–5 are outlined; each gets its own design session before it starts.

| Step | What | Status |
|---|---|---|
| 1 | Valuation report, own-history benchmark | Done (PRs #201–#207) |
| 2 | Insider transactions (Form 4) | In progress: 2.1–2.7 done (live check: `docs/insider-live-check-2026-12-12.md`; D19–D21 added after it); 2.8, one paid run, next |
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
| D5 | Benchmark: the same multiple at each of the past 5 fiscal years. Band against the 5-year median, ±20%. Each past year is priced as D12 says (first: at its 10-K's filing-date close). |
| D6 | Enters the evidence pack as a `valuation` section; runs after `technical`. Synthesis rules unchanged. |
| D7 | Fetch lives in trading (`app/trading/infrastructure/financial_facts_port.py`), reusing the shared SEC User-Agent. `CONTEXT-MAP.md`'s single trading → EDGAR edge is untouched. |
| D8 | Each concept has a short, ordered list of XBRL tags to try. None found → that multiple is "not meaningful", with a data gap. |
| D9 | When no band has a majority among the multiples, the overall band is FAIR. See [D9 note](#d9-multiples-that-disagree-give-fair). |
| D10 | A multiple gets a band only with ≥2 usable past years and a positive historical median. See [D10 note](#d10-a-band-needs-two-past-years-and-a-positive-median). |
| D11 | Share count: the cover-page count, never older than the latest 10-K; failing that, the year's diluted weighted average. See [D11 note](#d11-share-count-fallback-and-age-limit). |
| D12 | Each past year is priced the same number of days after its 10-K was filed as `as_of` is after the latest 10-K. Revises D5. See [D12 note](#d12-past-years-priced-at-the-same-lag). |

### Definitions

| Input | Meaning |
|---|---|
| Market cap | shares outstanding (cover page, latest filing on or before the date and no older than the latest 10-K; D11) × close price |
| Total debt | one total tag, or non-current + current parts (D8; found live, see `docs/valuation-live-check-2026-12-12.md`) |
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
**Overall band**: majority of the usable multiples; fewer than 2 usable → insufficient
data; no majority → FAIR (D9). A multiple needs ≥2 usable past years and a positive
median for a band (D10).

### Decision notes

Both were decided on 2026-12-12 while building step 1.3 (PR #203); the plan had left
them open.

#### D9: multiples that disagree give FAIR

**Situation.** The overall band is the majority of the usable multiples, but the
multiples can split: CHEAP + FAIR with only two usable (say P/E is out because of a
loss), or CHEAP + FAIR + EXPENSIVE with all three.

**Options considered.**

| Option | Why not |
|---|---|
| **FAIR** (chosen) | — |
| A fourth band, MIXED | More precise, but a new term for the glossary and for every debater and judge to handle, before there is any evidence that split cases behave differently from FAIR ones |
| Pick a side anyway, e.g. let FCF yield break ties | Calls the stock cheap or expensive on one multiple out of three, with an arbitrary order of priority |
| No overall band | Treats a disagreement as missing data, but nothing is missing: every multiple was computed |

**Why FAIR.** A CHEAP or EXPENSIVE band claims the stock stands out from its own
history. When the multiples disagree, it doesn't clearly stand out, so the band makes
the weaker claim. The per-multiple bands stay in the report, so the debaters still see
the split.

**Consequence.** FAIR now means two things: the multiples agree on FAIR, or they
disagree. One CHEAP plus one FAIR also gives FAIR.

**Revisit** in step 4, if split cases turn out to have different later returns than
agreed-FAIR cases; that would justify MIXED.

#### D10: a band needs two past years and a positive median

**Two usable past years.** With one, the "median" is a single year, so one unusual
year (a one-off charge, a pandemic year) would decide the band. Two is the least that
gives a middle value, and with the current year makes three fiscal years, matching D3.

| Option | Why not |
|---|---|
| 1 past year | One year decides the band |
| **2 past years** (chosen) | — |
| 3 or more | Shuts out younger filers. Changes nothing for MSFT, AVGO, ACN or NFLX, which have five |

Weak spot: with exactly two past years the median is their average, so the band is
less reliable for short histories. Each multiple's `history` shows how many years were
usable.

**Positive median.** The ±20% band is a ratio of current to median. With a zero median
it divides by zero; with a negative one the ratio flips sign and CHEAP would read as
EXPENSIVE. Only FCF yield can hit this, since P/E and EV/EBIT already exclude losses.
An absolute-difference rule for FCF yield was rejected for v1: a second band rule to
maintain for a rare case.

**Negative FCF years stay in the median.** Dropping cash-burning years would make the
history look better than it was. So a company now burning cash, with positive FCF
before, reads EXPENSIVE on FCF yield.

#### D11: share-count fallback and age limit

Decided 2026-12-12 in step 1.6, from the live run on ACN.

**Situation.** ACN's last plain cover-page share count in companyfacts is from a 10-Q of
March 2010: it reports one count per share class, and companyfacts leaves out figures
split by class. With no age limit, a 2026 valuation used the 2010 count.

**Decision.** The current count must come from a filing made on or after the latest
10-K, since it is paired with that 10-K's figures. When a 10-K has no cover count, its
fiscal year's diluted weighted-average shares are used, from the same 10-K.

| Option | Why not |
|---|---|
| Sum the per-class cover counts | companyfacts omits them; it would need the full XBRL filing |
| The fourth quarter's average | Closer to year end, but not every filer tags Q4 in its 10-K |
| **The year's diluted average** (chosen) | — |

**Consequence.** For a company buying back shares the average runs above the year-end
count, so market cap reads a little high: ACN +4.5% against Yahoo. The tag in the audit
trail shows which count was used.

#### D12: past years priced at the same lag

Decided 2026-12-12 by the user, from the step 1.6 live check.

**Situation.** D5 priced each past year on its 10-K's filing day, but the current
multiple pairs the `as_of` price with figures up to a year old. For a company whose
earnings grow, the current multiple was inflated against its own history and the band
leaned EXPENSIVE. Against Yahoo's last-twelve-months P/E, ours ran +92% on AVGO and +29%
on NFLX.

| Option | Why not |
|---|---|
| Last twelve months for the current figures | Needs 10-Q figures, which XBRL reports year-to-date and inconsistently; a larger change |
| **Same lag for history** (chosen) | — |

**Decision.** Let lag = `as_of` − the latest 10-K's filed date. Each past year is priced
at its own filed date + lag. Current and past figures are then equally stale against
their prices. A past date can never pass `as_of`, since every past 10-K was filed before
the latest. On the latest filing day the lag is 0 and this is D5's original rule.

**Consequence.** The comparison is like for like; it is still not last-twelve-months.
Live on 2026-12-12, AVGO still reads EXPENSIVE on all three multiples, now because its
multiples are about twice its own median at the same point in each year, not because of
the method. Last-twelve-months figures remain a possible later step.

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
- C: increment 8 findings, if any change follows (none did; result recorded in the live-check doc)

---

## Step 2 — Insider transactions

Terms (`app/trading/CONTEXT.md`): **Insider report**, **Insider trade**,
**Discretionary trade**, **Plan trade**.

Agreed 2026-12-12 after a look at MSFT's Form 4s for the 12 months to 2026-12-12:
149 filings, of which 29 open-market sales (19 under a 10b5-1 plan) and 2 purchases;
the rest grants, tax withholding and gifts. One purchase was "broker initiated without
the reporting person's direction" and was filed 8 months after the trade.

### Decisions

| # | Decision |
|---|---|
| D13 | Only open-market purchases (code P) and sales (code S) are insider trades. Sales and purchases are split into discretionary and plan (the Form 4's 10b5-1 checkbox). Grants, tax withholding, gifts, option exercises and derivative transactions are counted on one line, never treated as a signal. |
| D14 | Each buy and each discretionary sale is shown with its footnote text. No filtering on footnote wording: phrasing varies by filer, and a reader can judge "broker initiated". |
| D15 | Lookback: Form 4s **filed** in the 12 months up to and including `as_of`. The trade date is shown but never decides inclusion, so a late filing stays invisible until it was public. |
| D16 | Its own analyst, `insider`, built like valuation: no LLM, no cost, runs after `valuation`, its own evidence-pack section, citable as `evidence_ref "insider"`, gaps into `data_gaps`. |
| D17 | Facts only: a headline of counts and dollar totals, then one line per insider trade (a trade is one filing's rows of one kind, D19). No BUYING / SELLING label; whether one predicts anything is for step 4. |
| D18 | Source: the SEC submissions list (`data.sec.gov/submissions/CIK##########.json`, older pages when the window needs them) for Form 4 accessions, then each filing's XML. Same User-Agent as step 1. About 150 requests for MSFT, paced under SEC's limit. |
| D19 | *Added 2026-12-12 after the step 2.6 live check.* An insider trade is **one filing's rows of one kind** (discretionary buy, discretionary sell, plan buy, plan sell), not one row. Filers such as AVGO list one sale as up to 26 rows, one per price bracket: 271 rows were 31 filings, and counting rows made AVGO's headline say 214 discretionary sells where there were 25. The line shows the trade dates, total shares, the average price and the rows' price range. |
| D20 | *Added with D19.* Within a trade, footnotes that differ only in their figures (typically one price-range footnote per row) are shown once, marked with how many there were. Every distinct wording is still shown, so D14's no-filtering rule holds. AVGO's section went from ~45K tokens to ~4.6K with D19 and D20. |
| D21 | *Added with D19.* A trade whose rows draw on more than one holding (e.g. several trusts) shows "mixed holdings" instead of a share of holding: a figure across holdings would be wrong. Rows are one holding when the first row's holding before, less (or plus) every row's shares, is the last row's holding after, within one share. 4 of 105 trades on the four live-check tickers. |

Settled while writing, to check in the PR:

- **Form 4/A is ignored** in v1, as 10-K/A is in step 1; the report counts how many
  were skipped (MSFT: 3 in five years).
- **A row with no price** (rare for P and S) has no dollar value and adds a data gap;
  its shares still count.

### Definitions

| Field | Meaning |
|---|---|
| Value | the rows' shares × price per share, as reported, summed |
| Average price | value ÷ total shares |
| Share of holding | total shares traded ÷ shares held before the first row (its held after + sold, or held after − bought); none for mixed holdings (D21) |
| Role | Director, or the officer title as filed; both when both |
| Plan | the 10b5-1 checkbox (`aff10b5One`) is ticked |

**Headline**, MSFT as of 2026-12-12: "2 discretionary buys ($3.4M) by 2 insiders; 9 discretionary
sells ($27.2M) by 5 insiders; 4 plan sells ($72.1M) by 2 insiders; 142 other
transactions (grants, tax withholding, gifts, exercises)." (Counted per filing, D19; per row
it was 10 and 19 sells.)

### Increments

Every increment is free (no LLM) until 2.8.

1. **Filing list.** Form 4 accessions filed in the window, from the submissions list
   and its older pages. Unit tests on a saved JSON fixture, including a window that
   reaches past "recent".
2. **Form 4 parser.** XML → one `InsiderTransaction` per non-derivative row: person,
   role, trade date, code, shares, price, shares held after, plan flag, footnotes,
   accession, filed date. Fixtures saved from real MSFT filings: Smith's broker-initiated
   buy, a plan sale, a discretionary sale, tax withholding, a director grant.
3. **Domain.** `InsiderReport` and pure functions: classify, headline, share of holding.
   Hand-computed tests.
4. **Look-ahead test.** `as_of` 2025-12-11 excludes Smith's filing (filed 2025-12-12,
   traded 2025-04-23); `as_of` 2025-12-12 includes it.
5. **Audit trail.** The pack section text: headline, then each row with its accession
   and filed date, so any row can be found on SEC's site.
6. **Live check, 4 tickers** (MSFT, AVGO, ACN, NFLX). Note parse failures, filings with
   several owners, rows without a price.
7. **Wire into the pipeline.** Node after `valuation`, `insider` section in
   `evidence.py`, `evidence_ref "insider"`, gaps → `data_gaps`. Tests.
8. **One paid run** (~$0.23, asked first). Judges that bull, bear and synthesis cite the
   insider report correctly.

### How step 2 is judged

| Check | Pass when |
|---|---|
| Rows | The user checks one ticker by hand: every row matches its Form 4 on SEC's site |
| Classification | Every P and S lands in discretionary or plan as its checkbox says; nothing else counts |
| Point in time | No filing dated after `as_of`; look-ahead test passes |
| Pipeline | The paid run cites the report correctly, checked by hand against the checkpointed report |

Whether insider trades predict returns is not judged here; that is step 4.

### PRs

- One PR per increment, each merged on the user's yes before the next starts.

---

## Steps 3–5 (outline)

Each opens with its own design session; the open questions below are where it starts.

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
