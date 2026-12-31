"""Run by path in a validator process: `JOB NOTES RECEIPT TOKEN`, or a standby
`DEADLINE`. Installs the offline guard, runs the notebook once, moves its sliders."""

import importlib.util
import json
import os
import runpy
import sys
from pathlib import Path


def _install_guard():
    spec = importlib.util.spec_from_file_location(
        "_lh_offline", Path(__file__).with_name("offline.py")
    )
    spec.loader.exec_module(importlib.util.module_from_spec(spec))


_PROJECT = os.environ.get("LH_PROJECT_DIR")
if _PROJECT is None:
    _install_guard()


def _accept_once():
    """Import the heavy packages, then wait on stdin for one job."""
    import threading
    import time

    deadline = float(sys.argv[1])
    stop = threading.Timer(max(0, deadline - time.monotonic()), os._exit, (0,))
    stop.daemon = True
    stop.start()
    import marimo, marimo._output.mpl, numpy, plotly.graph_objects, plotly.io, wigglystuff  # noqa

    print("READY", flush=True)
    # The final newline commits the job; an incomplete write can never run user code.
    line = sys.stdin.buffer.readline()
    if not line.endswith(b"\n") or time.monotonic() >= deadline:
        os._exit(0)
    stop.cancel()
    job = json.loads(line)
    with open(os.devnull, "rb") as null:
        os.dup2(null.fileno(), 0)
    os.chdir(job["cwd"])
    sys.argv = [sys.argv[0], job["path"], job["notes"], job["receipt"], job["token"]]


if len(sys.argv) == 2:
    _accept_once()

sys.argv = sys.argv[1:]
_path, _notes, _receipt, _token = sys.argv
# The notebook sees only its own path and the notes file.
del sys.argv[2:]

import marimo as mo  # noqa: E402

if _PROJECT is not None:
    sys.path.insert(0, _PROJECT)


def _execute():
    # Run the submitted source unchanged, including its own __main__ guard.
    original = mo.App.run
    captured = None

    def capture(self, *args, **kwargs):
        nonlocal captured
        result = original(self, *args, **kwargs)
        if captured is None and getattr(sys.modules["__main__"], "app", None) is self:
            captured = self, result[1]
        return result

    mo.App.run = capture
    try:
        app = runpy.run_path(_path, run_name="__main__").get("app")
    finally:
        mo.App.run = original
    if captured is not None and captured[0] is app:
        return captured
    return app, app.run()[1] if app is not None else {}


_app, _defs = _execute()
sys.stdout.flush()
Path(_receipt).write_text(_token, encoding="utf-8")


