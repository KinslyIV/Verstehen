"""Usage (under xvfb-run, with HARNESS on PYTHONPATH): probe.py MODE --spa DIR --out DIR.
Runs one fresh app (the real Qt shell, fake model) and writes run.json. See README.md."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECKOUT = HERE.parents[4]
HARNESS = Path(os.environ["HARNESS"])
sys.path[:0] = [str(HARNESS), str(HARNESS / "scripts" / "normal_use")]

from bench.cdp import CDP, CDPError, http_json  # noqa: E402
from bench.launcher import (  # noqa: E402
    App,
    Variant,
    app_environment,
    become_subreaper,
    free_port,
)
from bench.page import Page  # noqa: E402
from bench.sampler import Sampler  # noqa: E402
from bench.scenarios import COMPOSER, visible  # noqa: E402
from walk import ATTACHED, Walk  # noqa: E402

CENSUS = (HERE / "census.js").read_text()
# Whether the shell's CSP lets WebAssembly run, and whether code blocks got token colors.
HIGHLIGHTING = """(async () => ({
  wasm: await WebAssembly.compile(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0]))
    .then(() => 'allowed', (error) => error.message),
  blocks: document.querySelectorAll('[data-testid="md-code"]').length,
  colored: document.querySelectorAll('[data-testid="md-code"] span[style*="color"]').length
}))()"""
# Times every collection the idle cleanup asks for: how often it runs and how long it blocks.
WATCH_GC = """(() => {
  if (window.__gcLog || typeof gc !== 'function') return;
  const real = gc, log = (window.__gcLog = []);
  window.gc = (options) => {
    const at = performance.now();
    real(options);
    log.push({ at: Math.round(at), ms: Math.round(performance.now() - at) });
  };
})()"""
# Every frame gap over 80 ms with when it started, to set against the gc() log.
LONG_GAPS = """(() => {
  window.__gaps = [];
  let last = performance.now();
  const frame = (now) => {
    if (now - last > 80) window.__gaps.push({ at: Math.round(last), ms: Math.round(now - last) });
    last = now;
    requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
})()"""
FLAGS = "--allow-sandbox-debugging --disable-gpu"


def classes(sampler: Sampler) -> dict[int, str]:
    return sampler.classes()


def mib(kib: float) -> float:
    return round(kib / 1024, 1)


class Probe(Walk):
    def __init__(self, page, sampler, manifest, out: Path) -> None:
        super().__init__(page, sampler, manifest, out)
        self.out = out
        self.points: dict[str, dict] = {}

    def renderer_pid(self) -> int:
        found = [p for p, kind in self.sampler.classes().items() if kind == "renderer"]
        return max(found, key=lambda p: self.pss_of(p))

    def pss_of(self, pid: int) -> int:
        sample = self.sampler.samples[-1]
        memory = sample["procs"].get(str(pid))
        return memory[0] + memory[2] if memory else 0

    def point_memory(self, sample: dict) -> dict:
        kinds = self.sampler.classes()
        total = renderer = 0
        for pid, (pss, _private, swap) in sample["procs"].items():
            total += pss + swap
            if kinds.get(int(pid)) == "renderer":
                renderer += pss + swap
        return {"total_mb": mib(total), "renderer_mb": mib(renderer)}

    def record(self, name: str, quiet: float = 0, smaps: bool = False) -> dict:
        """Memory is the median of three samples; heap and nodes are read after them."""
        time.sleep(quiet)
        samples = []
        for _ in range(3):
            samples.append(self.point_memory(self.sampler.take(name)))
            time.sleep(0.3)
        point = sorted(samples, key=lambda s: s["renderer_mb"])[1]
        heap = self.page.cdp.call("Runtime.getHeapUsage")
        point |= {
            "heap_used_mb": round(heap["usedSize"] / 2**20, 1),
            "heap_total_mb": round(heap["totalSize"] / 2**20, 1),
            "embedder_mb": round(heap.get("embedderHeapUsedSize", 0) / 2**20, 1),
            "backing_mb": round(heap.get("backingStorageSize", 0) / 2**20, 1),
            "nodes": int(self.page.metrics().get("Nodes", 0)),
            "attached": self.page.evaluate(ATTACHED),
            "listeners": int(self.page.metrics().get("JSEventListeners", 0)),
        }
        if smaps:
            pid = self.renderer_pid()
            shutil.copyfile(f"/proc/{pid}/smaps", self.out / f"{name}.renderer.{pid}")
        self.points[name] = point
        print(name, point, flush=True)
        return point

    def peak_between(self, start: float, end: float) -> dict:
        inside = [s for s in self.sampler.samples if start <= s["t"] <= end]
        return max(
            (self.point_memory(s) for s in inside), key=lambda m: m["renderer_mb"]
        )

    def gc(self) -> None:
        for _ in range(2):
            self.page.cdp.call("HeapProfiler.collectGarbage")

    def screenshot(self, name: str) -> None:
        """Best effort: QtWebEngine on Xvfb sometimes never answers a capture."""
        try:
            super().screenshot(name)
        except CDPError as error:
            print("no screenshot", name, error, flush=True)

    def census(self, name: str) -> None:
        result = self.page.evaluate(f"({CENSUS})()")
        (self.out / f"census-{name}.json").write_text(json.dumps(result, indent=1))

    def snapshot(self, name: str) -> None:
        self.page.heap_snapshot(self.out / f"{name}.heapsnapshot")

    def open_a(self) -> None:
        """Open time, the peak while it opens, and what it holds when quiet."""
        start = self.sampler.take("open:start")["t"]
        self.page.evaluate("__bench.startFrames()")
        self.open_lesson("a")
        self.record("opened_at_once")
        time.sleep(1)
        gaps = self.page.evaluate("__bench.stopFrames()")["gaps"]
        self.time("open_max_frame_gap_ms", max(gaps))
        time.sleep(1)
        self.points["open_peak"] = self.peak_between(start, self.sampler.take()["t"])
        self.record("open_quiet", quiet=9, smaps=True)

    def attribute(self) -> None:
        self.record("idle", quiet=3, smaps=True)
        self.facts["gc_exposed"] = self.page.evaluate("typeof gc")
        self.open_a()
        self.census("open")
        self.gc()
        self.record("open_gc", quiet=1, smaps=True)
        self.screenshot("lesson")
        self.snapshot("open")
        self.panel("Side chat")
        self.page.point('[data-testid="side-thread-input"]')
        self.record("side_open", quiet=2, smaps=True)
        self.census("side")
        self.gc()
        self.record("side_gc", quiet=1)
        self.record("side_later", quiet=12, smaps=True)
        self.close_panel()
        self.record("side_closed", quiet=12, smaps=True)

    def split(self) -> None:
        """One lesson with a feature removed (`--without`): the difference is that feature."""
        self.record("idle", quiet=3)
        self.open_a()
        self.census("open")
        self.facts["highlighting"] = self.page.evaluate(HIGHLIGHTING)
        print("highlighting", self.facts["highlighting"], flush=True)
        self.gc()
        self.record("open_gc", quiet=1, smaps=True)
        self.panel("Side chat")
        self.page.point('[data-testid="side-thread-input"]')
        self.record("side_open", quiet=4)
        self.gc()
        self.record("side_gc", quiet=1, smaps=True)
        self.close_panel()
        self.page.evaluate(
            "document.querySelector('[data-testid=md-code]')?.scrollIntoView({block: 'center'})"
        )
        time.sleep(2)
        self.screenshot("code")

    def cleanup(self) -> None:
        """The app's own collection is switched off; one variant of `gc()` is timed instead."""
        self.page.evaluate("window.__gc = gc; window.gc = () => {}")
        self.record("idle", quiet=3)
        for round_number in range(3):
            self.open_lesson("a")
            self.record(f"{round_number}_before", quiet=6, smaps=True)
            if self.variant != "none":
                took = self.page.evaluate(
                    "(async () => { const t = performance.now(); "
                    f"await __gc({self.variant}); return performance.now() - t; }})()"
                )
                self.time("gc_ms", took)
            self.record(f"{round_number}_after", quiet=3, smaps=True)
            self.open_lesson("r")
            self.open_lesson("b")

    def alloc(self) -> None:
        """Every allocation while the lesson opens, garbage included; alloc.mjs groups them."""
        self.record("idle", quiet=3)
        self.page.cdp.call("HeapProfiler.enable")
        collected = {
            "includeObjectsCollectedByMajorGC": True,
            "includeObjectsCollectedByMinorGC": True,
        }
        self.page.cdp.call(
            "HeapProfiler.startSampling", {"samplingInterval": 16384, **collected}
        )
        self.open_lesson("a")
        time.sleep(3)
        result = self.page.cdp.call("HeapProfiler.stopSampling", timeout=120)
        (self.out / "alloc.json").write_text(json.dumps(result["profile"]))

    def panels(self) -> None:
        """Which panel tab costs what, and whether closing it gives the memory back."""
        self.open_a()
        for number, tab in enumerate(
            ["Plan", "Jobs", "Side chat", "Side chat", "Plan"]
        ):
            self.panel(tab)
            self.record(f"{number}_{tab.split()[0]}_open", quiet=4)
            self.close_panel()
            self.record(f"{number}_{tab.split()[0]}_closed", quiet=7)
        self.side_question()
        self.record("side_answered", quiet=7, smaps=True)
        self.gc()
        self.record("after_gc", quiet=2, smaps=True)

    def use(self) -> None:
        """Ordinary work over four lessons, `passes` times: what stays on an untouched lesson."""
        self.page.evaluate(WATCH_GC)
        self.record("idle", quiet=3, smaps=True)
        self.open_lesson("a")
        self.record("a_fresh", quiet=9, smaps=True)
        self.checkpoint(0)
        if self.snapshots:
            self.snapshot("early")
        for number in range(1, self.passes + 1):
            self.work()
            self.checkpoint(number)
        self.facts["gc_calls"] = self.page.evaluate("window.__gcLog")
        self.page.cdp.call("Memory.simulatePressureNotification", {"level": "critical"})
        self.record("after_pressure", quiet=5, smaps=True)
        self.census("session")
        if self.snapshots:
            self.snapshot("late")

    def note(self, text: str) -> None:
        """A later pass finds the note already in a tab: type into it, else open it as before."""
        self.panel("Notes")
        time.sleep(1)
        if not self.page.evaluate("!!document.querySelector('.ProseMirror h1')"):
            return super().note(text)
        self.page.click('[data-testid="note-editor"] .ProseMirror')
        self.type_timed(text)
        self.page.wait_for(
            "document.querySelector('[data-testid=note-save-status]')"
            "?.textContent.trim() === 'Saved'",
            "note saved",
        )

    def checkpoint(self, number: int) -> None:
        """Lesson `r` never gets a reply and the panel is closed: a difference is retention."""
        self.close_panel()
        self.open_lesson("r")
        self.record(f"checkpoint_{number}", quiet=9, smaps=True)
        self.gc()
        self.record(f"checkpoint_{number}_gc", quiet=2, smaps=True)

    def work(self) -> None:
        self.open_lesson("a")
        self.send_reply()
        self.side_question()
        self.side_question()
        self.send_reply()
        self.panel("Plan")
        time.sleep(2)
        self.panel("Jobs")
        time.sleep(2)
        self.close_panel()
        self.open_lesson("b")
        self.send_reply()
        self.side_question()
        self.note("Slopes are rates of change. ")
        self.send_reply()
        self.close_panel()
        self.open_lesson("a")
        self.open_pdf()
        self.prove_pdf("pdf-open")
        time.sleep(4)
        self.scroll_pdf()
        self.close_pdf()
        self.open_lesson("c")
        self.send_reply()
        self.side_question()
        self.note("The limit is the derivative. ")
        self.open_lesson("b")
        self.send_reply()
        self.close_panel()
        for key in ("a", "c", "b", "a"):
            self.open_lesson(key)
            time.sleep(1.5)

    def stream(self) -> None:
        """`measure`'s two replies, with the long frames and collections that fell in them."""
        self.page.evaluate(WATCH_GC)
        self.open_a()
        self.panel("Side chat")
        self.page.point('[data-testid="side-thread-input"]')
        time.sleep(2)
        self.close_panel()
        self.to_newest()
        time.sleep(1)
        self.page.evaluate(LONG_GAPS)
        for _ in range(2):
            began = self.page.evaluate("Math.round(performance.now())")
            self.send_reply()
            ended = self.page.evaluate("Math.round(performance.now())")
            self.facts.setdefault("replies", []).append([began, ended])
            time.sleep(9)
        self.facts["gaps"] = self.page.evaluate("window.__gaps")
        self.facts["gc_calls"] = self.page.evaluate("window.__gcLog")
        print({k: self.facts[k] for k in ("replies", "gaps", "gc_calls")}, flush=True)

    def measure(self) -> None:
        self.record("idle", quiet=3)
        self.open_a()
        self.scroll()
        self.record("scrolled", quiet=2)
        self.panel("Side chat")
        self.page.point('[data-testid="side-thread-input"]')
        self.record("side_open", quiet=2)
        self.close_panel()
        self.to_newest()
        time.sleep(1)
        self.send_reply()
        self.record("replied", quiet=9, smaps=True)
        self.send_reply()
        self.record("replied_twice", quiet=9)
        self.gc()
        self.record("after_gc", quiet=2, smaps=True)


def seeded(workspace: Path, args: argparse.Namespace) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("VERSTEHEN_")}
    env["VERSTEHEN_DATA_DIR"] = str(workspace / "data")
    env["PYTHONPATH"] = str(HARNESS)
    command = [str(CHECKOUT / "backend/.venv/bin/python"), str(HERE / "seed.py")]
    command += [str(workspace), "--without", args.without]
    command += ["--exchanges", str(args.exchanges)]
    subprocess.run(command, env=env, check=True)
    return json.loads((workspace / "manifest.json").read_text())


