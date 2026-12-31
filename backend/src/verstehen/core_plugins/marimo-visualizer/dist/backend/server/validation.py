"""Checks a notebook in stages: syntax, marimo lint, layout rules, then a real run."""

import ast
import re
import time

from marimo._ast.parse import parse_notebook
from marimo._lint.linter import Linter
from starlette.responses import JSONResponse

from .layout_audit import NOTHING_SHOWN, audit_layout_quality
from .notebook_ast import find_apps, is_attribute, is_run_guard
from .validators import run_connected

MAX_SOURCE_BYTES = 200_000
LESSON_RUN_SECONDS = 12
PROJECT_RUN_SECONDS = 60
FILENAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,80}\.py")


def brief_failure(text, code, filename="visualizer.py"):
    """The error and the lesson line that caused it. The full traceback costs tokens."""
    found = list(
        re.finditer(
            r"(?m)^\s*((?:\w+\.)*\w*(?:Error|Exception|Interrupt|Iteration|Exit|Warning)\b(?::.*)?)$",
            text,
        )
    )
    if not found:
        return text[-1500:]
    message = re.sub(r"\s*\n\s*", "\n", text[found[-1].start() :].strip())[:600]
    helpers = [
        (n.lineno, n.end_lineno)
        for n in ast.walk(ast.parse(code))
        if isinstance(n, ast.FunctionDef) and n.name.startswith("lh_")
    ]
    lines = [int(n) for n in re.findall(rf'{re.escape(filename)}", line (\d+)', text)]
    lines = [
        n
        for n in lines
        if n <= len(code.splitlines()) and not any(a <= n <= b for a, b in helpers)
    ]
    at = code.splitlines()[lines[-1] - 1].strip() if lines else ""
    return message + (f"\nAt: {at[:240]}" if at and at != "app.run()" else "")


async def validate(validators, request, data, *, project=False):
    """In a project, layout findings are warnings and a run may take 60 seconds, not 12."""
    start = time.perf_counter()
    filename = str(data.get("filename"))
    if not FILENAME.fullmatch(filename):
        filename = "visualizer.py"
    limit = PROJECT_RUN_SECONDS if project else LESSON_RUN_SECONDS
    warnings = []

    def reply(**kwargs):
        elapsed = round((time.perf_counter() - start) * 1000)
        return JSONResponse(dict(**kwargs, warnings=warnings, durationMs=elapsed))

    stage = "syntax"
    try:
        code = data["code"].removeprefix("\ufeff")
        if len(code.encode()) > MAX_SOURCE_BYTES:
            raise ValueError("Notebook too large")
        tree = ast.parse(code)
        stage = "marimo"
        notebook = parse_notebook(code)
        if (
            not notebook
            or not notebook.valid
            or not notebook.cells
            or not find_apps(tree)
        ):
            raise ValueError(
                "Expected import marimo, app = marimo.App(...) and @app.cell functions"
            )
        engine = Linter()._rule_engine_for_file(filename)
        diagnostics = await engine.check_notebook(notebook, code)
        errors = []
        for d in diagnostics:
            if d.code == "MF007":  # Markdown indentation has no effect on the lesson.
                continue
            target = errors if d.severity.value == "breaking" else warnings
            target.append(f"{d.code} line {d.line}: {d.message}")
        if errors:
            raise ValueError("; ".join(errors))
        # Reject static layout violations before starting a Python subprocess.
        layout_errors, layout_warnings = audit_layout_quality(tree)
        warnings.extend(layout_warnings)
        if project:
            warnings.extend(layout_errors)
        elif layout_errors:
            return reply(ok=False, stage="layout", error="; ".join(layout_errors))
        # A missing run guard would let Python silently skip every cell.
        if not any(
            is_run_guard(n)
            or (
                isinstance(n, ast.Expr)
                and isinstance(n.value, ast.Call)
                and is_attribute(n.value.func, "app", "run")
            )
            for n in tree.body
        ):
            code += "\napp.run()\n"
        stage = "runtime"
        timeout = min(limit, max(0.1, float(data.get("timeoutSeconds", limit))))
        report = {}
        error = await run_connected(
            validators, request, code, timeout, report, filename
        )
        warnings.extend(f"Interaction note {note}" for note in report.get("notes", ()))
        if error:
            return reply(
                ok=False, stage=stage, error=brief_failure(error, code, filename)
            )
        if NOTHING_SHOWN in warnings and not project:
            warnings.remove(NOTHING_SHOWN)
            return reply(ok=False, stage="layout", error=NOTHING_SHOWN)
        return reply(ok=True, sliders=report.get("tested", 0))
    except Exception as exc:
        return reply(ok=False, stage=stage, error=str(exc)[-1500:])