# Advice only: a slow or failed probe cannot invalidate a successful notebook.
def _probe_sliders(app, defs, notes_path, budget=2.5):
    import json

    def report(notes, tested):
        notes_path.write_text(
            json.dumps(dict(notes=notes, tested=tested)), encoding="utf-8"
        )

    report([], 0)
    sliders = []
    for name, control in defs.items():
        if type(control) is not mo.ui.slider:
            continue
        stops = control.steps or None
        lo, hi = (0, len(stops) - 1) if stops else (control.start, control.stop)
        step = 1 if stops else (control.step or (hi - lo) / 100)
        picks = sorted(
            {
                min(hi, lo + round((hi - lo) * part / step) * step)
                for part in (0, 0.2, 0.4, 0.6, 0.8, 1)
            }
        )
        if len(picks) >= 5:
            sliders.append((name, control, picks))
    if not sliders:
        return
    source = Path(_path).read_text(encoding="utf-8")
    if any(word in source for word in ("mo.state(", "open(", "mo.stop(")):
        return
    import threading

    stop = threading.Timer(budget, os._exit, (0,))
    stop.daemon = True
    stop.start()
    import base64
    import hashlib
    import html
    import math
    import re

    import numpy as np

    noise = re.compile(
        r"""(object-id|random-id|id|data-[a-z-]*id)=['"][^'"]*['"]|&quot;uid&quot;:&quot;[^&]*&quot;"""
    )
    figure = re.compile(r"data-figure='([^']*)'")

    def extent(fig, axis):
        low, high = math.inf, -math.inf
        for trace in fig.get("data", ()):
            data = trace.get(axis)
            if isinstance(data, dict):
                data = np.frombuffer(
                    base64.b64decode(data["bdata"]), dtype=data["dtype"]
                )
            for value in data if data is not None else ():
                if isinstance(value, (int, float, np.number)) and math.isfinite(value):
                    low, high = min(low, value), max(high, value)
        return low, high

    def axes(fig):
        layout = fig.get("layout", {})
        title = (layout.get("title") or {}).get("text") or "untitled"
        spans = {}
        if all(
            t.get("type", "scatter") in ("scatter", "scattergl", "bar")
            for t in fig.get("data", ())
        ):
            for axis in "xy":
                if (layout.get(axis + "axis") or {}).get("range") is None:
                    spans[axis] = extent(fig, axis)
        return title[:40], spans

    def summarize(outputs):
        digest = hashlib.blake2b(digest_size=16)
        figures = []
        for out in outputs:
            if out is None:
                continue
            text = mo.as_html(out).text
            clean = noise.sub("", text).encode()
            digest.update(len(clean).to_bytes(8, "little"))
            digest.update(clean)
            for match in figure.finditer(text):
                figures.append(axes(json.loads(html.unescape(match[1]))))
        return digest.digest(), figures

    def loose_axes(runs):
        loose = {}
        for figs in zip(*runs):
            for axis in "xy":
                if not all(axis in spans for _, spans in figs):
                    continue
                spans = [spans[axis] for _, spans in figs]
                size = max((b - a for a, b in spans if b >= a), default=0)
                if (
                    size
                    and max(
                        abs(a - c) + abs(b - d)
                        for a, b in spans
                        for c, d in spans
                        if b >= a and d >= c
                    )
                    > size * 0.1
                ):
                    loose[f"{axis} ('{figs[0][0]}')"] = None
        return loose

    notes, tested, moving = [], 0, {}
    # A slider can belong to a view that is not selected right now.
    views = any(
        type(control) in (mo.ui.radio, mo.ui.dropdown, mo.ui.tabs)
        for control in defs.values()
    )
    cells = list(app._cell_manager.cells())
    for name, control, picks in sliders:
        home = next(
            (cell for cell in cells if cell is not None and name in cell.defs), None
        )
        if home is None:
            continue
        # Convert like a real move does, so an integer slider stays an integer.
        values = [control._convert_value(pick) for pick in picks]
        known = {key: defs[key] for key in home.defs if key in defs}
        original, seen, runs = control._value, set(), []
        try:
            for value in values:
                control._value = value
                # marimo leaves the replaced cell out of the outputs, so the slider itself is not compared.
                signature, figures = summarize(app.run(defs=known)[0])
                seen.add(signature)
                runs.append(figures)
        except Exception as error:
            cause = error.__cause__ or error
            notes.append(
                f"[slider-error]: '{name}' = {value:g} fails with {type(cause).__name__}: {str(cause)[:160]}. Guard that value or narrow the range."
            )
        else:
            different = len(seen)
            if different <= 2 and not (views and different == 1):
                what = (
                    "nothing changes"
                    if different == 1
                    else "the result changes only once"
                )
                notes.append(
                    f"[inert-control]: Moving '{name}' from {values[0]:g} to {values[-1]:g} ({len(values)} positions tried): {what}. Pick a range, scale or model where each part of the slider visibly changes the chart."
                )
            else:
                tested += 1
                for axis in loose_axes(runs):
                    moving.setdefault(axis, []).append(name)
        finally:
            control._value = original
        report(
            notes
            + [
                f"[free-axes]: The {axis} axis rescales as {', '.join(names)} moves, which hides the change. Give it a fixed range that fits every position."
                for axis, names in moving.items()
            ],
            tested,
        )


try:
    _probe_sliders(_app, _defs, Path(_notes))
except BaseException:
    pass
