# Step 4.5: the pilot, 2026-12-13

Two backdated runs, MSFT and NFLX as of 2026-06-12 (D51), approved by the user at $1.
Run with `python -m app.trading.interface.batch --as-of 2026-06-12 MSFT NFLX` on commit
`956daf1f7ff8`. Both completed.

| Run | Verdict | Ruling | Trader | Cost | Fundamentals | Wall clock |
|---|---|---|---|---|---|---|
| `track-MSFT-2026-06-12` | hold | approve 5/5 | no trade | $0.149 | $0.111 | 440 s |
| `track-NFLX-2026-06-12` | hold | approve 5/5 | no trade | $0.151 | $0.100 | 474 s |

Total $0.299 against an estimate of $0.48. NFLX's first run cost no more than a warm one:
fetching filings from EDGAR costs nothing, and the $0.31 estimate came from an August run
on older models.

## What was checked

- **Track record.** Both runs are logged as backdated, with their commit, verdict, ruling,
  proposal and `as_of` close (MSFT 389.25, NFLX 80.34).
- **Look-ahead audit** (`scripts/audit_lookahead.py`). Both pass. Each run's last close
  equals the vendor's close on 2026-06-12. The latest Form 4 is 2026-06-12 for MSFT and
  2026-06-02 for NFLX, and the latest NFLX article is 2026-06-12.
- **Filings.** Every call to the research tools carried `filed_before` 2026-06-12.
  - MSFT cites no "10-K 2026" (the 10-K filed 2026-07-29), and the latest period it reads
    is the quarter ended 2026-03-31, from the 10-Q filed 2026-04-29.
  - NFLX cites only its 10-Ks filed 2025-01-27 and 2026-01-23.
- **NFLX's split** (10 for 1, 2025-11-17) falls inside the price window. The closes are
  continuous across it (115.75 to 105.67 over the split days). The largest one-day moves
  are +13.8% and −10.1%. SMA(50) 90.85, SMA(200) 99.21, ATR(14) 2.153 and the last close
  equal an independent computation on the same split-adjusted closes. The valuation
  report's yearly prices are as printed, as step 1 intends (1225.35 in June 2025, before
  the split).
- **Scores** equal a hand computation from adjusted closes, to the decimal shown:

  | Run | 21 days (2026-07-15) | 63 days (2026-09-14) | 126 days (2026-12-11) |
  |---|---|---|---|
  | MSFT | +1.6 pts | +31.2 pts | +24.0 pts |
  | NFLX | −7.9 pts | +1.6 pts | −12.0 pts |

  Both were holds, so these are an upper bound on nothing yet: there is no buy to compare.

## What broke, and the fixes

Each fix has a test that fails without it.

1. **Ingestion ignored the run's date.** `ingest_ticker` fetched the latest filings as of
   today. When NFLX's backdated run asked for "the latest 10-Q" it got the one filed
   2026-10-21. Its own retrieval bound then hid that 10-Q, so the run never read the April
   2026 10-Q it should have had, and its fundamentals rest on 10-Ks alone. Nothing after
   `as_of` reached the report, but the report is thinner than it should be. MSFT escaped
   by asking for three 10-Qs. Fixed: `/ingest` takes `filed_before`, the ingestion service
   picks the latest filings on or before it, and the tool sends the run's bound.
2. **The batch closed old clients on a dead event loop.** The second run printed 11
   "Event loop is closed" tracebacks. `get_client` builds an SDK client per call; one
   collected later schedules its own close on whatever loop is running. With one
   `asyncio.run` per ticker, the first run's clients were closed on the second run's
   loop. This was reproduced for free, and it disappears with one loop. Fixed: the batch
   awaits every run in one loop.
3. **NFLX's entry was marked `-dirty`.** Its commit was read after MSFT's entry had been
   appended to the tracked `docs/track-record.jsonl`. Fixed: the dirty check leaves out
   the track record, and NFLX's entry was corrected to `956daf1f7ff8`.
4. **The two runs were scored as two series.** MSFT's news step spent nothing, so its run
   had no `news` model and its node-to-model map differed. Fixed: runs are scored apart
   only when a node both ran used another model.
5. **The memo misdescribed missing news.** During the MSFT run Finnhub answered an empty
   list. The same request returned 249 articles before and after, and on four retries. Of
   the seven runs logged in the vault, only this one came back empty. The memo said "no
   articles in the window were primarily about MSFT", which is a finding about news it
   never saw. Fixed: an empty answer is stated as one ("the news vendor returned no
   articles at all"). The cause is unknown, so the request is not retried.

## The API server was stale; the rerun

The EDGAR server on port 8000 had been running since 2026-12-12 16:40 on commit `7fd608f`
(PR #207), with uncommitted changes, 63 files behind on its side. The pilot warned about
it, and step 3's paid runs used the same server. It also ran the research tools on
`gpt-5.6-luna`, where the current code uses `gpt-6-luna`.

On the user's word it was restarted on `b51f9dc`, and both runs were repeated on new
threads (`--thread-suffix=-r2`) the same day:

| Run | Verdict | Ruling | Cost | Fundamentals |
|---|---|---|---|---|
| `track-MSFT-2026-06-12-r2` | hold | approve | $0.145 | $0.095 |
| `track-NFLX-2026-06-12-r2` | hold | approve | $0.152 | $0.099 |

$0.296 in all, so the pilot spent $0.595 of its $1.

- **Fix 1 works live.** Every ingest carried `filed_before` 2026-06-12. NFLX ingested its
  10-Q filed 2026-04-17 and cites it 84 times; the first run cited no 10-Q. The latest
  date in its provenance is 2026-06-12.
- **Fix 2 works live:** no "Event loop is closed" and no tracebacks.
- **No stale-server warning, and both entries are on a clean `b51f9dc2072a`.**
- Both look-ahead audits PASS. MSFT's news returned 249 articles this time.
- **The reruns are a series of their own** (D47): `fundamentals-tools` moved from
  `gpt-5.6-luna` to `gpt-6-luna`. So nothing is counted twice. Series 1 holds the
  stale-server runs, step 3's two live entries included; series 2 holds the reruns and
  every run from here on. Step 3's live entries will therefore not pool with future live
  runs; both are holds, and the bar counts buys.

**The batch now refuses a stale server.** Before any run it reads the commit from the
server's `/health`. It stops, naming the restart command, when that commit is not this
checkout's or the server does not answer. A warning in the log was not enough.
