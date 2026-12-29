"""One launch of the harness's long lesson for one build: open, scroll, fling, stream, close.
Run alternating launches with `pair.sh`, then `summary.py` over the outputs; see README.md."""

import argparse
import json
import os
import shutil
import tempfile
import time
import traceback
from pathlib import Path

from bench import contention, processes
from bench.launcher import (
    App,
    app_environment,
    become_subreaper,
    free_port,
    load_variant,
)
from bench.run import INTERACTIVE, wait_for_start
from bench.sampler import Sampler
from bench.scenarios import COMPOSER, THREAD, THREAD_SELECTOR, link, text_shown
from bench.seed import model_script, seed

ROW = "[data-slot=message-scroller-item]"
# Outside load above this before a launch means the run is not worth taking.
CONTENDED_CORES = 5
# Visible rows with nothing in them, counted in each frame just before it paints.
WATCH_BLANK = f"""(() => {{
  const view = {THREAD};
  const run = window.__blank = {{frames: 0, blank: 0, worst: 0, active: true}};
  const tick = () => {{
    if (!run.active) return;
    const {{top, bottom}} = view.getBoundingClientRect();
    let empty = 0;
    for (const row of view.querySelectorAll('{ROW}')) {{
      if (row.firstElementChild) continue;
      const box = row.getBoundingClientRect();
      if (box.height && box.bottom > top && box.top < bottom) empty++;
    }}
    run.frames++;
    if (empty) run.blank++;
    run.worst = Math.max(run.worst, empty);
    requestAnimationFrame(tick);
  }};
  requestAnimationFrame(tick);
}})()"""
# Jumps as a scrollbar drag makes them: the position changes between frames, not inside one.
DRAG = f"""new Promise((done) => {{
  const view = {THREAD};
  const places = [0.8, 0.55, 0.3, 0.05, 0.45, 0.9, 0.2, 0.65, 0, 1];
  const next = () => {{
    if (!places.length) return done(true);
    view.scrollTop = places.shift() * (view.scrollHeight - view.clientHeight);
    setTimeout(next, 120);
  }};
  setTimeout(next, 0);
}})"""


def asleep() -> float:
    """Seconds this machine has spent suspended since boot."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.monotonic()


def gap_figures(gaps: list[float]) -> dict:
    gaps = sorted(gaps)
    return {
        "frames": len(gaps),
        "p50_ms": round(gaps[len(gaps) // 2], 1),
        "p95_ms": round(gaps[int(len(gaps) * 0.95)], 1),
        "max_ms": round(gaps[-1], 1),
        "over_50ms": sum(gap > 50 for gap in gaps),
        # Shares of gaps that missed one, two or three refreshes, clear of 60 Hz jitter.
        **{
            f"share_over_{mark}ms": round(sum(gap > at for gap in gaps) / len(gaps), 3)
            for mark, at in ((17, 20), (33, 37), (50, 54))
        },
    }


TRACE_CATEGORIES = ["devtools.timeline", "blink.user_timing", "blink_gc", "v8"]


class Trace:
    """The renderer's garbage collections, placed on the page's `performance.now()` clock."""

    def __init__(self, page) -> None:
        self.page = page
        self.events: list[dict] = []
        page.cdp.handlers["Tracing.dataCollected"] = lambda found: self.events.extend(
            found["value"]
        )
        config = {"includedCategories": TRACE_CATEGORIES}
        page.cdp.call(
            "Tracing.start", {"transferMode": "ReportEvents", "traceConfig": config}
        )
        self.mark = page.evaluate("performance.mark('bench-trace').startTime")

    def collections(self) -> list[dict]:
        """Every collection slice on the page's main thread, as `{name, start, ms}`."""
        self.page.cdp.call("Tracing.end")
        self.page.cdp.wait_event("Tracing.tracingComplete", 60)
        mark = next(e for e in self.events if e["name"] == "bench-trace")
        thread = (mark["pid"], mark["tid"])
        opened: dict[str, list[float]] = {}
        found = []
        for event in sorted(self.events, key=lambda e: e.get("ts", 0)):
            name = event["name"]
            if (event.get("pid"), event.get("tid")) != thread or "GC" not in name:
                continue
            start = self.mark + (event["ts"] - mark["ts"]) / 1000
            if event["ph"] == "X":
                ms = event.get("dur", 0) / 1000
            elif event["ph"] == "B":
                opened.setdefault(name, []).append(start)
                continue
            elif event["ph"] == "E" and opened.get(name):
                begun = opened[name].pop()
                start, ms = begun, start - begun
            else:
                continue
            found.append({"name": name, "start": start, "ms": ms})
        return found


def overlap(spans: list[dict], start: float, end: float) -> float:
    """Milliseconds of `[start, end]` covered by any of the spans; nested spans count once."""
    covered, reached = 0.0, start
    for span in sorted(spans, key=lambda s: s["start"]):
        begin = max(span["start"], reached)
        finish = min(span["start"] + span["ms"], end)
        if finish > begin:
            covered += finish - begin
            reached = finish
    return covered


