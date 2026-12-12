"""npm run check enforces 80% coverage of app/ (docs/PROCESS.md). Lowering
the bar or narrowing what it measures has to fail here, not pass quietly."""

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COVERAGE = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["coverage"]
CHECK = json.loads((ROOT / "package.json").read_text())["scripts"]["check"]


def test_the_bar_is_80_percent():
    assert COVERAGE["report"]["fail_under"] == 80


def test_all_of_app_is_measured():
    assert COVERAGE["run"]["source"] == ["app"]
    assert "omit" not in COVERAGE["run"]


def test_npm_run_check_measures_coverage():
    assert "--cov" in CHECK.split()
