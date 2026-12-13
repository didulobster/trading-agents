# Status

_Updated 2026-12-13._

## Checks (`docs/PROCESS.md`)

`npm run check` runs the ruff format check and lint, pyright, then pytest without the `db`
tests at 80% coverage of `app/`, then the two dependency-group checks. Tests marked `db` need Postgres. CI runs them
against a pgvector service, and every other test has its database URLs pointed at
a dead socket (`tests/conftest.py`).

Built so far:

- [x] ruff lint (E4/E7/E9/F + import sorting), in `npm run check` and CI
- [x] ruff format (line-length 100), in `npm run check`, the hook and CI; the
      reformat commit is in `.git-blame-ignore-revs`
- [x] `npm run check`: ruff, pyright and pytest, never reaching a database
- [x] pre-commit hook (`.githooks/pre-commit`, installed by `npm install`) runs
      `npm run check:commit`: format, lint, type and unit tests.
- [x] 80% coverage of `app/` in `npm run check` (83.71% on 2026-12-12). Agreed scope:
      top-level `scripts/` (validation batteries and probes, 75% overall if
      included) is not measured. The hook skips coverage; PROCESS.md lists only
      format, lint, type and unit tests for it.
- [x] pyright (basic mode) over `app/` and `tests/`, in `npm run check`, the hook and
      CI. Cleared one package per PR (537 errors at the start, 0 on 2026-12-12):
      - [x] `app/shared`, `tests/shared`, top-level `tests/*.py`
      - [x] `tests/edgar_research` (63)
      - [x] `app/trading` (96)
      - [x] `app/edgar_research` (159)
      - [x] `tests/trading` (238: up from 204 because `TradingState` now requires
            `ticker` and `as_of_date`; node tests build partial states with
            `tests/trading/states.py`'s `partial_state()`)
      Test fakes are typed with `cast()` at the injection site and `UNUSED = cast(Any,
      None)` for dependencies a test never touches; app code gets real fixes.
      A saved entity's `int | None` id is narrowed with an assert where it is used.
- [x] `context` and `server` dependency groups, in `npm run check` and CI. `context`
      is EDGAR Research and the shared kernel; `server` includes it and adds Trading
      and the web server (the user's choice, 2026-12-12). `check:context` and
      `check:server` import every module, and every module those import, in an
      isolated environment with only that group (`scripts/check_imports.py`).
      `tests/test_declared_dependencies.py` fails on a declared dependency nothing
      uses; it caught `pypdf`, which was removed.

Every check PROCESS.md lists is built.

## Models

- [x] `gpt-6-luna` priced and sent `reasoning_effort="none"` with tools (2026-12-13).
      The `.env` roles that ran `gpt-5.6-luna` run it now. One live forced-tool call
      passed (reasoning_effort none, max_completion_tokens, $0.00002); no pipeline run yet

## Plan (`docs/plans/PLAN.md`)

From fundamentals to paper trading, in five steps. Each criterion is ticked in the plan
with its evidence.

- [x] Step 1, valuation report: done, every criterion ticked (PRs #201–#208)
- [x] Step 2, insider transactions: done, every criterion ticked (PRs #209–#212,
      #226–#234). The Pipeline check passed with a caveat, carried to step 4: no paid
      run has quoted the insider report yet, so a quoted figure is still unchecked
- [x] Step 3, trader: done, every criterion ticked (PR #237). Accepted by the user
      2026-12-13 with a caveat, carried to step 4: the trader has not chosen buy in a
      live run, so its first buy is checked by hand there:
      - [x] 3.1 ATR(14) and the proposal domain
      - [x] 3.2 Research Manager runs once, after the debate
      - [x] 3.3 Trader node: chooses a side; Python sizes the proposal
      - [x] 3.4 Risk panel reviews the proposal
      - [x] 3.5 The manager rules approve / halve / reject; the memo shows the proposal
      - [x] 3.6 Live check: free ATR check passed on six tickers; paid runs on MSFT
            ($0.162) and ACN ($0.168) completed with no trade; a replay of the risk
            panel and manager on an ACN buy ($0.034) reviewed its stop and horizon and
            halved it to 5% (`docs/trader-live-check-2026-12-13.md`). Caveat: the
            trader has not chosen buy live
- [ ] Step 4, track record: designed with the user 2026-12-13 (PLAN.md D39–D51,
      phases 4.1–4.7); a 2-run pilot (MSFT, NFLX), $1 approved, comes before any
      other paid run; live batches start with the same two; money approved per stage.
      Building: 4.1 done (track record entry, the CLI appends it, step 3's two runs
      backfilled); 4.2 done (excess return over QQQ, the bar, the scoring report);
      4.3 done (look-ahead: every source's bound tested, the checkpoint audit, news
      history probed); 4.4 done (the batch, `python -m app.trading.interface.batch`).
      4.5 pilot run 2026-12-13 (MSFT, NFLX as of 2026-06-12: both hold, $0.299); five
      fixes from it (`docs/track-record-pilot-2026-12.md`). API server restarted on
      b51f9dc and both repeated (hold, hold, $0.296): fixes confirmed live. The batch
      now refuses to start while the server runs another commit
      PR #239 merged. 4.6 skipped by the user. Next: 4.7's January batch, MSFT and
      NFLX as of 2026-12-31, run 2–3 January 2027 on the user's yes
      4.7's insider hand check done: the first insider citation (NFLX rerun) is correct;
      no buy yet for the trade check (no trade 6 of 6)
      The batch also refuses an `as_of` not yet closed (asked to run January's on
      2026-12-13: nothing stopped it); the user chose to wait for 2–3 January
      No trade 6 of 6 traced to the Research Manager's stale rule 3 (told the Risk Judge
      picks the side, not to lean; every thesis said "balanced"); rewritten to name the
      trader and ask which side is stronger. A replay from the Research Manager on
      (`scripts/replay_from_research_manager.py`) tried it on MSFT's pilot rerun ($0.034):
      the thesis now names the stronger side (the bear); the trader still chose no trade
      AVGO added by the user: live run as of 2026-12-11, hold, $0.188, audit PASS; its
      thesis leans bull on operations but not on entry, and the trader chose no trade
      (7 of 7). January's batch is MSFT, NFLX and AVGO
- [ ] Step 5, paper-trading execution: outline; needs a design session
