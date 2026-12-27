"""Text operations on saved notebook source."""

import re
from typing import TypedDict

from .contract import positive
from .runtime import MAX_CODE_BYTES

HELPER_CELL = re.compile(
    r"^@app\.cell\r?\ndef _\([^)]*\):\r?\n    def lh_[\s\S]*?\r?\n"
    r"    return \(?((?:lh_\w+(?:, |,)?)+)\)?\r?\n",
    re.M,
)


class Window(TypedDict):
    startLine: int
    endLine: int
    totalLines: int


def apply_exact_edit(source: str, edit: object) -> str:
    """Replace the one occurrence of `edit["before"]` with `edit["after"]`."""
    if not isinstance(edit, dict):
        raise ValueError("Expected an edit object")
    before, after = edit.get("before"), edit.get("after")
    if not isinstance(before, str) or not before or not isinstance(after, str):
        raise ValueError("Invalid edit strings")
    if max(len(before.encode()), len(after.encode())) > MAX_CODE_BYTES:
        raise ValueError("Invalid edit strings")
    if before == after:
        raise ValueError("Edit makes no change")
    # Saved cells are indented inside functions; the teacher wrote them flush left.
    if before not in source and "\n" in before and indented(before) in source:
        before, after = indented(before), indented(after)
    at = source.find(before)
    if at < 0 or source.find(before, at + 1) >= 0:
        raise ValueError("Edit anchor must match exactly once; read the current source")
    return source[:at] + after + source[at + len(before) :]


def indented(text: str) -> str:
    return re.sub(r"\n(?=[^\n])", "\n    ", text)


def line_window(code: str, start: object, count: object) -> tuple[str, Window]:
    first = positive(1 if start is None else start, "startLine")
    size = positive(80 if count is None else count, "lineCount")
    if size > 200:
        raise ValueError("lineCount cannot exceed 200")
    lines = code.split("\n")
    if first > len(lines):
        raise ValueError(f"startLine exceeds {len(lines)} lines")
    window = Window(
        startLine=first,
        endLine=min(first + size - 1, len(lines)),
        totalLines=len(lines),
    )
    return "\n".join(lines[first - 1 : first - 1 + size]), window


def without_helpers(code: str) -> str:
    """Leave the plugin's own helper cell out of what the teacher reads; it is added back on save."""
    return HELPER_CELL.sub(
        lambda match: f"# Plugin helper cell, not shown: {match[1]}\n", code, count=1
    )
