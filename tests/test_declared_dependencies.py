"""Every runtime dependency in pyproject.toml is used.

pypdf sat in the dependencies with nothing importing it. A dependency is
used if app/ imports it, or if it is listed below with how it is used.
"""

import ast
import re
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _normalized(name: str) -> str:
    """PEP 503: psycopg_pool, psycopg-pool and Psycopg.Pool are one distribution."""
    return re.sub(r"[-_.]+", "-", name).lower()


# Used without an import statement in app/.
USED_WITHOUT_IMPORT = {
    "asyncpg": "the driver in the migrations' postgresql+asyncpg:// URL",
    "lxml": 'the parser BeautifulSoup is given by name ("lxml")',
    "uvicorn": "serves app.main:app from the command line",
}


def _declared() -> set[str]:
    groups = tomllib.loads((REPO / "pyproject.toml").read_text())["dependency-groups"]
    names = set()
    for group in ("context", "server"):
        for spec in groups[group]:
            if isinstance(spec, str):
                names.add(_normalized(re.split(r"[\[=<>!~ ]", spec, maxsplit=1)[0]))
    return names


def _imported_distributions() -> set[str]:
    by_module = packages_distributions()
    found = set()
    for path in (REPO / "app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Import):
                tops = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                tops = [node.module.split(".")[0]]
            else:
                continue
            for top in tops:
                found.update(_normalized(d) for d in by_module.get(top, []))
    return found


def test_every_declared_runtime_dependency_is_used():
    unused = _declared() - _imported_distributions() - set(USED_WITHOUT_IMPORT)
    assert unused == set()


def test_every_listed_exception_is_still_declared():
    assert set(USED_WITHOUT_IMPORT) <= _declared()
