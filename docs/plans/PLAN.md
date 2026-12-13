# Plan: from fundamentals to paper trading

**Goal.** A personal multi-agent trading framework, after the TradingAgents layout
(analysts → bull/bear debate → trader → risk team → manager → execution), that ends in
**paper-trading execution with a human approving each order**. Not shared, not advice.

Written to `docs/PROCESS.md`'s Planning and Implementing sections on 2026-12-12 (it was
`docs/plan-valuation-to-paper-trading.md`, PRs #200 and #209). Five phases, called steps
below, each building on the last. Every success criterion is a checkbox, ticked only
with the evidence beside it.

**Status (2026-12-13).** Step 1 done: every criterion ticked (record in
`docs/valuation-live-check-2026-12-12.md`). Step 2 done: every criterion ticked, the
Pipeline check accepted with a caveat carried to step 4 (record in
`docs/insider-live-check-2026-12-12.md`). Step 3 done: every criterion ticked, accepted
by the user with a caveat carried to step 4 (record in
`docs/trader-live-check-2026-12-13.md`): both paid runs chose no trade, a replay closed
the buy path, and the trader has not yet chosen buy live. Step 4 designed with the user on 2026-12-13
(decisions D39–D51, phases 4.1–4.7); not started. Step 5 is outlined and gets its own
design session, which writes its detailed criteria, before it starts.

