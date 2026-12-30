"""One launch for "Load previous messages": a page build in one mode, on the seeded lessons.
Modes: full (open, scroll, stream, close), all (press until everything is loaded, then scroll),
jump (one press where there is a button, then a minimap jump to the oldest message), short."""

import argparse
import json
import os
import shutil
import tempfile
import time
import traceback
from pathlib import Path

from bench import contention
from bench.launcher import App, app_environment, become_subreaper, free_port, load_variant
from bench.run import INTERACTIVE, wait_for_start
from bench.sampler import Sampler
from bench.scenarios import THREAD, link, text_shown, when
from bench.seed import model_script, seed
from measure import CONTENDED_CORES, DRAG, ROW, Run, asleep, footprint, stream

BUTTON = '[data-testid="load-previous"]'
TICK = '[data-testid="turn-tick"]'
ROWS = f"document.querySelectorAll('{ROW}').length"
BUTTON_THERE = f"!!document.querySelector('{BUTTON}')"
# Every tick has its row (the oldest is loaded) and the first one has scrolled into place.
OLDEST_AT_TOP = f"""(() => {{
  const rows = document.querySelectorAll('[data-message-id]');
  if (rows.length < document.querySelectorAll('{TICK}').length) return false;
  const thread = {THREAD}, box = thread.getBoundingClientRect();
  const top = rows[0].getBoundingClientRect().top;
  return Math.abs(top - box.top) < 100 || (thread.scrollTop < 2 && top < box.bottom);
}})()"""
# Quiet means no DOM change and no long task for this long; `settled` ends at the last of them.
QUIET_MS = 1500
WATCH = """(() => {
  const now = () => performance.timeOrigin + performance.now();
  const s = window.__settle = {last: now()};
  s.dom = new MutationObserver(() => (s.last = now()));
  s.dom.observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true});
  s.tasks = new PerformanceObserver((list) => {
    for (const e of list.getEntries())
      s.last = Math.max(s.last, performance.timeOrigin + e.startTime + e.duration);
  });
  s.tasks.observe({entryTypes: ['longtask']});
})()"""
NOW = "performance.timeOrigin + performance.now()"


class WholeApp(Run):
    """`app_mb` with the launched process: it is the Qt and backend process, not a wrapper."""

    def read(self) -> dict:
        found = super().read()
        main = footprint(self.app.pid)
        total = round(found["app_mb"] + main, 1)
        return found | {"main_mb": round(main, 1), "app_mb": total}


def action(run: Run, target: str, act, what: str) -> dict:
    """Time `act` until `target` is painted and until the page is quiet, with its frames."""
    page = run.page
    page.drain()
    page.evaluate(WATCH)
    page.evaluate("__bench.startFrames()")
    visible = page.timed(target, act, what)
    deadline = time.monotonic() + 60
    while page.evaluate(f"{NOW} - __settle.last") < QUIET_MS:
        if time.monotonic() > deadline:
            break
        time.sleep(0.1)
    settled = page.evaluate("__settle.last") - page.last_start_ms
    frames = page.evaluate("__bench.stopFrames()")
    page.evaluate("__settle.dom.disconnect(), __settle.tasks.disconnect()")
    tasks = [task["ms"] for task in page.drain()[1]]
    return {
        "visible_ms": round(visible),
        "settled_ms": round(settled),
        "longest_frame_gap_ms": round(max(frames["gaps"], default=0)),
        "long_tasks_ms": round(sum(tasks)),
        "longest_task_ms": round(max(tasks, default=0)),
    }


def open_session(run: Run, session: dict, what: str) -> dict:
    return action(
        run,
        text_shown(session["marker"]),
        lambda: run.page.click(link(session["id"])),
        what,
    )


def thread_facts(run: Run) -> dict:
    return run.page.evaluate(
        f"({{rows: {ROWS}, height: {THREAD}.scrollHeight, button: {BUTTON_THERE}}})"
    )


def press(run: Run) -> dict:
    page = run.page
    page.evaluate(f"{THREAD}.scrollTop = 0")
    time.sleep(1)
    before = page.evaluate(ROWS)
    found = action(
        run,
        when(f"{ROWS} > {before}"),
        lambda: page.click(BUTTON),
        "previous messages shown",
    )
    return found | {"rows_before": before, "rows_after": page.evaluate(ROWS)}


