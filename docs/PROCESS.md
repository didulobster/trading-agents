# Process

`npm run check` runs every check:

- Python: ruff (lint and format), pyright, and pytest with 80% coverage
- The server group: the backend imports with only the `server` dependency group, in an isolated environment (`npm run check:server`)
- The context group: the context layer imports with only the `context` dependency group, in an isolated environment (`npm run check:context`)

The checks never reach database, even when the shell has their keys. Tests never call a model.

The pre-commit hook runs the format, lint, type and unit test checks on every commit.

## Rules
- Add tests with each change. Tests never call a model; use a stub model.
- Outside a plan, commit each change once you have checked it.
- Run `npm run check` before you hand work over.
- Never use `git commit --no-verify`.
- Never lower a threshold, turn off a rule or exclude a file to get a green run. If a rule looks wrong, stop and ask.
- Keep `docs/STATUS.md` up to date.
- Everything must work on Windows: write `package.json` scripts as `uv run` commands or `.mjs` files.