| Step | What | Status |
|---|---|---|
| 1 | Valuation report, own-history benchmark | Done (PRs #201–#208) |
| 2 | Insider transactions (Form 4) | Done (PRs #209–#212, #226–#234) |
| 3 | Trader: a transaction proposal the risk panel reviews | Done (PR #237) |
| 4 | Track record: score verdicts at 1/3/6 months against QQQ | Designed (D39–D50) |
| 5 | Paper-trading execution, human approves each order | Outline |

Out of scope: social-media sentiment.

Each step: small increments, free checks first, at most one paid run, approved before
it is spent, one PR per increment, each merged on the user's yes before the next starts.
Step 4 is the exception to one paid run: its money is approved stage by stage instead (D49).

Every free test named below runs with `uv run pytest -m "not db" <file>`; the counts are
from 2026-12-12.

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

### Increments and success criteria

Every increment is free (no LLM) until 1.8.

**1.1 Facts port** (PR #201). Fetch companyfacts; pick each concept's value from the
latest 10-K filed on or before `as_of`, plus the previous 5 fiscal years.

- [x] `tests/trading/test_financial_facts_port.py` passes on a saved companyfacts JSON
      fixture (18 tests)

**1.2 Prices at given dates** (PR #202). Closing price on `as_of` and on each historical
filing date, bounded at `as_of`. (`get_price_history` only covers 400 days.)

- [x] `tests/trading/test_price_data_port.py` passes, including no price after `as_of`
      (15 tests)

**1.3 Domain** (PR #203). `ValuationReport` type and pure functions: multiples, median,
band.

- [x] `tests/trading/test_valuation.py` passes with hand-computed values, including the
      not-meaningful and insufficient-data cases, D9 and D10 (24 tests)

**1.4 Look-ahead test** (PR #204).

- [x] `tests/trading/test_valuation_lookahead.py` passes (6 tests): one day before a
      10-K's filed date the report uses the previous year's figures; on the filing day,
      the new 10-K; nothing in the report is dated after `as_of`; past years priced at
      the same lag (D12)

**1.5 Audit trail and check sheet** (PR #205). The report shows each input with its tag,
accession and filed date, and each price with its date and source.

- [x] `tests/trading/test_valuation_audit.py` passes (23 tests)
- [x] `uv run python -m scripts.build_valuation_check_sheet MSFT AVGO ACN NFLX --as-of
      2026-12-12` writes one CSV per ticker to `data/valuation-check/`, with the multiples
      as spreadsheet formulas beside the report's values

**1.6 Live check, 4 tickers** (MSFT, AVGO, ACN, NFLX; PR #206). Fix tag lists where
needed.

- [x] All four tickers have every input for all six years, with no gaps (after the
      total-debt, `ProfitLoss` and D11 fixes)
- [x] Market cap, EV and P/E compared with Yahoo on the same day; each gap over 25%
      (AVGO and NFLX P/E) has a written explanation
      (`docs/valuation-live-check-2026-12-12.md`)

**1.7 Wire into the pipeline** (PR #207). Node after `technical`, `valuation` section in
`evidence.py`, insufficient data → `data_gaps`.

- [x] `tests/trading/test_valuation_node.py` passes (11 tests)
- [x] `test_valuation_report_survives_msgpack_roundtrip` in
      `tests/trading/test_checkpoint_roundtrip.py` passes

**1.8 One paid run** (~$0.14 planned, asked first; PR #208). Judges only that bull, bear
and synthesis cite the valuation report's figures correctly and the grounding check
flags none.

- [x] Approved before it ran; cost $0.226 against a $0.60 cap (MSFT, `as_of`
      2026-12-12, thread `valuation-check-msft-2026-12-12-retry`)
- [x] Bull, bear and synthesis each cite a pack row that matches the report loaded from
      the run's checkpoint, checked by hand
- [x] The debate's grounding check flags 0 figures

### How step 1 is judged

- [x] **Inputs.** The user checks one ticker by hand: every input matches its 10-K
      exactly. Done 2026-12-12 on MSFT FY2026 against 10-K `0001193125-26-323660`.
- [x] **Arithmetic.** The check-sheet formulas reproduce the report's multiples. On
      2026-12-12 the formulas in all four CSVs were evaluated: 72 multiples (4 tickers ×
      6 years × 3), all equal to the report's values.
- [x] **Point in time.** No input is dated after `as_of`; the look-ahead tests (1.4) pass.
- [x] **Outside comparison.** Every gap over 25% has a written explanation (1.6).
- [x] **Pipeline.** The paid run cites the report correctly, with no grounding flags
      (1.8).

Whether CHEAP *predicts* anything is not judged here; that is step 4.

### PRs

One per increment, #201–#208. No code change followed the paid run; its result is in
the live-check doc.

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
| D14 | Each buy and each discretionary sale is shown with its footnote text. No filtering on footnote wording: phrasing varies by filer, and a reader can judge "broker initiated". *Narrowed by D22:* a short, written list of phrases now decides one kind. |
| D15 | Lookback: Form 4s **filed** in the 12 months up to and including `as_of`. The trade date is shown but never decides inclusion, so a late filing stays invisible until it was public. |
| D16 | Its own analyst, `insider`, built like valuation: no LLM, no cost, runs after `valuation`, its own evidence-pack section, citable as `evidence_ref "insider"`, gaps into `data_gaps`. |
| D17 | Facts only: a headline of counts and dollar totals, then one line per insider trade (a trade is one filing's rows of one kind, D19). No BUYING / SELLING label; whether one predicts anything is for step 4. |
| D18 | Source: the SEC submissions list (`data.sec.gov/submissions/CIK##########.json`, older pages when the window needs them) for Form 4 accessions, then each filing's XML. Same User-Agent as step 1. About 150 requests for MSFT, paced under SEC's limit. |
| D19 | *Added 2026-12-12 after the step 2.6 live check.* An insider trade is **one filing's rows of one kind** (discretionary buy, discretionary sell, plan buy, plan sell), not one row. Filers such as AVGO list one sale as up to 26 rows, one per price bracket: 271 rows were 31 filings, and counting rows made AVGO's headline say 214 discretionary sells where there were 25. The line shows the trade dates, total shares, the average price and the rows' price range. |
| D20 | *Added with D19.* Within a trade, footnotes that differ only in their figures (typically one price-range footnote per row) are shown once, marked with how many there were. Every distinct wording is still shown, so D14's no-filtering rule holds. AVGO's section went from ~45K tokens to ~4.6K with D19 and D20. |
| D21 | *Added with D19.* A trade whose rows draw on more than one holding (e.g. several trusts) shows "mixed holdings" instead of a share of holding: a figure across holdings would be wrong. Rows are one holding when the first row's holding before, less (or plus) every row's shares, is the last row's holding after, within one share. 4 of 105 trades on the four live-check tickers. *Retired by D23:* a share measured against every holding needs no single sequence. |
| D22 | *Added 2026-12-13 from the user's hand check of MSFT.* A P or S row is an **undirected** buy or sell when one of its own footnotes says the insider did not decide it: "broker initiated" (or "broker-initiated"), "without the reporting person's direction" or "knowledge", or "to cover (withholding) tax". Undirected trades get their own headline lines, after plan sells, and keep their footnotes. Settles the open tax-cover question: AVGO's 9 tax-cover sales ($115.4M) are undirected. The remarks alone never decide it: they speak for the whole filing. Checked on the four tickers' 622 filings: the phrases match only Smith's 3 rows and AVGO's 180 tax-cover rows. |
| D23 | *Added with D22.* **Share of holdings** is shares traded ÷ every holding of the security the filing lists, direct and indirect, just before the trade's first row. A holding with a row at or after it counts that row's holding before; one with rows only earlier, its last row's holding after; one listed with no transaction, as listed. Indirect holdings are told apart by name and footnote ids, since filers name several trusts "See Footnote". Nadella 8.6% (15.1% direct alone), Stanton 6.1% (6.3%). |
| D24 | *Added with D22.* The price range is the trades' own, from the filers' "prices ranging from $X to $Y" footnotes when every row has one; else the rows' prices, labelled "row prices". Each row's price is already a weighted average, so the rows' range understated it: Hood's 2026-11-09 sale ran $543.78 to $545.20, its rows $544.24 to $544.95. |
| D25 | *Added with D22.* A trade is marked **check by hand** when it was filed more than 2 business days after its first trade date (the Form 4 deadline), or a footnote or the remarks mention Section 16(b) or short-swing profit. The phrase list of D22 cannot catch every wording; a broker error typically shows both signs. The line states the days, never "late": holidays are not counted out, so a filing over one can be flagged when it was on time (AVGO's two flags, over New Year and Christmas). |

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
| Share of holdings | total shares traded ÷ every holding of the security the filing lists, just before the trade's first row (D23) |
| Price range | the trades' lowest and highest prices from the range footnotes, else the rows' prices, labelled (D24) |
| Role | Director, or the officer title as filed; both when both |
| Plan | the 10b5-1 checkbox (`aff10b5One`) is ticked |

**Headline**, MSFT as of 2026-12-12: "1 discretionary buy ($2.0M) by 1 insider; 8
discretionary sells ($25.5M) by 4 insiders; 4 plan sells ($72.1M) by 2 insiders; 1 undirected
buy ($1.5M) by 1 insider; 1 undirected sell ($1.7M) by 1 insider; 142 other transactions
(grants, tax withholding, gifts, exercises)." (Counted per filing, D19; per row it was 10 and
19 sells. Before D22, Smith's broker trades made it 2 buys and 9 sells.)

### Increments and success criteria

Every increment is free (no LLM) until 2.8.

**2.1 Filing list** (PR #210). Form 4 accessions filed in the window, from the
submissions list and its older pages.

- [x] `tests/trading/test_insider_filings_port.py` passes on pages in the submissions
      API's shape, including a window that reaches past "recent" and 4/A kept apart
      (6 tests)

**2.2 Form 4 parser** (PR #211). XML → one `InsiderTransaction` per non-derivative row:
person, role, trade date, code, shares, price, shares held after, plan flag, footnotes,
accession, filed date.

- [x] `tests/trading/test_form4_port.py` passes (13 tests) on fixtures saved from real
      MSFT filings in `tests/trading/fixtures/form4/`: Smith's broker-initiated buy, a
      plan sale, a discretionary sale, tax withholding, a director award, and a
      holding-only filing

**2.3 Domain** (PR #212; regrouped per filing in PR #228, D19–D21). `InsiderReport` and
pure functions: classify, headline, share of holding.

- [x] `tests/trading/test_insider_report.py` passes with hand-computed values (36 tests)
- [x] `uv run python -m scripts.show_insider_report MSFT --as-of 2026-12-12` printed the
      headline of the time word for word (rerun 2026-12-12; 2.9 changed it to the one above)

**2.4 Look-ahead test** (PR #226).

- [x] `tests/trading/test_insider_lookahead.py` passes (3 tests): `as_of` 2025-12-11
      excludes Smith's filing (filed 2025-12-12, traded 2025-04-23); `as_of` 2025-12-12
      includes it; nothing in the report was filed after `as_of`
- [x] Live: `show_insider_report MSFT --as-of 2025-12-11` shows "0 discretionary buys"
      (rerun 2026-12-12)

**2.5 Audit trail** (PR #227). The pack section text: headline, then each trade with its
accession and filed date, so any row can be found on SEC's site.

- [x] `tests/trading/test_insider_audit.py` passes (14 tests)

**2.6 Live check, 4 tickers** (MSFT, AVGO, ACN, NFLX; PR #229). Note parse failures,
filings with several owners, rows without a price.

- [x] All four noted in `docs/insider-live-check-2026-12-12.md`: 0 parse failures, 0
      filings with several owners, 0 P/S rows without a price
- [x] Every section fits a pack: about 1.6K to 4.6K tokens after D19–D21 (AVGO was ~45K)

**2.7 Wire into the pipeline** (PR #230). Node after `valuation`, `insider` section in
`evidence.py`, `evidence_ref "insider"`, gaps → `data_gaps`.

- [x] `tests/trading/test_insider_node.py` passes (12 tests)
- [x] `test_insider_report_survives_msgpack_roundtrip` and
      `test_every_domain_type_reachable_from_trading_state_is_registered` pass
- [x] Live, no LLM: the MSFT node gave 15 trades, 0 gaps, and the pack order
      fundamentals → technical → valuation → insider → news

**2.8 Paid runs** (~$0.25 per run, each asked first). Judges that bull, bear and synthesis
cite the insider report correctly.

- [x] Each approved before it ran: MSFT $0.229 and ACN $0.219, each against a $0.60 cap
      (`as_of` 2026-12-12, threads `insider-check-msft-2026-12-12` and
      `insider-check-acn-2026-12-12`)
- [x] The insider section is in the debate, risk and research packs rebuilt from each
      run's checkpoint
- [x] Nothing said about insiders is wrong, checked by hand against the `InsiderReport`
      loaded from the checkpoint: one statement in two runs (ACN's bull: "recent
      director and CEO purchases"), correct; ACN's insider gap reached the memo as stated
- [ ] A claim cites `insider` with a quote that matches the report. **Not exercised:** 0
      of 58 debate claims and 0 of 10 risk factors cited it. Waived by the user on
      2026-12-13 and carried to step 4 (see Pipeline below). *First exercised in step 4:
      NFLX's rerun quoted the report correctly (4.7)*
- [x] Results written up in `docs/insider-live-check-2026-12-12.md`

**2.9 Hand-check fixes** (D22–D25, from the user's check of MSFT on 2026-12-13). Undirected
trades, share of every holding, the trades' own price range, and trades to check by hand.

- [x] `tests/trading/test_insider_report.py` (56), `test_insider_audit.py` (19) and
      `test_form4_port.py` (19) pass, with hand-computed values from the user's check:
      Stanton 5,000 ÷ 82,527, Nadella 86,525 ÷ 1,004,751.534, Samueli 781,967 ÷ 85,559,569
      (new fixtures `buy-with-trust-holding`, `plan-sale-with-grats`, `plan-sale-from-trusts`)
- [x] Each new rule broken on purpose fails a test: 24 of 24 mutations caught
- [x] Live, MSFT as of 2026-12-12: the headline above, matching the user's table; Smith's
      buy and both sells undirected and marked "check by hand: filed 233 (226) days after
      the trade (deadline 2 business days); mentions Section 16(b)"; Hood's and Nadella's
      ranges equal the user's table; Nadella 8.6%, Stanton 6.1%
- [x] Live on all four tickers, every share of holdings agrees within 0.1 point with a
      second formula (every holding's last amount, plus shares sold), except NFLX Barton,
      who exercised options between his two sales; measured before the first sale, as
      D23 says, 1,440 ÷ 3,980 = 36.2%
- [x] AVGO: 9 undirected sells ($115.4M); its 2 check-by-hand flags fall over New Year
      and Christmas, as D25 warns
- [x] Every section still fits a pack: MSFT ~2.0K tokens, AVGO ~4.8K, ACN ~1.7K, NFLX ~2.7K

### How step 2 is judged

- [x] **Rows.** The user checks one ticker by hand: every row matches its Form 4 on
      SEC's site. Done 2026-12-13 on MSFT: names, dates, shares, prices, averages, values
      and totals of the 15 trades in 14 filings match; the four problems it found are
      fixed in 2.9 (D22–D25). Smith's 10b5-1 box is unticked: `<aff10b5One>0</aff10b5One>`.
- [x] **Classification.** Every P and S lands in undirected, plan or discretionary as its
      footnotes and checkbox say; nothing else counts
      (`test_the_10b5_1_box_decides_plan_or_discretionary`,
      `test_a_footnote_saying_the_insider_did_not_decide_makes_the_trade_undirected`,
      `test_other_codes_are_not_insider_trades`).
- [x] **Point in time.** No filing dated after `as_of`; the look-ahead tests (2.4) pass.
- [x] **Pipeline.** The paid run cites the report correctly, checked by hand against
      the checkpointed report (2.8). Accepted by the user on 2026-12-13 **with a
      caveat**: in two runs nothing said about insiders was wrong and the report's gap
      reached the memo, but no claim quoted the report, so a quoted insider figure has
      never been checked. Both runs also came before 2.9. Carried to step 4.
- [x] **Tax-cover sales decided.** Undirected (D22), agreed 2026-12-13: AVGO's 9
      tax-cover sales ($115.4M) are no longer counted as discretionary.

Whether insider trades predict returns is not judged here; that is step 4.

### PRs

One per increment, each merged on the user's yes before the next starts: #210–#212,
#226–#230 (#228 is D19–D21), #231–#232 (docs), and 2.9's.

---

## Steps 3–5

Each opens with its own design session; the open questions below are where it starts.
That session splits the step into increments and writes each one's detailed success
criteria here. The criteria listed now follow from what is already agreed.

### Step 3 — Trader

Terms (`app/trading/CONTEXT.md`): **Transaction proposal**, **Manager's ruling**.

Designed with the user on 2026-12-13. Today the risk panel argues over the debate and the
Risk Judge picks buy, sell or hold; nobody proposes a concrete trade. Step 3 adds a trader
between the debate and the risk panel, as in the TradingAgents layout.

The memo was built to avoid actionable advice: `decision_memo.py` says the architecture
"deliberately excludes trade execution and any fund-manager agent", and `suggested_strategy`
was renamed `watch_items` for that reason. Steps 3–5 reverse that on purpose; it is the
plan's goal. The memo stays for the user's own use (paper trading, each order approved).

#### Decisions

| # | Decision |
|---|---|
| D26 | Order: debate → **Research Manager** (moved up from synthesis; it already reads only the debate) → **trader** → risk panel → **Risk Judge**, now the manager who rules on the proposal. The Research Manager then runs once a run instead of once per sample. |
| D27 | Long only. A proposal is **buy** (open or add), **sell** (close any position held), or **no trade**. No short selling. |
| D28 | The trader model chooses only the side and gives its reasons, citing debate claims as `[C:id]`. Python computes every number. |
| D29 | Size, volatility-scaled: risk 1% of the portfolio per trade; stop at 2 × ATR(14) below the entry; size = 1% ÷ (stop distance ÷ entry), capped at 10% of the portfolio. |
| D30 | Size is a percent of the portfolio. Dollars and share counts come in step 5, from the paper account. |
| D31 | Entry reference: the `as_of` close. The only exit price is the stop; no take-profit. Horizon: 3 months; a later run's verdict can close the position sooner. |
| D32 | The manager's ruling is one of **approve**, **halve** (the size) or **reject**, chosen from that closed list. Python applies it; the model writes no size. |
| D33 | The ruling is the majority of the Risk Judge's 5 samples. No majority: no trade, verdict UNRESOLVED, with the split shown. |
| D34 | The trader reads the Research Manager's bull case, bear case and thesis, and the debate's claims. Not the evidence pack. |
| D35 | The proposal goes at the top of the risk panel's pack, and the panel's prompt asks it to review that proposal: its size, stop and horizon. Nothing else about the panel changes. |
| D36 | ATR(14) joins the technical report's indicators and the pack. When it cannot be computed (short history, no technical report), a buy has no size: the proposal is **no trade**, with a data gap saying why. |
| D37 | Until step 5 there are no positions: a sell means "close any position held" and has no size, stop or horizon ("not applicable"). |
| D38 | The memo gains a **proposal** section: side, size, entry reference, stop, horizon, the manager's ruling and the final size. `verdict` stays the final side after the ruling: buy, sell, hold (no trade or rejected) or unresolved, so step 4 scores it as now. |

**Expected sizes**, measured 2026-12-12 (ATR from prices only, free):

| Ticker | ATR ÷ close | Stop below entry | 1% ÷ stop | Size |
|---|---|---|---|---|
| MSFT | 3.62% | 7.24% | 13.8% | 10% (cap) |
| AVGO | 5.50% | 10.99% | 9.1% | 9.1% |
| ACN | 4.49% | 8.99% | 11.1% | 10% (cap) |
| NFLX | 3.29% | 6.57% | 15.2% | 10% (cap) |
| ASML | 4.67% | 9.34% | 10.7% | 10% (cap) |
| FIG | 7.26% | 14.51% | 6.9% | 6.9% |

The cap binds for most large caps at today's volatility; the rule shrinks only volatile
names. Kept as agreed; step 4's results can revisit it.

**Settled while building** (2026-12-13), within the decisions above:

- A sell has no size, so halving it leaves it a sell; rejecting it gives hold.
- A no-trade proposal is hold whatever the ruling, even with no majority: there is
  nothing to rule on, so UNRESOLVED applies only to a buy or a sell.
- The majority counts the samples actually taken, as the verdict vote did: 2 of 3
  survivors is a majority, 2 of 4 is not.
- `verdict_samples` still lists each sample's verdict, so step 4 scores as before;
  `ruling_samples` lists the rulings. The agreement figure, shown as "Ruling agreement",
  counts the rulings, since they are what the vote decides.
- The trader runs in every run, `--only` included; a buy with no technical report is
  no trade with a gap. Its model is `TRADING_TRADER_MODEL`, falling back to
  `LLM_CLAUDE_MODEL`.
- Tests now refuse any non-local connection: one test had reached the real Research
  Manager and trader (97 calls, about $0.024) before its stubs were added.

#### Phases and success criteria

Built in order without stopping, per `docs/PROCESS.md`: one branch, a commit per phase, one
PR at the end, merged on the user's yes. Every phase is free (stub models in tests) until
3.6, whose paid run is asked first.

**3.1 Domain: ATR and the proposal.** ATR(14) in `compute_indicators`;
`TransactionProposal` and pure functions: size a buy (D29–D31, D36), the sell and
no-trade cases (D37), apply a ruling (D32), combine 5 rulings (D33).

- [x] ATR(14) in `TechnicalIndicators`, `compute_indicators` and the technical pack text
      (a computed relation: "ATR(14) ... is 15.93 (3.62% of the last close)"); bars of one
      constant range give that range, and the fixture matches an independent Wilder ATR
      to 1e-4 (`test_technical_indicators.py`)
- [x] Sizing tests with hand-computed values: MSFT's figures above give stop about $408.05
      (439.91 − 2 × 15.93) and size 10% (cap); a volatile case below the cap
- [x] No ATR, or no technical report: a buy becomes no trade, with a data gap naming why
- [x] A sell has side "sell" and no size, stop or horizon
- [x] Rulings: approve keeps the size, halve halves it, reject gives no trade
- [x] Combining: 3 of 5 decides; 2-2-1 gives no majority → UNRESOLVED, with the split
- [x] Every rule broken on purpose fails a test: 14 of 14 mutations caught
      (`test_proposal.py`, 18 tests)

**3.2 The Research Manager moves before the risk panel (D26).** A `research_manager`
node after the debate puts its output in state; synthesis reads it from state instead
of calling it per sample.

- [x] Graph order test: debate → research_manager → … → synthesizer; its incoming edge is
      guarded like every LLM node's
- [x] With stub models, the Research Manager is called once per run, not once per sample
      (1 call, 5 samples, each reading it from state; its cost event reaches the ledger once)
- [x] The memo's bull case, bear case and research thesis are unchanged in content and
      source (existing synthesis tests pass)
- [x] The output survives a msgpack checkpoint round trip; the allowlist test passes.
      5 of 5 mutations caught

**3.3 The trader (D27, D28, D34).** A `trader` node after the Research Manager: one model
call returns a side and its reasons; Python builds the `TransactionProposal` from the
technical report.

- [x] The tool schema offers only buy, sell and no trade, and no numeric field
- [x] With a stub model: the node puts a proposal in state whose numbers equal 3.1's
      functions on the technical report; reasons citing an unknown `[C:id]` are rejected
      and retried as the Research Manager's are
- [x] The trader's prompt holds the Research Manager's output and the claims, and not
      the evidence pack
- [x] Its cost is logged as a `trading-trader` cost event and counts toward the run's cap
      (a cap the trader's cost crosses aborts the run before the risk panel)
- [x] The proposal survives a checkpoint round trip; `--only` runs without the trader
      still finish, with "no proposal" stated as a gap. Built: the trader runs in every
      run, `--only` included, so an `--only fundamentals` buy becomes no trade with "the buy
      cannot be sized: no technical report" in the memo's gaps; a state with no proposal
      says "no proposal: the trader did not run". Unbacked numbers in the reasons are a
      gap, as in the Research Manager's cases. Model role `TRADING_TRADER_MODEL`. 9 of 9
      mutations caught (`test_trader_port.py`, 11 tests)

**3.4 The risk panel reviews the proposal (D35).** The proposal's text goes at the top
of the risk pack; the panel's prompt asks it to review that proposal.

- [x] `build_risk_evidence_pack` opens with the proposal; a test pins its text (and
      "none — the trader did not run" when there is none)
- [x] The risk panel's prompt names the proposal's size, stop and horizon as what it
      reviews; the debate and grounding rules are unchanged (existing tests pass)
- [x] A factor may cite the proposal (`evidence_ref "proposal"`), and its quote is
      checked against the proposal text like any other report; a figure from the proposal
      is not an unbacked number. 8 of 8 mutations caught

**3.5 The manager rules; the memo shows it (D32, D33, D38).** The Risk Judge's payload
gains a ruling from the closed list; the 5 samples' rulings combine as D33 says; the
memo gains its proposal section.

- [x] The Risk Judge's tool schema offers only approve, halve and reject (and no verdict
      or number)
- [x] With stub models: approve ×5 gives the proposal's size; halve ×3 gives half;
      reject ×3 gives verdict hold; a 2-2-1 split gives UNRESOLVED and shows the split
- [x] `verdict` equals the final side: buy (approved or halved), sell, hold, unresolved
- [x] The memo's markdown shows the proposal section; the vault file and the API
      response carry it
- [x] A full graph run with stub models goes from analysts to memo with a proposal
      (prices stubbed at the vendor: ATR 2.00, stop 96.00, size capped at 10%, approved).
      13 of 13 mutations caught (`test_manager_ruling.py`)
- [x] `npm run check` passes: 1372 passed, coverage 84.68%

**3.6 Free live check, then one paid run.**

- [x] Free: ATR(14) from the price data equals an independent computation on all six
      tickers above; each proposal's size equals the table above for its `as_of` (within
      1e-14; `docs/trader-live-check-2026-12-13.md`, `scripts/trader_atr_check.py`)
- [x] Paid, asked first: one MSFT run as of 2026-12-12, ~$0.25, cap $0.60. Ran
      2026-12-13: completed, $0.162, 454 s; the trader chose no trade, approved 5 of 5
      A second run on ACN, approved after: $0.168, 538 s, also no trade, approved 5 of 5
- [x] The proposal's numbers match the checkpointed technical report, checked by hand.
      Both runs' proposals were no trade, with no numbers; a replay of the risk panel and
      manager on ACN with Python's buy (approved, $0.034) shows 10%, stop 217.46, as the
      report's close 238.93 and ATR 10.7356 give
- [x] The risk panel's turns address the proposal (at least one factor or argument
      names its size, stop or horizon). On the runs' no trade, 6 of 9 turns name it; on
      the replayed buy, 8 of 9 name its stop or horizon. None discusses the size
- [x] The manager's ruling is applied as D32–D33 say, checked against the samples:
      approve ×5 on no trade gives hold; on the replayed buy, halve 4 to 1 gives buy 5%
- [x] Result written up in `docs/trader-live-check-2026-12-13.md`; plan ticked; STATUS
      updated; `npm run check` passes and its result is reported. Caveat: the trader has
      not chosen buy in a live run; its buy is replayed, not chosen

### Step 4 — Track record

Terms (`app/trading/CONTEXT.md`): **Live run**, **Backdated run**, **Track record**,
**Benchmark**, **Excess return**.

Designed with the user on 2026-12-13. Every finished decision memo is logged; each is
scored by its excess return over QQQ at 1, 3 and 6 months. This is still a proof of
concept that may need code fixes along the way, so a two-run pilot comes before any other
paid run (D51).

A backdated run cuts every data source off at `as_of`, but not the models' memory, nor
news article bodies (known gap #1): a model may know what happened after `as_of`. So
backdated runs test the look-ahead checks and the pipeline, and give an upper bound;
only live runs decide step 5's bar.

#### Decisions

| # | Decision |
|---|---|
| D39 | Live runs decide step 5's bar. Backdated runs test the look-ahead checks and give an early score labelled an upper bound; they never count toward the bar. |
| D40 | Benchmark: QQQ. Returns use adjusted closes, for the ticker and QQQ alike, so splits and dividends count. |
| D41 | Every finished memo is scored by its excess return. A verdict is judged by order: buys' excess returns should beat holds', and holds' beat sells'. UNRESOLVED is counted, not scored. The proposal is not simulated as a trade (stop, horizon) in step 4. |
| D42 | The track record is `docs/track-record.jsonl`, tracked in git: the runner appends one line per finished memo with ticker, `as_of`, run time, thread id, verdict, ruling, proposal, the `as_of` close, the models, the git commit it ran on, and live or backdated. Aborted runs are not logged. Scores are computed by a script each time, never stored. |
| D43 | Tickers: the six watchlist names (AVGO, ACN, MSFT, NFLX, ASML, FIG) are the scope. While this is a proof of concept, runs use the pilot's two, MSFT and NFLX (D44, D51). |
| D44 | Live runs: one batch a month, run the first weekend after month end with `as_of` the last close, by a script started on the user's yes. No scheduler: a scheduled job would spend without asking. Batches start in January with MSFT and NFLX; the other four join only when the user says the code is stable. More tickers bring the bar (D50) closer: with 1 memo in 3 a buy, 2 tickers reach 8 buys after about 12 batches, 6 after about 4. *AVGO added 2026-12-13 by the user, to bring the bar closer: one live run as of 2026-12-11 (the last close), then in every batch from January. Its window overlaps January's AVGO entry by about three weeks, as step 3's MSFT entry as of 2026-12-12 overlaps MSFT's.* |
| D45 | Backdated runs: 11, the six tickers as of 2026-06-12 and five as of 2026-03-13. FIG is left out of March: it listed on 2025-07-31 and has 156 bars by then, short of the 210 the 200-day SMA needs (219 by June). After a free probe of how far back Finnhub's news goes, and after the pilot (D51), which is two of the 11. *Skipped after the pilot, 2026-12-13, by the user: only the pilot's two ran. No other ticker is planned, and backdated scores are only an upper bound (D39).* |
| D46 | Horizons: 21, 63 and 126 trading days after the `as_of` close, counted on QQQ's bars. 63 (3 months, as D31's horizon) decides; 21 and 126 are reported. |
| D47 | The models stay fixed while the record builds. Each entry records its models; a change starts a series scored apart. A code fix is told apart by the entry's git commit. |
| D51 | *Added 2026-12-13, as a proof of concept.* Pilot first: MSFT and NFLX as of 2026-06-12, 2 runs, before any other paid run. MSFT is the baseline (warm corpus, measured cost, Form 4s). NFLX has no filings in the corpus, so it tests fetching them from EDGAR, and its 10-for-1 split (November 2025) falls inside the price window. Every horizon is reached for 2026-06-12: its 126th trading day was 2026-12-11. The pilot's fixes land before the other 9 backdated runs are asked. |
| D48 | Backfill: step 3's two paid runs (MSFT and ACN as of 2026-12-12, current pipeline) join the record as live runs. The three older vault memos, made before the trader existed, do not. |
| D49 | Money is approved stage by stage, replacing the one-paid-run rule for step 4: $1 for the pilot (its $0.48 and one repeat after a fix), approved 2026-12-13. After the pilot the user decides on the other 9 backdated runs; each month's live batch is asked on its own with its count and cost. *Replaced a $10 ceiling for the whole step the same day: a ceiling set up front does not fit a proof of concept.* |
| D50 | The bar, written before any score is read. Over live memos with a 63-day score: at least 8 buys; buys' mean excess return above 0; and above holds' mean. Read once 8 live buys have 63-day scores; the scoring report shows the count after each batch. Until then it is not readable, and widening the tickers is the way to reach it sooner. Step 5 waits for the bar. |

**Costs by stage**, from the December cost log (2026-12-13). Only the pilot is approved:

| Stage | Runs | Estimate |
|---|---|---|
| Pilot (D51), approved $1 | 2 + 2 repeated | Measured: MSFT $0.149, NFLX's first run $0.151; repeated $0.145 + $0.152; $0.595 in all |
| The other 9 backdated (D45): skipped by the user after the pilot | 0 | $0 |
| Research Manager replay on MSFT (4.7), approved | 1 | Measured: $0.034 |
| AVGO's first live run as of 2026-12-11 (4.7), approved | 1 | Measured: $0.188 |
| A live batch, MSFT, NFLX and AVGO, each month asked | 3 | $0.49 (MSFT and NFLX $0.30 measured, AVGO $0.188) |
| A live batch, all six, once the user widens it | 6 | $1.02 (FIG's first run $0.50 if it has not run yet) |
| Look-ahead test, news probe, scoring, QQQ prices | none | $0 |

A warm run is measured: MSFT $0.162, ACN $0.168, of which fundamentals $0.110 and
$0.123. NFLX and FIG have no filings in the corpus, so their first runs fetch them from
EDGAR; NFLX's first fundamentals run cost $0.255 in August, so its first run is about
$0.31 (the rest of a run is about $0.05), and FIG's is allowed $0.50. Every run keeps its $0.60 cap. ASML files no Form 4s (a foreign issuer), so
its insider report is always empty.

#### Phases and success criteria

Built in order without stopping, per `docs/PROCESS.md`: one branch, a commit per phase,
one PR, merged on the user's yes after the pilot (4.5) and its fixes. Phases 4.1–4.4 are
free (stub models, stubbed vendors); 4.5–4.7 spend, each batch asked first; 4.6 and 4.7
come in their own PRs. Step 4 stays in progress until the bar is read (4.7).

**4.1 The track record.** A `TrackRecordEntry` built from a finished run's state; the
runner appends it; step 3's two runs are backfilled.

- [x] A test builds an entry from a stub run's state: every field of D42; the `as_of`
      close equals the technical report's last close (`test_track_record.py`, 20 tests)
- [x] Live or backdated: live when no close exists after `as_of` at run time (a Saturday
      run with `as_of` the Friday is live; with `as_of` the Thursday, backdated); tests
      for both, and for a run on a market holiday (Thanksgiving 2026)
- [x] A finished run appends exactly one line, parsed back to an equal entry; an aborted
      run appends nothing; a run over the cost cap appends nothing; nor does a replayed
      or refused one
- [x] Backfill: `docs/track-record.jsonl` holds two lines, MSFT and ACN as of 2026-12-12,
      both live, verdict hold, each close equal to its checkpointed technical report's
      (threads `trader-check-msft-2026-12-12`, `trader-check-acn-2026-12-12`): 439.91
      and 238.93, commits `32ad192fc381` and `8f16928d1ce1`
      (`scripts/backfill_track_record.py`)
- [x] Every rule broken on purpose fails a test: 11 of 11 mutations caught

Settled while building: the CLI appends the entry, through the runner's
`record_finished_run`; the API does not, since paid runs go through the CLI and the
batch script. The commit is read before the run starts (another session can switch the
checkout mid-run), and "-dirty" marks uncommitted changes to tracked files. `models`
maps each node to the model its cost events name. Live or backdated is judged against
QQQ's last bar on the day the entry is logged.

**4.2 Scoring.** Pure functions for excess return and the bar, and a script that
fetches adjusted closes and prints the report.

- [x] Excess return from hand-computed values: the ticker 100 → 110 and QQQ 100 → 105
      over 63 trading days gives +5.0 points (10% − 5%); a horizon not yet reached gives
      no score, not zero (`test_scoring.py`, 17 tests)
- [x] Horizons count QQQ's trading days: an `as_of` on a weekend or holiday starts from
      the last close on or before it
- [x] The bar (D50) from hand-built records: 7 buys gives "not readable"; 8 buys with
      buys' mean above 0 and above holds' passes; buys above 0 but below holds fails;
      backdated entries that would pass are never counted; series with different models
      are scored apart
- [x] The report prints, per series and per kind (live, backdated): counts by verdict,
      mean excess return by verdict at 21/63/126 days, the buy count, and the bar as
      pass, fail or not readable. Backdated scores carry "upper bound, not evidence"
- [x] Run on the two backfilled entries (free): the 21-day scores are not reached yet
      and the report says so
- [x] Every rule broken on purpose fails a test: 13 of 13 mutations caught

Settled while building: with no scored hold to compare against, the bar is not readable.
UNRESOLVED memos are listed with their count only. Series are told apart by the whole
node-to-model map. `scripts/score_track_record.py` prints the report; on the two
backfilled entries it shows each horizon "not reached" and the bar "not readable, 0 of 8
buys scored at 63 days".

**4.3 Look-ahead.** A free test that the run sees nothing after `as_of`, a checkpoint
audit, and a probe of Finnhub's news history.

- [x] With stub vendors that serve prices, filings, Form 4s and news dated after
      `as_of`, a stub-model run's state holds nothing dated after `as_of`; removing any
      one source's bound fails the test. Built as each source's own bound, removed one at
      a time against the whole free suite: 13 of 16 mutations caught. Caught: news;
      Form 4s; 10-K facts and shares; the research tools' `filed_before` and its clamp;
      the price filter in both vendor helpers and the last-resort check behind it; the
      valuation close "on or before" and its refusal of later dates. Missed, three
      request-side bounds (yfinance's and Finnhub's `end`, valuation's `end`): each has
      the filter or the "on or before" behind it, which the suite does pin, so dropping
      one alone lets no later bar through
- [x] `scripts/audit_lookahead.py THREAD` prints the latest date of every price bar,
      filing, Form 4 and article in a checkpoint; run on step 3's MSFT checkpoint (free)
      every date is on or before 2026-12-12. Built as a walk over the whole state, so a
      source added later is audited too (`test_lookahead_audit.py`, 6 tests). Price bars
      are not kept in state, so prices are checked as the technical report's last close
      against the vendor's close on `as_of`. MSFT: latest Form 4 2026-11-12, article
      2026-12-12, last close 439.91 = the vendor's on 2026-12-11; ACN the same (Form 4
      2026-11-05, close 238.93). Both PASS
- [x] Free probe: Finnhub company news for MSFT in the 14 days before 2026-03-13 and
      before 2026-06-12 returns articles, counted. Run for all six tickers: every window
      has articles, as many as the live date's (MSFT 242 and 249, against 248 on
      2026-12-12; FIG the fewest, 29 and 20). MSFT and AVGO hit the vendor's cap of
      about 250 and cover 3 to 9 days, as live runs do (known gap #3). D45's dates stand

**4.4 The batch script.** `scripts/run_batch.py --as-of DATE [TICKERS]` runs each ticker
in turn with a $0.60 cap and logs each finished memo.

- [x] With a stub runner: six tickers give six runs in order; a failed run is reported
      and the batch goes on; the total cost is printed (`test_batch.py`, 7 tests)
- [x] `--dry` names each run and its estimated cost and calls nothing: the six tickers
      as of 2026-12-31 print about $1.0 ($1.02, plus up to $0.33 for each ticker whose
      filings are not in the corpus yet)
- [x] `npm run check` passes: 1425 passed, 1 skipped, coverage 85.13%. 7 of 7 mutations
      caught

Settled while building: the batch is `app.trading.interface.batch` (run with
`uv run python -m app.trading.interface.batch`), not a script, so it is type-checked and
tested with the app. Each run is the command line's own: `cli.run_and_save`, taken out of
the CLI's `main`, runs, saves to the vault and appends to the track record. Threads are
`track-TICKER-AS_OF`, and `--thread-suffix -r2` retries on new ones.

**4.5 The pilot (paid, asked first: 2 runs, about $0.48).** MSFT and NFLX as of
2026-06-12 (D51). Ran 2026-12-13: both completed, hold, $0.299 in all. Written up in
`docs/track-record-pilot-2026-12.md`.

- [x] Two backdated entries in the track record, each with its git commit, or the
      failure explained, fixed and the run repeated (asked first). Both logged at
      `956daf1f7ff8`; NFLX's was wrongly marked dirty (fix 3) and corrected
- [x] The look-ahead audit on both checkpoints: every date on or before 2026-06-12. Both
      PASS; each last close equals the vendor's on 2026-06-12
- [x] NFLX's filings are fetched from EDGAR and its fundamentals report is built from
      filings filed on or before 2026-06-12. It cites only its 10-Ks filed 2025-01-27 and
      2026-01-23. But ingestion fetched today's latest 10-Q, not June's, so the run had
      no 10-Q at all (fix 1)
- [x] NFLX's technical report is continuous across the split: no 10× jump in its closes,
      and its ATR and moving averages match an independent computation on split-adjusted
      closes (largest day +13.8% / −10.1%; SMA(50), SMA(200), ATR(14) and close equal)
- [x] Both runs scored at 21/63/126 days; each excess return matches a hand computation
      from the adjusted closes of the ticker and QQQ (MSFT +1.6/+31.2/+24.0 points,
      NFLX −7.9/+1.6/−12.0)
- [x] Each run's measured cost replaces its estimate in the cost table
- [x] Whatever broke is fixed with a test; result written up in
      `docs/track-record-pilot-2026-12.md`. Five fixes, each caught by its test when
      reverted (7 mutations): ingestion bounded by the run's date; the batch in one event
      loop; the track record left out of the dirty check; series split only by a shared
      node on another model; an empty news answer stated as one
- [x] `npm run check` passes; plan ticked; STATUS updated; PR merged on the user's yes.
      1441 passed, 1 skipped, coverage 85.37%; PR #239 merged 2026-12-13

The EDGAR API server on port 8000 was stale (commit `7fd608f`, research tools on
`gpt-5.6-luna`). It was restarted on `b51f9dc` and both runs repeated (`-r2`, hold and
hold, $0.296; the pilot spent $0.595). NFLX now cites its April 2026 10-Q; no event-loop
errors. The reruns are scored as their own series (D47). From then on the batch refuses
to start unless the server reports this checkout's commit (asked by the user 2026-12-13:
restart the server before every run).

**4.6 The other 9 backdated runs: skipped (2026-12-13, the user).** Only the pilot's two
ran (D45). Its two hand checks move to 4.7.

**4.7 Live batches and the bar (paid, each batch asked first).**

Each batch's procedure, not a box to tick: restart the EDGAR API server on the checkout,
dry run, ask the user with the count and cost, run, then score and count.

- [x] The batch refuses to start while the EDGAR API server runs another commit than
      the checkout (PR #239, built in 4.5)
- [x] The batch refuses an `as_of` that has not closed yet, `as_of` today included:
      such a run sees data only up to today but is logged and scored as of the later
      date. Asked on 2026-12-13 to run January's batch, nothing stopped it; the user
      chose to wait. The dry run still prints a later date's plan
      (`test_batch.py`, 2 tests; 3 of 3 mutations caught)
- [x] AVGO added by the user (D44), one live run as of 2026-12-11, run 2026-12-13 on a
      server restarted on `9322d1f` (thread `track-AVGO-2026-12-11`): hold, $0.188, logged
      live, scored in series 2. Look-ahead audit PASS (Form 4 2026-09-25, article
      2026-12-11, close 350.80 = the vendor's). The first run on the rewritten rule 3: the
      thesis names a side, "The debate supports the bull's account of operating quality
      more strongly", but calls the entry question "more equivocal" (valuation expensive
      against history, an unaccrued backstop); the trader chose no trade, "a balanced case
      calls for no trade". No insider citation (0 of 28 claims, 0 of 5 risk factors)
- [ ] January batch, `as_of` 2026-12-31, run 2–3 January 2027: MSFT, NFLX and AVGO, three
      live entries (about $0.47, plus AVGO's new 10-K to ingest)
- [x] Step 2's caveat: the first claims that cite `insider` are checked by hand against
      their checkpointed reports; how often debaters cite it is counted over every run,
      the pilot's included. Checked 2026-12-13 over the six runs in the track record:
      0 of 159 debate claims and 1 of 33 risk factors cite it. The one is NFLX's rerun
      (`track-NFLX-2026-06-12-r2`, RF98E7), quoting "0 discretionary buys; 17 discretionary
      sells ($21.6M) by 5 insiders". Recounted from the report's Form 4 rows: 17 sells,
      $21.61M, 5 insiders. All 21 rows are code S with the 10b5-1 box unchecked, dated
      2025-08-05 to 2026-05-07; no footnote mentions a plan. The factor keeps NFLX's 30
      plan sells apart, as it says. Correct. The count goes on after each batch
- [ ] Step 3's caveat: the first run whose trader chooses buy is checked by hand, its
      size and stop against the checkpointed technical report, and the risk panel's
      review of them; how often the trader chooses buy, sell and no trade is counted.
      So far no trade 7 of 7 (step 3's two, the pilot's four, AVGO's); no buy to check yet
- [x] Why no trade 6 of 6, read from the checkpoints (free, 2026-12-13): every Research
      Manager thesis called the debate "a genuine tension", "contest" or "balance", and
      every trader turned that into no trade under its rule "a balanced or unclear case is
      a reason for no trade". Every debate ran to the round cap. The Research Manager's
      rule 3 still said the Risk Judge decides buy/sell/hold and told it not to lean;
      since step 3 the trader chooses the side from its thesis. Rule 3 now says so and
      asks which side's evidence the debate supports more strongly, balanced only when it
      is. The trader's rule is unchanged. Not run live: January's batch is the first on
      it, and a prompt change does not split a series (D47), so entries before it are
      told apart by their commit
- [x] The rewritten rule tried live before January, on one replay (about $0.04, not
      logged): `scripts/replay_from_research_manager.py` copies a run's state right after
      its debate closed into a new thread and runs the Research Manager, trader, risk
      panel and manager on it, printing the source's thesis and trader choice beside the
      replay's (`test_replay_from_research_manager.py`, 3 tests; 3 of 3 mutations caught;
      dry run on both pilot reruns finds the 6-turn debate and nothing after it). One
      replay shows whether the thesis names a side and nothing breaks, not the buy rate
      Run 2026-12-13 on `track-MSFT-2026-06-12-r2` (thread `rm-replay-msft-2026-06-12`),
      $0.034, no gaps, no errors. The thesis now names a side: "The debate supports the
      bear's concern more strongly on the central underwriting question", where the source
      said "a genuine tension rather than a decisive resolution". The trader still chose no
      trade, "tilted toward the bear but not decisive", and the manager approved 5 of 5:
      hold. A bear lean cannot become a buy, and the trader is not told of any position to
      sell, so for the same debate no trade is the expected answer
- [ ] One batch a month after that, each logged, with the tickers the user approves
- [ ] After each batch, the scoring report shows how many live buys have 63-day scores
- [ ] The bar read once 8 live buys have them: pass or fail, written up, and the user
      decides on step 5

### Step 5 — Paper-trading execution

A broker's paper account. The manager's decision becomes an order the user approves
before it is sent; no order is sent without approval. Open questions: which broker,
portfolio state (positions, cash) as an input to the trader, and the rule for ever
moving past paper money.

Step 5 starts only after step 4 shows the verdicts beat the benchmark often enough to
matter.

- [ ] Step 4's bar is cleared
- [ ] Design session held; increments and criteria written here
- [ ] No order reaches the broker without the user's approval: a test sends an
      unapproved order and the broker fake receives nothing
- [ ] Orders go to a paper account only; no live-account credentials are configured
