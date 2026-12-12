# Insider live check, 2026-12-12

Step 2.6 of `docs/plans/PLAN.md`. `as_of` 2026-12-12, four tickers, SEC
calls only (no LLM). To see any ticker's section with a link to each Form 4:

    uv run python -m scripts.show_insider_report MSFT --as-of 2026-12-12

## What the plan asked to note

| Ticker | Form 4s | 4/A skipped | Rows | Parse failures | Several owners | P/S without price | No 10b5-1 box |
|---|---|---|---|---|---|---|---|
| MSFT | 149 | 0 | 173 | 0 | 0 | 0 | 0 |
| AVGO | 47 | 0 | 300 | 0 | 0 | 0 | 0 |
| ACN | 243 | 1 | 364 | 0 | 0 | 0 | 0 |
| NFLX | 184 | 1 | 452 | 0 | 0 | 0 | 0 |

Nothing broke. Rows that are not insider trades were counted, not classified: NFLX's 184
option-exercise rows (code M, half of them derivative) all land in "other transactions".

## Found: one sale, many rows (decided: D19–D21, PR #228)

AVGO's insiders file one sale as up to 26 rows, one per price bracket, each with its own
price-range footnote. Shown one row per line, AVGO's section was 836 lines (~45K tokens), and
its headline said 214 discretionary sells where there were 25 filings. A trade is now one
filing's rows of one kind (D19); footnotes that differ only in their figures are shown once
(D20); a trade drawn from several holdings, e.g. Henry Samueli's trusts, shows "mixed
holdings" (D21).

| Ticker | Rows → trades | Section before | Section now | Mixed holdings |
|---|---|---|---|---|
| MSFT | 31 → 15 | ~2.4K tokens | ~1.8K | 0 |
| AVGO | 271 → 31 | ~45K | ~4.6K | 3 |
| ACN | 94 → 26 | ~4.4K | ~1.6K | 0 |
| NFLX | 59 → 33 | ~3.8K | ~2.6K | 1 |

## Headlines

- **MSFT:** 2 discretionary buys ($3.4M) by 2 insiders; 9 discretionary sells ($27.2M) by 5
  insiders; 4 plan sells ($72.1M) by 2 insiders; 142 other transactions.
- **AVGO:** 2 discretionary buys ($698.7K) by 1 insider; 25 discretionary sells ($295.3M) by
  7 insiders; 4 plan sells ($750.3M) by 2 insiders; 29 other transactions.
- **ACN:** 2 discretionary buys ($3.2M) by 2 insiders; 2 discretionary sells ($1.4M) by 2
  insiders; 22 plan sells ($13.6M) by 9 insiders; 270 other transactions.
- **NFLX:** 0 discretionary buys; 15 discretionary sells ($17.6M) by 5 insiders; 18 plan sells
  ($261.7M) by 7 insiders; 393 other transactions.

Worth a reader's eye:

- **ACN buys:** CEO Julie Sweet bought 12,200 shares on 2026-10-26 (2,100 @ $245.1063 and
  10,100 @ $246.1701, $3.0M), director Paula Price 800 shares ($199.8K) the same day.
- **AVGO plan sells:** three sales of $250.0M each by Henry Samueli (director), all "mixed
  holdings".
- **MSFT:** Brad Smith's broker-initiated buy, filed 8 months late, with the footnotes and
  remarks that explain it; the look-ahead test (step 2.4) is built on it.

## Open: tax-cover sales counted as discretionary (AVGO)

9 of AVGO's 25 discretionary sells, **$115.5M of $295.3M**, carry the footnote "Shares were
sold through automatic transactions to cover withholding taxes due upon vesting of restricted
stock units (RSUs) as required under the relevant RSU awards." It is on every row of 8 of them
and on 24 of 26 rows of the ninth. They come in mid-December, mid-March and mid-June, AVGO's
vesting dates.

The filers coded them S (sale), not F (tax withholding), and ticked no 10b5-1 box, so D13
counts them as discretionary. D14 shows the footnote, so a reader can see it, but the headline
total includes them. MSFT, ACN and NFLX have no such footnote on a discretionary sell.

Not changed here: reclassifying by footnote wording would go against D14. A decision for the
user before step 2.7 or at step 4.

## Checking rows by hand

The plan's "Rows" check: pick one ticker, run the script above, open a few Form 4 links, and
compare each line's shares, price (or price range across rows), footnotes and remarks with the
filing as printed. A trade of several rows shows total shares and the rows' price range; the
filing lists the rows one by one.

## Paid pipeline run (step 2.8)

One full run on MSFT, `as_of` 2026-12-12, thread `insider-check-msft-2026-12-12`: $0.229
against a $0.60 cap, verdict HOLD (5 of 5 samples), no analyst failures. Fundamentals ran
live ($0.117 of it): the fundamentals cache is read only in mock mode.

The insider analyst gave the same headline as above and 15 trades, with no gaps. Its section
was in the debate, risk and research packs, rebuilt from the run's checkpoint (which came
back as an `InsiderReport`).

| Who | Cited `insider` | Cited instead |
|---|---|---|
| Bull and bear (6 turns, 28 claims) | 0 | fundamentals 22, valuation 6 |
| Risk panel (9 turns, 5 factors) | 0 | fundamentals 4, technical 1 |
| Memo (bull and bear cases, thesis, reasoning, evidence, gaps) | no mention of insiders, Form 4 or any insider's name | — |

**Not exercised.** Nothing cited the insider report, so nothing could be cited wrongly, and
the step's check (the report is cited correctly) has not been tested. MSFT's insider
activity is plain this year: two buys of $3.4M and sales of $99.3M against a market cap near
$3.3 trillion, beside a 10-K with an 84% backlog rise and a $51.4B capex rise. A ticker whose
insider trades stand out more, such as ACN's CEO buying $3.0M on the open market, would test
the citation itself.
