"""The pre-commit hook (docs/PROCESS.md) is wired end to end: npm install
points git at .githooks, and the hook runs a package.json script that exists."""

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".githooks" / "pre-commit"
SCRIPTS = json.loads((ROOT / "package.json").read_text())["scripts"]


def test_npm_install_points_git_at_the_hooks_directory():
    assert SCRIPTS["prepare"] == "git config core.hooksPath .githooks"


def test_the_hook_runs_a_script_package_json_defines():
    match = re.search(r"npm run (?:--silent )?(\S+)", HOOK.read_text())
    assert match is not None
    assert match.group(1) in SCRIPTS


def test_the_hook_is_executable():
    assert os.access(HOOK, os.X_OK)


def test_the_hook_runs_the_format_lint_and_unit_test_checks():
    """PROCESS.md: format, lint, type and unit tests. Type joins when pyright
    is clean (docs/STATUS.md)."""
    for command in ("ruff format --check .", "ruff check .", 'pytest -q -m "not db"'):
        assert command in SCRIPTS["check:commit"]
        assert command in SCRIPTS["check"]
