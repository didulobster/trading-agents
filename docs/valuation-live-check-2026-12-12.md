# Valuation live check, 2026-12-12

Step 1.6 of `docs/plan-valuation-to-paper-trading.md`. `as_of` 2026-12-12; check sheets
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

## Open issue for a decision: stale current figures bias toward EXPENSIVE

The current multiple pairs today's price with figures up to a year old; each past year
pairs its figures with the price on the day they were filed. For a company whose
earnings are growing, the current multiple is therefore inflated relative to its own
history, and the band leans EXPENSIVE. AVGO reads EXPENSIVE on all three multiples; with
last-twelve-months earnings its P/E would be about half.

Two ways out, neither built:

1. **Last twelve months** for the current figures (the TTM that D4 deferred): needs 10-Q
   figures, which XBRL reports year-to-date and inconsistently.
2. **Same lag for history:** price each past year at the same number of days after its
   10-K's filing as `as_of` is after the latest one. No new data needed; history and
   current become equally stale.

## Hand check

Per the plan, every input of one ticker is checked against its 10-K. Suggested: MSFT
FY2026, 10-K accession `0001193125-26-323660`, filed 2026-07-29, row 2 of
`data/valuation-check/MSFT-2026-12-12.csv`.