def connect(port: int, app: App) -> Page:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if app.exit_code() is not None:
            break
        try:
            for target in http_json(port, "list"):
                if target["type"] == "page" and "127.0.0.1:" in target["url"]:
                    return Page(CDP(target["webSocketDebuggerUrl"]))
        except OSError, CDPError:
            pass
        time.sleep(0.05)
    raise RuntimeError(f"the app never showed a page (exit {app.exit_code()})")


def run(args: argparse.Namespace) -> None:
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    workspace = Path(tempfile.mkdtemp(prefix="vlt-", dir=args.scratch))
    home = workspace / "home"
    home.mkdir()
    manifest = seeded(workspace, args)
    port = free_port()
    python = CHECKOUT / "backend/.venv/bin/python"
    shim = HARNESS / "scripts" / "normal_use" / "shim"
    env = {
        "HOME": str(home),
        "XDG_CONFIG_HOME": "",
        "XDG_DATA_HOME": "",
        "XDG_CACHE_HOME": "",
        "PYTHONPATH": str(shim),
        "VERSTEHEN_SPA_DIR": str(args.spa.resolve()),
        "VERSTEHEN_DESKTOP_PORT": str(free_port()),
        "QTWEBENGINE_CHROMIUM_FLAGS": f"{FLAGS} --js-flags={args.js_flags}",
        "LIBGL_ALWAYS_SOFTWARE": "1",
    }
    variant = Variant("lt", [str(python), "-m", "verstehen.desktop"], env)
    app = App(
        variant,
        app_environment(
            variant, workspace / "data", workspace / "script.json", port, home
        ),
        workspace / "app.log",
    )
    app.start()
    sampler = Sampler(app, time.monotonic())
    result: dict = {"mode": args.mode, "spa": str(args.spa), "without": args.without}
    result["js_flags"] = args.js_flags
    try:
        page = connect(port, app)
        page.wait_for(visible(COMPOSER), "the app is interactive", 60)
        sampler.start()
        probe = Probe(page, sampler, manifest, out)
        probe.snapshots, probe.passes, probe.variant = (
            args.snapshots,
            args.passes,
            args.gc,
        )
        try:
            getattr(probe, args.mode)()
        except Exception:
            probe.screenshot("failure")
            raise
        result |= {
            "points": probe.points,
            "timings": probe.timings,
            "facts": probe.facts,
            "page_errors": page.errors,
        }
    finally:
        if sampler._thread.ident:
            sampler.stop()
        app.stop()
        if "points" not in result and (workspace / "app.log").exists():
            shutil.copy(workspace / "app.log", out / "app.log")
        shutil.rmtree(workspace, ignore_errors=True)
    (out / "run.json").write_text(json.dumps(result, indent=1) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        choices=[
            "attribute",
            "split",
            "cleanup",
            "alloc",
            "panels",
            "measure",
            "stream",
            "use",
        ],
    )
    parser.add_argument("--spa", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--without", default="")
    parser.add_argument("--exchanges", type=int, default=20)
    parser.add_argument("--snapshots", action="store_true", help="perturbs memory")
    parser.add_argument("--passes", type=int, default=1)
    parser.add_argument("--gc", default="none", help="options object for gc(), or none")
    parser.add_argument("--js-flags", default="", help="comma separated V8 flags")
    parser.add_argument("--scratch", type=Path, default=Path.home() / ".cache/vlt")
    args = parser.parse_args()
    args.scratch.mkdir(parents=True, exist_ok=True)
    become_subreaper()
    run(args)


if __name__ == "__main__":
    main()
