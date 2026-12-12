# Valuation live check, 2026-12-12

Steps 1.6 and 1.8 of `docs/plan-valuation-to-paper-trading.md`. `as_of` 2026-12-12; check sheets
written by `scripts/build_valuation_check_sheet.py` to `data/valuation-check/` (not
tracked; rerun the script to rebuild them).

## First run: what the fixtures could not show

| Ticker | Found | Root cause | Fix |
|---|---|---|---|
| AVGO, ACN, NFLX | Total debt missing almost every year | Only MSFT tags one total (`LongTermDebt`, current portion included). The others tag a non-current and a current part | Total tag first; else non-current + current, each from a short ordered list. The tag shows both, e.g. `LongTermDebtNoncurrent+ShortTermBorrowings` |
| AVGO | Net income missing 4 of 6 years | AVGO has tagged only `ProfitLoss` since 2019 | `ProfitLoss` as fallback (includes minority interests; AVGO has none of note) |
| ACN | Past share counts missing; **current count from a 10-Q of March 2010** | ACN reports a cover count per share class, which companyfacts omits, so its last plain cover count is from 2010. `latest_shares` had no age limit | Current count must be filed on or after the latest 10-K (D11). Fallback: the year's diluted weighted-average shares |

After the fixes, all four tickers have every input for all six years, and no gaps.

## Outside comparison (Yahoo `info`, same day)

Yahoo publishes no EV/EBIT and a different FCF, so market cap, enterprise value and P/E
are compared.

| Ticker | Market cap | EV | P/E (ours vs Yahoo) |
|---|---|---|---|
| MSFT | 0.0% | −1.9% | 24.4 vs 24.8 (−1.5%) |
| AVGO | 0.0% | +9.7% | 72.4 vs 37.7 (**+92%**) |
| ACN | +4.5% | +0.5% | 17.6 vs 17.6 (+0.1%) |
| NFLX | 0.0% | +1.5% | 23.1 vs 17.9 (**+29%**) |

**Explained gaps:**

- **AVGO and NFLX P/E: definition, not a bug.** Ours divides by the latest *fiscal year's*
  earnings (D4): AVGO's year to Nov 2025, NFLX's to Dec 2025. Yahoo uses the last twelve
  months, to Aug and Sep 2026. AVGO's earnings per share went from 4.84 to 9.31 in that
  time, NFLX's from 2.67 to 3.46.
- **AVGO EV +9.7%:** our debt and cash are from the Nov 2025 balance sheet, Yahoo's from
  the latest quarter.
- **ACN market cap +4.5%:** the diluted weighted-average fallback (617M) runs above the
  current count (591M) while ACN buys back shares. Expected from D11, well inside ±20%.

## Stale current figures biased the band toward EXPENSIVE: decided, D12

The current multiple pairs today's price with figures up to a year old; each past year
pairs its figures with the price on the day they were filed. For a company whose
earnings are growing, the current multiple is therefore inflated relative to its own
history, and the band leans EXPENSIVE. AVGO reads EXPENSIVE on all three multiples; with
last-twelve-months earnings its P/E would be about half.

Two ways out:

1. **Last twelve months** for the current figures (the TTM that D4 deferred): needs 10-Q
   figures, which XBRL reports year-to-date and inconsistently.
2. **Same lag for history:** price each past year at the same number of days after its
   10-K's filing as `as_of` is after the latest one. No new data needed; history and
   current become equally stale.

**Decided: option 2** (D12 in the plan). Rerun the same day:

| Ticker | FCF yield (now / median) | EV/EBIT | P/E | Overall |
|---|---|---|---|---|
| MSFT | 2.05% / 2.18% FAIR | 21.2 / 30.6 CHEAP | 24.4 / 37.7 CHEAP | CHEAP |
| AVGO | 1.61% / 4.51% EXPENSIVE | 67.6 / 29.6 EXPENSIVE | 72.4 / 34.3 EXPENSIVE | EXPENSIVE |
| ACN | 7.88% / 4.18% CHEAP | 12.7 / 23.4 CHEAP | 17.6 / 31.3 CHEAP | CHEAP |
| NFLX | 3.72% / 0.77% CHEAP | 19.5 / 39.0 CHEAP | 23.1 / 46.8 CHEAP | CHEAP |

AVGO stays EXPENSIVE: priced equally late in every year, its multiples are now about
twice its own median.

## Hand check

Done by the user on 2026-12-12: MSFT FY2026, row 2 of
`data/valuation-check/MSFT-2026-12-12.csv`, against 10-K `0001193125-26-323660`
(filed 2026-07-29). Every input matched.

## Paid pipeline run (step 1.8)

One full run on MSFT, `as_of` 2026-12-12, thread `valuation-check-msft-2026-12-12-retry`:
$0.226 against a $0.60 cap, about 9 minutes, verdict HOLD (5 of 5 samples). The valuation
analyst reported CHEAP with no gaps: the same figures as the MSFT row above.

| Who | Claim (evidence `valuation`) | Quoted pack row | Right? |
|---|---|---|---|
| Bull | CHEAP against its own history on EV/EBIT and P/E | `EV/EBIT: 21.2x \| 30.6x \| CHEAP` | Yes |
| Bear | Mixed: FCF yield FAIR, EV/EBIT and P/E CHEAP | `FCF yield: 2.05% \| 2.18% \| FAIR` | Yes |
| Synthesis | "Supportive on operating earnings but less compelling on cash flow" | both claims | Yes |

Each quote was matched against the report loaded from the run's checkpoint (which came
back as a `ValuationReport`, not a dict), and the medians recomputed by hand. The debate's
grounding check flagged 0 figures; the risk panel's 8 guard flags are about risk triggers,
none about valuation. Because that check reads date fragments as figures, the match above
was done by hand rather than taken from it.

**Passed.** No code change followed.

The first attempt failed before valuation ran: an expired `OPENAI_API_KEY` (embeddings
and the technical analyst). It cost about $0.01; its empty memo was deleted from the vault
and the fundamentals cache, and the MSFT filings it left FAILED were re-ingested.
