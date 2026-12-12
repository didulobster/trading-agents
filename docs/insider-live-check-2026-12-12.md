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

## Paid pipeline runs (step 2.8)

Two full runs, each approved before it ran, `as_of` 2026-12-12, $0.60 cap. Fundamentals
ran live in both; its cache is read only in mock mode.

| | MSFT | ACN |
|---|---|---|
| Thread | `insider-check-msft-2026-12-12` | `insider-check-acn-2026-12-12` |
| Cost | $0.229 | $0.219 |
| Verdict | HOLD, 5 of 5 | HOLD, 5 of 5 |
| Insider section | headline as above, 15 trades, no gaps | headline as above, 26 trades, one gap (1 4/A not read) |
| In the debate, risk and research packs | yes | yes |
| Debate claims citing `insider` | 0 of 28 (fundamentals 22, valuation 6) | 0 of 30 (fundamentals 19, technical 5, valuation 3, none 3) |
| Risk factors citing `insider` | 0 of 5 | 0 of 5 |
| Insider facts in the argument text | none | 1 (below) |
| Insider gap in the memo's data gaps | — | yes, as the report states it |

The packs were rebuilt from each run's checkpoint, where the report came back as an
`InsiderReport`.

**The one use, checked by hand.** ACN's bull, opening argument: "recent director and CEO
purchases provide additional alignment evidence". Right: the report's two discretionary
buys are CEO Julie Sweet (12,200 shares, $3.0M) and director Paula Price (800 shares,
$199.8K), both on 2026-10-26. It is in the argument only, not in a claim, so it carries no
quote and the grounding check never sees it. The bear did not answer it and it did not
reach the memo.

**What this shows.** Nothing the two runs said about insiders was wrong, and the report's
gap reached the memo intact. But no claim cited the report, even with ACN's CEO buying $3.0M
on the open market, so a quoted insider figure has not yet been checked against the report.
The prompts name no report; the models could cite `insider` and chose the 10-K, prices and
valuation. Two runs, so this is not a finding about the prompts (run-to-run variance is
high).
