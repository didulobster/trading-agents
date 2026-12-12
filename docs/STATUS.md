# Status

_Updated 2026-12-12._

## Checks (`docs/PROCESS.md`)

`npm run check` runs ruff lint, then pytest without the `db` tests. Tests marked
`db` need Postgres. CI runs them against a pgvector service, and every other test
has its database URLs pointed at a dead socket (`tests/conftest.py`).

Built so far:

- [x] ruff lint (E4/E7/E9/F + import sorting), in `npm run check` and CI
- [x] `npm run check`: ruff lint + pytest, never reaching a database

Still to do, in order:

- [ ] pre-commit hook running format, lint, type and unit test checks
- [ ] pytest coverage at 80% (current level not yet measured)
- [ ] `ruff format` (201 files to reformat)
- [ ] pyright clean (518 errors in basic mode) and added to the check
- [ ] `server` and `context` dependency groups, `check:server`, `check:context`
