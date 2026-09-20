from __future__ import annotations

import ast
from pathlib import Path

from pydantic import BaseModel

from sma.protocol.schema import BreakingChange


class UsageMatch(BaseModel):
    breaking_change_id: str
    file_path: str
    line_start: int
    line_end: int
    snippet: str


def _dotted_name(node: ast.AST) -> str | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    else:
        return None
    return ".".join(reversed(parts))


class _CallVisitor(ast.NodeVisitor):
    def __init__(self, symbols: set[str]) -> None:
        self.symbols = symbols
        self.matches: list[tuple[str, ast.Call]] = []

    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted_name(node.func)
        if name in self.symbols:
            self.matches.append((name, node))
        self.generic_visit(node)


def _kwarg_hints(change: BreakingChange) -> list[str]:
    """Detection hints written as keyword-argument names, e.g. ``source=``.

    Hints that do not end in ``=`` (e.g. ``Charge.create``, ``list_sources``)
    are symbol fragments that add no filtering power beyond ``affected_symbols``,
    so they are ignored here.
    """
    return [
        hint.strip().rstrip("=")
        for hint in change.detection_hints
        if hint.strip().endswith("=") and hint.strip().rstrip("=")
    ]


def _hints_satisfied(change: BreakingChange, node: ast.Call) -> bool:
    hints = _kwarg_hints(change)
    if not hints:
        return True
    passed = {kw.arg for kw in node.keywords if kw.arg is not None}
    return any(hint in passed for hint in hints)


def find_usages(repo_path: Path, changes: list[BreakingChange]) -> list[UsageMatch]:
    symbol_to_change: dict[str, BreakingChange] = {}
    for change in changes:
        for symbol in change.affected_symbols:
            symbol_to_change[symbol] = change

    matches: list[UsageMatch] = []
    for py_file in sorted(repo_path.rglob("*.py")):
        source = py_file.read_text()
        try:
            tree = ast.parse(source)
        except SyntaxError:
            continue
        visitor = _CallVisitor(set(symbol_to_change))
        visitor.visit(tree)
        if not visitor.matches:
            continue
        lines = source.splitlines()
        for name, node in visitor.matches:
            change = symbol_to_change[name]
            if not _hints_satisfied(change, node):
                continue
            end_line = getattr(node, "end_lineno", node.lineno)
            snippet = "\n".join(lines[node.lineno - 1 : end_line])
            matches.append(
                UsageMatch(
                    breaking_change_id=change.id,
                    file_path=str(py_file.relative_to(repo_path)),
                    line_start=node.lineno,
                    line_end=end_line,
                    snippet=snippet,
                )
            )
    return matches