def long_gaps(frames: dict, spans: list[dict], sent: float) -> list[dict]:
    """Each frame gap over 50 ms, when it fell after Send, and the collections inside it."""
    found, start = [], frames["from"]
    for gap in frames["gaps"]:
        end = start + gap
        if gap > 54:
            inside = [
                s for s in spans if s["start"] < end and s["start"] + s["ms"] > start
            ]
            names = sorted({s["name"] for s in inside if s["ms"] > 1})
            found.append(
                {
                    "at_ms": round(start - sent),
                    "gap_ms": round(gap),
                    "gc_ms": round(overlap(spans, start, end)),
                    "gc": names,
                }
            )
        start = end
    return found


def collection_totals(spans: list[dict], start: float, end: float) -> dict:
    totals: dict[str, dict] = {}
    for span in spans:
        if start <= span["start"] < end:
            total = totals.setdefault(
                span["name"], {"number": 0, "total_ms": 0, "longest_ms": 0}
            )
            total["number"] += 1
            total["total_ms"] = round(total["total_ms"] + span["ms"], 1)
            total["longest_ms"] = round(max(total["longest_ms"], span["ms"]), 1)
    return totals


def footprint(pid: int) -> float:
    memory = processes.read_memory(pid)
    return (memory.pss + memory.swap) / 1024 if memory else 0.0


class Run:
    def __init__(self, app: App, page, renderer: int) -> None:
        self.app, self.page, self.renderer = app, page, renderer
        self.memory: dict[str, dict] = {}

    def read(self) -> dict:
        """The page renderer alone, and every process of the app except the launcher."""
        launched = self.app.pid
        total = sum(footprint(p) for p in self.app.descendants() if p != launched)
        metrics = self.page.metrics()
        return {
            "renderer_mb": round(footprint(self.renderer), 1),
            "app_mb": round(total, 1),
            "heap_mb": round(metrics["JSHeapUsedSize"] / 2**20, 1),
            "nodes": metrics["Nodes"],
            "elements": self.page.evaluate("document.getElementsByTagName('*').length"),
        }

    def stage(self, name: str) -> None:
        self.memory[name] = self.read()
        print(name, self.memory[name], flush=True)

    def frames(self, action) -> dict:
        self.page.evaluate("__bench.startFrames()")
        action()
        return gap_figures(self.page.evaluate("__bench.stopFrames()")["gaps"])

    def blank(self, action) -> dict:
        self.page.evaluate(WATCH_BLANK)
        action()
        time.sleep(0.3)
        found = self.page.evaluate("(__blank.active = false, __blank)")
        return {key: found[key] for key in ("frames", "blank", "worst")}

    def wheel(self, ticks: int, delta: float, pause: float) -> None:
        box = self.page.point(THREAD_SELECTOR)
        for _ in range(ticks):
            self.page.wheel(box["x"], box["y"], delta)
            time.sleep(pause)

    def scroll(self) -> None:
        """The harness's lesson scroll."""
        self.wheel(20, -500, 0.05)
        self.wheel(20, 500, 0.05)

    def fling(self) -> None:
        self.wheel(30, -3000, 0.016)
        time.sleep(0.5)
        self.wheel(30, 3000, 0.016)

    def page_keys(self) -> None:
        self.page.evaluate(f"{THREAD}.focus()")
        for key, code, number in (
            ("PageUp", "PageUp", 33),
            ("PageDown", "PageDown", 34),
        ):
            for _ in range(15):
                params = {"key": key, "code": code, "windowsVirtualKeyCode": number}
                self.page.cdp.call(
                    "Input.dispatchKeyEvent", {"type": "keyDown", **params}
                )
                self.page.cdp.call(
                    "Input.dispatchKeyEvent", {"type": "keyUp", **params}
                )
                time.sleep(0.12)

    def reading(self) -> None:
        """Unbroken slow scrolling across the moment a cleanup would fall due."""
        for _ in range(3):
            self.wheel(30, -120, 0.05)
            self.wheel(30, 120, 0.05)


