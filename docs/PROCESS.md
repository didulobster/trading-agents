# Process

`npm run check` runs every check:

- Python: ruff (lint and format), pyright, and pytest with 80% coverage
- The server group: the backend imports with only the `server` dependency group, in an isolated environment (`npm run check:server`)
- The context group: the context layer imports with only the `context` dependency group, in an isolated environment (`npm run check:context`)

The checks never reach database, even when the shell has their keys. Tests never call a model.

The pre-commit hook runs the format, lint, type and unit test checks on every commit.

## Planning

When doing any planning, write the plan to `docs/plans/PLAN.md` and write no code.

- Split the work into phases, usually 5 or 6, each building on the last.
- Give each phase detailed success criteria that you can verify yourself: tests that pass, commands and their output, API calls and their responses. Write each one as a checkbox.
- Then stop and wait until you are asked to implement the plan.

## Implementing

When implementing the plan, build every phase in order without stopping. For each phase:

1. Build it, with tests.
2. Check every success criterion and fix whatever fails.
3. Tick off its criteria in the plan (`docs/plans/PLAN.md`, or `docs/plans/PLAN_<NAME>.md` for a later build) and update `docs/STATUS.md`.
4. Commit. The pre-commit hook runs the checks; if it fails, fix the problem and commit again.

When the last phase is done, run `npm run check` and report the results.

## Rules
- Add tests with each change. Tests never call a model; use a stub model.
- Outside a plan, commit each change once you have checked it.
- Run `npm run check` before you hand work over.
- Never use `git commit --no-verify`.
- Never lower a threshold, turn off a rule or exclude a file to get a green run. If a rule looks wrong, stop and ask.
- Keep `docs/STATUS.md` up to date.
- Everything must work on Windows: write `package.json` scripts as `uv run` commands or `.mjs` files.


