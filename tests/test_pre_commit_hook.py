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


def test_the_hook_runs_the_format_lint_type_and_unit_test_checks():
    """PROCESS.md: format, lint, type and unit tests, in the hook and in npm run check."""
    for command in ("ruff format --check .", "ruff check .", "pyright", 'pytest -q -m "not db"'):
        assert command in SCRIPTS["check:commit"]
        assert command in SCRIPTS["check"]


def test_ci_runs_the_same_static_checks():
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    for command in ("uv run ruff format --check .", "uv run ruff check .", "uv run pyright"):
        assert f"run: {command}\n" in workflow


def test_each_dependency_group_is_checked_alone_in_an_isolated_environment():
    """PROCESS.md: the backend imports with only `server`, EDGAR Research with only `context`."""
    assert SCRIPTS["check:server"] == (
        "uv run --isolated --frozen --only-group server python -m scripts.check_imports app"
    )
    assert SCRIPTS["check:context"] == (
        "uv run --isolated --frozen --only-group context "
        "python -m scripts.check_imports app.edgar_research"
    )


def test_npm_run_check_and_ci_run_both_group_checks():
    workflow = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
    for script in ("check:server", "check:context"):
        assert f"npm run --silent {script}" in SCRIPTS["check"]
        assert f"run: {SCRIPTS[script]}\n" in workflow
