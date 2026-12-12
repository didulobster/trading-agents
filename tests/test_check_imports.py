"""scripts/check_imports.py, behind npm run check:server and check:context."""

import ast
from pathlib import Path

from scripts.check_imports import failures, imported_names, modules


def test_imports_inside_functions_are_found():
    source = "import os\nfrom a.b import c\n\ndef f():\n    import lazy_dep\n"

    assert imported_names(source) == {"os", "a.b", "lazy_dep"}


def test_relative_and_future_imports_are_not_names_to_import():
    source = "from __future__ import annotations\nfrom . import sibling\nfrom .x import y\n"

    assert imported_names(source) == set()


def test_modules_lists_the_package_and_its_submodules(tmp_path, monkeypatch):
    (tmp_path / "pkg" / "sub").mkdir(parents=True)
    for name in ("pkg/__init__.py", "pkg/a.py", "pkg/sub/__init__.py", "pkg/sub/b.py"):
        (tmp_path / name).write_text("")
    monkeypatch.chdir(tmp_path)

    assert [m for m, _ in modules("pkg")] == ["pkg", "pkg.a", "pkg.sub", "pkg.sub.b"]


def test_a_missing_dependency_is_reported_with_the_module_needing_it(tmp_path, monkeypatch):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "uses.py").write_text("def f():\n    import not_installed_anywhere\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))

    [line] = failures(["pkg"])

    assert line.startswith("pkg.uses: import not_installed_anywhere:")


def test_a_migrations_file_is_scanned_but_never_executed(tmp_path, monkeypatch):
    (tmp_path / "pkg" / "migrations").mkdir(parents=True)
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "migrations" / "env.py").write_text(
        "import json\nraise RuntimeError('ran the migrations')\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))

    assert failures(["pkg"]) == []


def test_no_app_module_runs_a_coroutine_when_imported():
    """The import check executes every module. A script calling asyncio.run at
    module level would run its probe there, against the database and a paid
    API, so entry points keep it under `if __name__ == "__main__"`."""
    offenders = [
        f"{path}:{node.lineno}"
        for path in (Path(__file__).resolve().parents[1] / "app").rglob("*.py")
        for node in ast.parse(path.read_text()).body
        if isinstance(node, ast.Expr) and "asyncio.run(" in ast.unparse(node)
    ]
    assert offenders == []
