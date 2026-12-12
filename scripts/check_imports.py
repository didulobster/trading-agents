"""Import every module of a package, and every module its code imports.

Run in an environment holding one dependency group only (`npm run
check:server`, `npm run check:context`): a failed import names a
dependency the group does not declare. Imports inside functions are
imported too, so a CLI command's lazy import is checked like any other.

Usage: python -m scripts.check_imports app.edgar_research [more packages]
"""

import ast
import importlib
import os
import sys
from pathlib import Path

# Alembic's env.py runs the migrations when it is imported, so files in a
# migrations folder are scanned for what they import but never imported.
NOT_EXECUTED = "migrations"

# Settings modules read at import time. This checks dependencies, not
# configuration, so it supplies them when the environment has none.
IMPORT_TIME_SETTINGS = {
    "MEMO_DIR": "import-check-vault",
    "LOOP_MAX_TURNS": "45",
    "LLM_CLAUDE_MODEL": "import-check-model",
}


def modules(package: str) -> list[tuple[str, Path]]:
    """(dotted name, path) of every module in `package`, the package itself first."""
    root = Path(*package.split("."))
    found = []
    for path in sorted(root.rglob("*.py")):
        parts = path.with_suffix("").parts
        if parts[-1] == "__init__":
            parts = parts[:-1]
        found.append((".".join(parts), path))
    return found


def imported_names(source: str) -> set[str]:
    """Every absolute module `source` imports, at any depth; `from a import b` counts as `a`."""
    names = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
    names.discard("__future__")
    return names


def failures(packages: list[str]) -> list[str]:
    """One line per import that fails, naming the module that needs it."""
    out = []
    for package in packages:
        for module, path in modules(package):
            wanted = imported_names(path.read_text())
            if NOT_EXECUTED not in path.parts:
                wanted.add(module)
            for name in sorted(wanted):
                try:
                    importlib.import_module(name)
                except ImportError as exc:
                    out.append(f"{module}: import {name}: {exc}")
    return out


def main() -> int:
    for name, value in IMPORT_TIME_SETTINGS.items():
        os.environ.setdefault(name, value)
    failed = failures(sys.argv[1:])
    for line in failed:
        print(line, file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
