"""Every Task in the app is built through its validating constructor (AGENTS rule 11)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[2] / "app"


def find_bypasses(source: str) -> list[str]:
    """Return a description of each way the source could skip Task validation."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and node.attr in {"__new__", "__setattr__", "__dict__"}:
            found.append(f"line {node.lineno}: attribute {node.attr}")
        if isinstance(node, ast.Name) and node.id in {"setattr", "vars"}:
            found.append(f"line {node.lineno}: {node.id}")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"model_construct", "construct"}
        ):
            found.append(f"line {node.lineno}: {node.func.attr}")
    return found


@pytest.mark.parametrize(
    "snippet",
    [
        "Task.__new__(Task)",
        "object.__setattr__(task, 'status', 1)",
        "object.__new__(Task)",
        "setattr(task, 'status', 1)",
        "task.__dict__['status'] = 1",
        "vars(task)",
        "Task.construct()",
    ],
)
def test_the_scanner_detects_each_bypass(snippet: str) -> None:
    assert find_bypasses(snippet)


def test_app_has_no_way_around_the_task_constructor() -> None:
    problems = {
        str(path.relative_to(APP)): found
        for path in sorted(APP.rglob("*.py"))
        if (found := find_bypasses(path.read_text()))
    }
    assert problems == {}


def test_the_loader_calls_the_task_constructor() -> None:
    tree = ast.parse((APP / "db" / "loaders.py").read_text())
    function = next(
        n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "task_from_row"
    )
    calls = [
        n.func.id
        for n in ast.walk(function)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    ]
    assert "Task" in calls