def stream(run: Run, result: dict, short: bool, traced: bool) -> None:
    """Send one turn and record its frames; `short` leaves out the memory polling."""
    page = run.page
    page.click(COMPOSER)
    page.type("Explain the secant slope once more, slowly.")
    page.drain()
    run.stage("typed")
    characters = page.evaluate(f"{THREAD}.textContent.length")
    peak = {"renderer_mb": 0.0, "app_mb": 0.0, "heap_mb": 0.0}
    trace = Trace(page) if traced else None
    page.evaluate("__bench.startFrames()")
    page.evaluate(
        f"void __bench.untilText({json.dumps(THREAD_SELECTOR)}, 'STREAM-END-0')"
        ".then(() => (window.__ended = performance.timeOrigin + performance.now()))"
    )
    result["first_text_ms"] = round(
        page.timed(
            text_shown("STREAM-0"),
            lambda: page.click("button", "Send"),
            "first streamed text",
        )
    )
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline and not page.evaluate("window.__ended ?? 0"):
        if not short:
            now = run.read()
            peak = {key: max(value, now[key]) for key, value in peak.items()}
        time.sleep(0.5)
    ended = page.evaluate("window.__ended")
    frames = page.evaluate("__bench.stopFrames()")
    result["stream_frames"] = gap_figures(frames["gaps"])
    result["stream_ms"] = round(ended - page.last_start_ms - result["first_text_ms"])
    tasks = page.drain()[1]
    result["stream_long_tasks"] = {
        "number": len(tasks),
        "total_ms": round(sum(task["ms"] for task in tasks)),
        "longest_ms": round(max((task["ms"] for task in tasks), default=0)),
    }
    if trace:
        spans = trace.collections()
        sent = page.last_start_ms - page.evaluate("performance.timeOrigin")
        result["long_gaps"] = long_gaps(frames, spans, sent)
        result["collections"] = collection_totals(spans, sent, frames["to"])
    if not short:
        result["stream_peak"] = peak
    page.wait_for(
        "!document.querySelector('[data-testid=\"working-indicator\"]')",
        "turn end",
        90,
    )
    result["characters_shown"] = (
        page.evaluate(f"{THREAD}.textContent.length") - characters
    )
    result["pinned_after_stream"] = page.evaluate(
        f"{THREAD}.scrollHeight - {THREAD}.clientHeight - {THREAD}.scrollTop"
    )
    run.stage("streamed")


def measure(
    variant_name: str, build: Path, output: Path, short: bool, traced: bool
) -> None:
    workspace = Path(tempfile.mkdtemp(prefix="verstehen-window-"))
    data_dir = workspace / "data"
    data_dir.mkdir()
    manifest = seed(data_dir, workspace, 2)
    script = workspace / "script.json"
    script.write_text(json.dumps(model_script(2, manifest["scans"], False)))
    variant = load_variant(variant_name)
    port = free_port()
    env = app_environment(variant, data_dir, script, port)
    env["VERSTEHEN_SPA_DIR"] = str(build.resolve())
    app = App(variant, env, workspace / "app.log")
    # Cores the rest of the machine used just before, so a disturbed run can be told apart.
    busy = round(contention.cores_before(10), 2)
    if busy > CONTENDED_CORES:
        raise SystemExit(f"contended: {busy} cores busy before the run")
    origin = time.monotonic()
    app.start()
    sampler = Sampler(app, origin)
    sampler.start()
    slept = asleep()
    result: dict = {
        "build": build.name,
        "variant": variant_name,
        "busy_cores": busy,
        "load": os.getloadavg()[0],
    }
    try:
        log = data_dir / "logs" / "verstehen.log"
        _, page, _ = wait_for_start(app, port, log, sampler)
        page.await_page(INTERACTIVE, "interactive", 60)
        sampler.take("interactive")
        renderers = [p for p, c in sampler.classes().items() if c == "renderer"]
        run = Run(app, page, max(renderers, key=footprint))
        lesson = manifest["long"]
        light = manifest["chats"][0]
        time.sleep(10)
        run.stage("idle")
        page.drain()
        result["open_ms"] = round(
            page.timed(
                text_shown(lesson["marker"]),
                lambda: page.click(link(lesson["id"])),
                "long lesson visible",
            )
        )
        time.sleep(1)
        result["gap_from_end_px"] = page.evaluate(
            f"{THREAD}.scrollHeight - {THREAD}.clientHeight - {THREAD}.scrollTop"
        )
        result["reading_frames"] = run.frames(run.reading)
        time.sleep(8)
        result["open_long_tasks_ms"] = [t["ms"] for t in page.drain()[1]]
        run.stage("open")
        result["scroll_frames"] = run.frames(run.scroll)
        time.sleep(3)
        run.stage("scrolled")
        for name, action in (
            ("fling", run.fling),
            ("drag", None),
            ("page_keys", run.page_keys),
        )[: 0 if short else None]:
            action = action or (lambda: page.await_page(DRAG, "drag", 60))
            result[f"{name}_blank"] = run.blank(action)
            result[f"{name}_frames"] = run.frames(action)
        run.wheel(10, 100_000, 0.05)
        time.sleep(2)

        stream(run, result, short, traced)
        if not short:
            page.click(link(light["id"]))
            time.sleep(10)
            run.stage("closed")
        result["memory"] = run.memory
        result["page_errors"] = page.errors[:10]
    finally:
        sampler.stop()
        app.stop()
        shutil.rmtree(workspace, ignore_errors=True)
    if asleep() - slept > 1:
        raise SystemExit("the machine slept during the run")
    ran = contention.others(
        sampler.samples, sampler.samples[0]["t"], sampler.samples[-1]["t"]
    )
    result["other_cores"] = round(ran[0], 2)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result).replace(str(Path.home()), "~"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", default="qt")
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--short", action="store_true", help="open, scroll and stream")
    parser.add_argument("--trace", action="store_true", help="record collections")
    arguments = parser.parse_args()
    become_subreaper()
    try:
        measure(
            arguments.variant,
            arguments.build,
            arguments.output,
            arguments.short,
            arguments.trace,
        )
    except BaseException:
        traceback.print_exc()
        os._exit(1)
    os._exit(0)