def to_end(run: Run) -> None:
    run.wheel(10, 100_000, 0.05)
    run.page.evaluate(f"{THREAD}.scrollTop = {THREAD}.scrollHeight")
    time.sleep(2)


def scrolling(run: Run, result: dict) -> None:
    """Fling and scrollbar drag, twice each: the first pass meets rows never drawn before."""
    drag = lambda: run.page.await_page(DRAG, "drag", 60)
    result["before_scroll"] = thread_facts(run)
    for name, move in (("fling", run.fling), ("drag", drag)):
        for attempt in ("first", "second"):
            result[f"{name}_{attempt}"] = run.frames(move)
        to_end(run)
    time.sleep(3)
    run.stage("scrolled")


def full(run: Run, result: dict, manifest: dict) -> None:
    result["open"] = open_session(run, manifest["long"], "long lesson visible")
    time.sleep(8)
    run.stage("open")
    result["open_facts"] = thread_facts(run)
    scrolling(run, result)
    stream(run, result, False, False)
    run.page.click(link(manifest["chats"][0]["id"]))
    time.sleep(10)
    run.stage("closed10")
    time.sleep(50)
    run.stage("closed60")


def everything(run: Run, result: dict, manifest: dict) -> None:
    open_session(run, manifest["long"], "long lesson visible")
    time.sleep(8)
    run.stage("open")
    result["presses"] = []
    while run.page.evaluate(BUTTON_THERE) and len(result["presses"]) < 20:
        result["presses"].append(press(run))
    to_end(run)
    time.sleep(8)
    run.stage("all_loaded")
    scrolling(run, result)


def jump(run: Run, result: dict, manifest: dict) -> None:
    page = run.page
    open_session(run, manifest["long"], "long lesson visible")
    time.sleep(8)
    run.stage("open")
    if page.evaluate(BUTTON_THERE):
        result["press"] = press(run)
        time.sleep(8)
        run.stage("pressed")
        page.click(link(manifest["chats"][0]["id"]))
        time.sleep(5)
        open_session(run, manifest["long"], "long lesson again")
        time.sleep(8)
    result["before_jump"] = thread_facts(run)
    result["jump"] = action(
        run, when(OLDEST_AT_TOP), lambda: page.click(TICK), "oldest message"
    )
    result["jump"]["rows_after"] = page.evaluate(ROWS)
    result["jump"]["top_px"] = page.evaluate(f"{THREAD}.scrollTop")
    time.sleep(8)
    run.stage("jumped")


def short(run: Run, result: dict, manifest: dict) -> None:
    result["open"] = open_session(run, manifest["chats"][0], "short lesson visible")
    time.sleep(8)
    run.stage("open")
    result["open_facts"] = thread_facts(run)


MODES = {"full": full, "all": everything, "jump": jump, "short": short}


def measure(mode: str, build: Path, output: Path) -> None:
    workspace = Path(tempfile.mkdtemp(prefix="verstehen-window-"))
    data_dir = workspace / "data"
    data_dir.mkdir()
    manifest = seed(data_dir, workspace, 2)
    script = workspace / "script.json"
    script.write_text(json.dumps(model_script(2, manifest["scans"], False)))
    variant = load_variant("qt")
    port = free_port()
    env = app_environment(variant, data_dir, script, port)
    env["VERSTEHEN_SPA_DIR"] = str(build.resolve())
    app = App(variant, env, workspace / "app.log")
    busy = round(contention.cores_before(10), 2)
    if busy > CONTENDED_CORES:
        raise SystemExit(f"contended: {busy} cores busy before the run")
    origin = time.monotonic()
    app.start()
    sampler = Sampler(app, origin)
    sampler.start()
    slept = asleep()
    result: dict = {"build": build.name, "mode": mode, "busy_cores": busy}
    try:
        log = data_dir / "logs" / "verstehen.log"
        _, page, _ = wait_for_start(app, port, log, sampler)
        page.await_page(INTERACTIVE, "interactive", 60)
        sampler.take("interactive")
        renderers = [p for p, c in sampler.classes().items() if c == "renderer"]
        run = WholeApp(app, page, max(renderers, key=footprint))
        time.sleep(10)
        run.stage("idle")
        MODES[mode](run, result, manifest)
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
    parser.add_argument("--mode", choices=MODES, required=True)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    become_subreaper()
    try:
        measure(arguments.mode, arguments.build, arguments.output)
    except BaseException:
        traceback.print_exc()
        os._exit(1)
    os._exit(0)
