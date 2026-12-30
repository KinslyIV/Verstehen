"""Attribute the long lesson's renderer memory: Chromium's allocator dumps, forced GC, the entries
payload, and where streaming allocates. One launch of the harness's long lesson; see README.md."""

import argparse
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from bench import processes
from bench.launcher import (
    REPOSITORY,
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

ROOTS_DEPTH = 2


def memory_dump(page, pid: int) -> dict[str, float]:
    """Allocator sizes in MB from a memory-infra dump of the renderer."""
    events: list[dict] = []
    page.cdp.handlers["Tracing.dataCollected"] = lambda p: events.extend(p["value"])
    page.cdp.call(
        "Tracing.start",
        {
            "transferMode": "ReportEvents",
            "traceConfig": {
                "includedCategories": ["disabled-by-default-memory-infra"],
                "excludedCategories": ["*"],
            },
        },
    )
    page.cdp.call("Tracing.requestMemoryDump", {"levelOfDetail": "detailed"}, 120)
    page.cdp.call("Tracing.end")
    page.cdp.wait_event("Tracing.tracingComplete", 120)
    del page.cdp.handlers["Tracing.dataCollected"]
    sizes: dict[str, float] = {}
    for event in events:
        if event.get("ph") != "v" or event.get("pid") != pid:
            continue
        for name, dump in event["args"]["dumps"].get("allocators", {}).items():
            size = dump.get("attrs", {}).get("size")
            if size and len(name.split("/")) <= ROOTS_DEPTH:
                sizes[name] = round(int(size["value"], 16) / 2**20, 2)
    return sizes


def collect_garbage(page) -> None:
    for _ in range(2):
        page.cdp.call("HeapProfiler.collectGarbage", timeout=60)
    time.sleep(1)


class Probe:
    def __init__(self, page, pid: int) -> None:
        self.page, self.pid = page, pid
        self.stages: dict[str, dict] = {}

    def read(self) -> dict:
        memory = processes.read_memory(self.pid)
        assert memory is not None
        metrics = self.page.metrics()
        return {
            "footprint_mb": round((memory.pss + memory.swap) / 1024, 1),
            "heap_mb": round(metrics["JSHeapUsedSize"] / 2**20, 1),
            "nodes": metrics["Nodes"],
            "dom": self.page.evaluate("document.getElementsByTagName('*').length"),
        }

    def stage(self, name: str, *, dump: bool = True) -> None:
        """Numbers as the learner leaves them, then again after forced collection."""
        stage = {"raw": self.read()}
        if dump:
            stage["raw_dump"] = memory_dump(self.page, self.pid)
        collect_garbage(self.page)
        stage["gc"] = self.read()
        if dump:
            stage["gc_dump"] = memory_dump(self.page, self.pid)
        self.stages[name] = stage
        print(name, stage["raw"], "-> gc", stage["gc"], flush=True)


def payload(page, session_id: str) -> dict:
    """The entries request's size and times, and the heap its parsed object holds."""
    collect_garbage(page)
    before = page.metrics()["JSHeapUsedSize"]
    found = page.evaluate(
        f"""(async () => {{
          const t0 = performance.now();
          const response = await fetch('/api/sessions/{session_id}', {{credentials: 'include'}});
          const text = await response.text();
          const t1 = performance.now();
          window.__held = JSON.parse(text);
          const t2 = performance.now();
          return {{status: response.status, chars: text.length, fetch_ms: t1 - t0, parse_ms: t2 - t1}};
        }})()"""
    )
    collect_garbage(page)
    found["parsed_heap_mb"] = round(
        (page.metrics()["JSHeapUsedSize"] - before) / 2**20, 2
    )
    page.evaluate("delete window.__held")
    return found


def allocations(profile: dict, top: int = 30) -> list[dict]:
    totals: dict[str, int] = {}

    def walk(node: dict) -> None:
        frame = node["callFrame"]
        key = f"{frame['functionName'] or '(anonymous)'} {frame['url'].rsplit('/', 1)[-1]}:{frame['lineNumber']}"
        totals[key] = totals.get(key, 0) + node["selfSize"]
        for child in node["children"]:
            walk(child)

    walk(profile["head"])
    ordered = sorted(totals.items(), key=lambda item: -item[1])[:top]
    return [{"site": key, "mb": round(size / 2**20, 1)} for key, size in ordered]


def stream(probe: Probe, number: int, profile: bool) -> dict:
    page = probe.page
    page.click(COMPOSER)
    page.type("Explain the secant slope once more, slowly.")
    if profile:
        page.cdp.call(
            "HeapProfiler.startSampling",
            {
                "samplingInterval": 65536,
                "includeObjectsCollectedByMajorGC": True,
                "includeObjectsCollectedByMinorGC": True,
            },
        )
    started = time.monotonic()
    page.click("button", "Send")
    samples, end, collected = [], f"STREAM-END-{number}", None
    while time.monotonic() - started < 180:
        now = probe.read()
        now["t"] = round(time.monotonic() - started, 1)
        samples.append(now)
        if not profile and collected is None and now["t"] > 6:
            collect_garbage(page)
            collected = {"before": now, "after": probe.read()}
        if page.evaluate(f"{THREAD}.textContent.includes('{end}')"):
            break
        time.sleep(0.5)
    result = {
        "seconds": samples[-1]["t"],
        "peak_footprint_mb": max(s["footprint_mb"] for s in samples),
        "peak_heap_mb": max(s["heap_mb"] for s in samples),
        "mid_gc": collected,
        "samples": samples,
    }
    if profile:
        result["allocations"] = allocations(
            page.cdp.call("HeapProfiler.stopSampling", timeout=120)["profile"]
        )
    page.wait_for(
        "!document.querySelector('[data-testid=\"working-indicator\"]')", "turn end", 90
    )
    return result


def run(variant_name: str, build: Path, output: Path, profile: bool) -> None:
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
    result: dict = {"build": str(build)}
    try:
        log = data_dir / "logs" / "verstehen.log"
        _, page, _ = wait_for_start(app, port, log, sampler)
        page.await_page(INTERACTIVE, "interactive", 60)
        sampler.take("interactive")
        renderers = [p for p, c in sampler.classes().items() if c == "renderer"]
        pid = max(renderers, key=lambda p: processes.read_memory(p).pss)
        probe = Probe(page, pid)
        time.sleep(10)
        lesson = manifest["long"]
        probe.stage("idle")
        result["payload"] = payload(page, lesson["id"])
        print("payload", result["payload"], flush=True)
        page.drain()
        result["open_ms"] = page.timed(
            text_shown(lesson["marker"]),
            lambda: page.click(link(lesson["id"])),
            "long lesson visible",
        )
        time.sleep(8)
        events, long_tasks = page.drain()
        result["open_long_tasks_ms"] = [t["ms"] for t in long_tasks]
        probe.stage("open")
        box = page.point(THREAD_SELECTOR)
        for direction in (-1, 1):
            for _ in range(20):
                page.wheel(box["x"], box["y"], 500 * direction)
                time.sleep(0.05)
        time.sleep(3)
        probe.stage("scrolled")
        result["stream"] = stream(probe, 0, profile)
        probe.stage("streamed")
        page.click(link(manifest["chats"][0]["id"]))
        time.sleep(10)
        probe.stage("closed")
        result["stages"] = probe.stages
    finally:
        sampler.stop()
        app.stop()
        shutil.rmtree(workspace, ignore_errors=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(result).replace(str(Path.home()), "~")
    output.write_text(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", default="qt")
    parser.add_argument("--build", type=Path, default=REPOSITORY / "app" / "build")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--allocations", action="store_true")
    arguments = parser.parse_args()
    become_subreaper()
    run(arguments.variant, arguments.build, arguments.output, arguments.allocations)
    os._exit(0)
