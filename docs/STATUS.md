# Status

_Updated 2026-12-12._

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

## Plan (`docs/plans/PLAN.md`)

From fundamentals to paper trading, in five steps. Each criterion is ticked in the plan
with its evidence.

- [x] Step 1, valuation report: done, every criterion ticked (PRs #201–#208)
- [ ] Step 2, insider transactions: 2.1–2.9 done (PRs #210–#212, #226–#232, 2.9). Open:
      - [ ] 2.8: two runs (MSFT $0.229, ACN $0.219) had the insider section in every
            pack; nothing said about insiders was wrong, but no claim quoted the
            report. The user decides whether that passes
      - [x] the user's hand check of MSFT's rows (2026-12-13); its four findings
            fixed in 2.9 (D22–D25)
      - [x] the tax-cover decision: undirected (D22)
- [ ] Step 3, trader: outline; needs a design session
- [ ] Step 4, track record: outline; needs a design session
- [ ] Step 5, paper-trading execution: outline; needs a design session
