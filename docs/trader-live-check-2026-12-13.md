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

Not yet run: waiting for approval.
