# Status

_Updated 2026-12-12._

## Checks (`docs/PROCESS.md`)

`npm run check` runs ruff lint, then pytest without the `db` tests, at 80% coverage of `app/`. Tests marked
`db` need Postgres. CI runs them against a pgvector service, and every other test
has its database URLs pointed at a dead socket (`tests/conftest.py`).

Built so far:

- [x] ruff lint (E4/E7/E9/F + import sorting), in `npm run check` and CI
- [x] `npm run check`: ruff lint + pytest, never reaching a database
- [x] pre-commit hook (`.githooks/pre-commit`, installed by `npm install`) runs
      `npm run check:commit`: lint + unit tests. Format and type checks join it when
      they pass.
- [x] 80% coverage of `app/` in `npm run check` (83.55% on 2026-12-12). Agreed scope:
      top-level `scripts/` (validation batteries and probes, 75% overall if
      included) is not measured. The hook skips coverage; PROCESS.md lists only
      format, lint, type and unit tests for it.

Still to do, in order:

- [ ] `ruff format` (201 files to reformat)
- [ ] pyright clean (518 errors in basic mode) and added to the check
- [ ] `server` and `context` dependency groups, `check:server`, `check:context`
