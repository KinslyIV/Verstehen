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

from bench import processes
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
    }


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


def measure(variant_name: str, build: Path, output: Path) -> None:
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
    origin = time.monotonic()
    app.start()
    sampler = Sampler(app, origin)
    sampler.start()
    slept = asleep()
    result: dict = {
        "build": build.name,
        "variant": variant_name,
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
        ):
            action = action or (lambda: page.await_page(DRAG, "drag", 60))
            result[f"{name}_blank"] = run.blank(action)
            result[f"{name}_frames"] = run.frames(action)
        run.wheel(10, 100_000, 0.05)
        time.sleep(2)

        page.click(COMPOSER)
        page.type("Explain the secant slope once more, slowly.")
        page.drain()
        peak = {"renderer_mb": 0.0, "app_mb": 0.0, "heap_mb": 0.0}
        page.evaluate("__bench.startFrames()")
        result["first_text_ms"] = round(
            page.timed(
                text_shown("STREAM-0"),
                lambda: page.click("button", "Send"),
                "first streamed text",
            )
        )
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            now = run.read()
            peak = {key: max(value, now[key]) for key, value in peak.items()}
            if page.evaluate(f"{THREAD}.textContent.includes('STREAM-END-0')"):
                break
            time.sleep(0.5)
        result["stream_frames"] = gap_figures(
            page.evaluate("__bench.stopFrames()")["gaps"]
        )
        tasks = [task["ms"] for task in page.drain()[1]]
        result["stream_long_tasks"] = {
            "number": len(tasks),
            "total_ms": round(sum(tasks)),
            "longest_ms": round(max(tasks, default=0)),
        }
        result["stream_peak"] = peak
        page.wait_for(
            "!document.querySelector('[data-testid=\"working-indicator\"]')",
            "turn end",
            90,
        )
        result["pinned_after_stream"] = page.evaluate(
            f"{THREAD}.scrollHeight - {THREAD}.clientHeight - {THREAD}.scrollTop"
        )
        run.stage("streamed")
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
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result).replace(str(Path.home()), "~"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", default="qt")
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    become_subreaper()
    try:
        measure(arguments.variant, arguments.build, arguments.output)
    except BaseException:
        traceback.print_exc()
        os._exit(1)
    os._exit(0)
