"""One launch for "Load previous messages": a page build in one mode, on the seeded lessons.
Modes: full, all (press until everything is loaded, then scroll), jump (press, then a minimap
jump), fill (fling right after that jump), plan (a plan panel jump), screens, short."""

import argparse
import base64
import json
import os
import shutil
import tempfile
import time
import traceback
from pathlib import Path

from bench import contention
from bench import seed as seeding
from bench.launcher import App, app_environment, become_subreaper, free_port, load_variant
from bench.run import INTERACTIVE, wait_for_start
from bench.sampler import Sampler
from bench.scenarios import THREAD, THREAD_SELECTOR, link, text_shown, when
from bench.seed import model_script, seed
from measure import CONTENDED_CORES, DRAG, ROW, Run, asleep, footprint, stream

BUTTON = '[data-testid="load-previous"]'
TICK = '[data-testid="turn-tick"]'
ROWS = f"document.querySelectorAll('{ROW}').length"
BUTTON_THERE = f"!!document.querySelector('{BUTTON}')"
# Per frame: empty rows in view, rows still waiting, and how far the watched row has moved.
WATCH_ROWS = f"""(() => {{
  const view = {THREAD};
  const inView = () => {{
    const {{top, bottom}} = view.getBoundingClientRect();
    return [...view.querySelectorAll('{ROW}')].filter((row) => {{
      const box = row.getBoundingClientRect();
      return box.height && box.bottom > top && box.top < bottom;
    }});
  }};
  const place = (row) => row.getBoundingClientRect().top - view.getBoundingClientRect().top;
  const anchor = inView()[0], start = place(anchor);
  const w = window.__rows = {{samples: [], active: true}};
  const tick = () => {{
    if (!w.active) return;
    w.samples.push([performance.now(), inView().filter((r) => !r.firstElementChild).length,
      document.querySelectorAll('[data-waiting]').length,
      anchor.isConnected ? place(anchor) - start : null]);
    requestAnimationFrame(tick);
  }};
  tick();
}})()"""
EMPTY_IN_VIEW = f"""(() => {{
  const {{top, bottom}} = {THREAD}.getBoundingClientRect();
  return [...document.querySelectorAll('{ROW}')].some((row) => {{
    const box = row.getBoundingClientRect();
    return !row.firstElementChild && box.height && box.bottom > top && box.top < bottom;
  }});
}})()"""
# Every tick has its row (the oldest is loaded) and the first one has scrolled into place.
OLDEST_AT_TOP = f"""(() => {{
  const rows = document.querySelectorAll('[data-message-id]');
  if (rows.length < document.querySelectorAll('{TICK}').length) return false;
  const thread = {THREAD}, box = thread.getBoundingClientRect();
  const top = rows[0].getBoundingClientRect().top;
  if (!rows[0].firstElementChild || {EMPTY_IN_VIEW}) return false;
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


def watched(run: Run) -> dict:
    """Stop the row watcher and sum up its frames."""
    samples = run.page.evaluate("(__rows.active = false, __rows.samples)")
    gaps = [b[0] - a[0] for a, b in zip(samples, samples[1:])]
    stretches, current = [0.0], 0.0
    for gap, sample in zip(gaps, samples[1:]):
        current = current + gap if sample[1] else 0.0
        stretches.append(current)
    moved = [s[3] for s in samples if s[3] is not None]
    filling = [s[0] for s in samples if s[2]]
    return {
        "frames": len(samples),
        "frames_with_empty_rows": sum(1 for s in samples if s[1]),
        "worst_empty_rows": max(s[1] for s in samples),
        "empty_total_ms": round(sum(g for g, s in zip(gaps, samples[1:]) if s[1])),
        "empty_longest_ms": round(max(stretches)),
        "waiting_first": samples[0][2],
        "waiting_most": max(s[2] for s in samples),
        "waiting_last": samples[-1][2],
        "filling_ms": round(filling[-1] - filling[0]) if filling else 0,
        "moved_most_px": round(max(map(abs, moved), default=0), 2),
        "moved_end_px": round(moved[-1], 2) if moved else None,
        "row_removed": len(moved) < len(samples),
    }


def filled(run: Run) -> None:
    run.page.wait_for("!document.querySelector('[data-waiting]')", "fill end", 60)


def stage_at(run: Run, result: dict, name: str, since: float, seconds: float) -> None:
    """Record memory `seconds` after the input made at `since`, or at once if that has passed."""
    time.sleep(max(0.0, since + seconds - time.monotonic()))
    result.setdefault("waits", {})[name] = round(time.monotonic() - since, 1)
    run.stage(name)


def stamped(result: dict, act):
    def acted():
        result["input_at"] = time.monotonic()
        act()

    return acted


def press(run: Run) -> dict:
    page = run.page
    page.evaluate(f"{THREAD}.scrollTop = 0")
    time.sleep(1)
    before = page.evaluate(ROWS)
    stamp: dict = {}
    page.evaluate(WATCH_ROWS)
    found = action(
        run,
        when(f"{ROWS} > {before}"),
        stamped(stamp, lambda: page.click(BUTTON)),
        "previous messages shown",
    )
    filled(run)
    time.sleep(1)
    return found | {
        "rows_before": before,
        "rows_after": page.evaluate(ROWS),
        "watched": watched(run),
        "input_at": stamp["input_at"],
    }


def to_end(run: Run) -> None:
    run.wheel(10, 100_000, 0.05)
    run.page.evaluate(f"{THREAD}.scrollTop = {THREAD}.scrollHeight")
    time.sleep(2)


def scrolling(run: Run, result: dict, stage: bool = True) -> None:
    """Fling and scrollbar drag, twice each: the first pass meets rows never drawn before."""
    drag = lambda: run.page.await_page(DRAG, "drag", 60)
    result["before_scroll"] = thread_facts(run)
    for name, move in (("fling", run.fling), ("drag", drag)):
        for attempt in ("first", "second"):
            result[f"{name}_{attempt}"] = run.frames(move)
        to_end(run)
    if stage:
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
    stamp: dict = {}
    action(
        run,
        text_shown(manifest["long"]["marker"]),
        stamped(stamp, lambda: run.page.click(link(manifest["long"]["id"]))),
        "long lesson visible",
    )
    since = stamp["input_at"]
    result["presses"] = []
    if run.page.evaluate(BUTTON_THERE):
        time.sleep(8)
        run.stage("open")
    while run.page.evaluate(BUTTON_THERE) and len(result["presses"]) < 20:
        result["presses"].append(press(run))
        since = result["presses"][-1]["input_at"]
    stage_at(run, result, "loaded_8", since, 8)
    stage_at(run, result, "loaded_20", since, 20)
    scrolling(run, result, False)
    # The last input: a wheel step at the end of the lesson.
    since = time.monotonic()
    run.wheel(1, 100, 0)
    stage_at(run, result, "scrolled_8", since, 8)
    stage_at(run, result, "scrolled_20", since, 20)


def jump_to_oldest(run: Run, result: dict, manifest: dict) -> float:
    """Open the long lesson (after a press and a return, where there is a button) and jump."""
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
    stamp: dict = {}
    page.evaluate(WATCH_ROWS)
    result["jump"] = action(
        run,
        when(OLDEST_AT_TOP),
        stamped(stamp, lambda: page.click(TICK)),
        "oldest message",
    )
    filled(run)
    result["jump"]["watched"] = watched(run)
    result["jump"]["rows_after"] = page.evaluate(ROWS)
    result["jump"]["top_px"] = page.evaluate(f"{THREAD}.scrollTop")
    return stamp["input_at"]


def jump(run: Run, result: dict, manifest: dict) -> None:
    since = jump_to_oldest(run, result, manifest)
    stage_at(run, result, "jumped_8", since, 8)
    stage_at(run, result, "jumped_20", since, 20)


def fill(run: Run, result: dict, manifest: dict) -> None:
    """Fling down from the oldest message and back the moment it shows."""
    page = run.page
    open_session(run, manifest["long"], "long lesson visible")
    time.sleep(8)
    box = page.point(THREAD_SELECTOR)

    def fling() -> None:
        for delta in (3000, -3000):
            for _ in range(30):
                page.wheel(box["x"], box["y"], delta)
                time.sleep(0.016)
            time.sleep(0.5)

    result["before_jump"] = thread_facts(run)
    result["jump_visible_ms"] = round(
        page.timed(when(OLDEST_AT_TOP), lambda: page.click(TICK), "oldest message")
    )
    page.evaluate(WATCH_ROWS)
    result["fling"] = run.frames(fling)
    result["fling"]["waiting_at_end"] = page.evaluate(
        "document.querySelectorAll('[data-waiting]').length"
    )
    filled(run)
    time.sleep(0.5)
    result["rows"] = watched(run)


def plan(run: Run, result: dict, manifest: dict) -> None:
    open_session(run, manifest["long"], "long lesson visible")
    time.sleep(8)
    page = run.page
    link_selector = "[data-testid=\"plan-viewport\"] [data-plan-link]"
    page.click("button[aria-label=\"Open Plan\"]")
    page.wait_for(f"!!document.querySelector('{link_selector}')", "plan link", 15)
    time.sleep(3)
    result["before_jump"] = thread_facts(run)
    page.evaluate(WATCH_ROWS)
    result["jump"] = action(
        run,
        when(f"{THREAD}.scrollTop < 5000 && !{EMPTY_IN_VIEW}"),
        lambda: page.click(link_selector),
        "teaching step",
    )
    filled(run)
    result["jump"]["watched"] = watched(run)
    result["jump"]["rows_after"] = page.evaluate(ROWS)
    result["jump"]["top_px"] = page.evaluate(f"{THREAD}.scrollTop")


def screenshot(run: Run, path: Path) -> None:
    data = run.page.cdp.call("Page.captureScreenshot", {"format": "png"})["data"]
    path.write_bytes(base64.b64decode(data))


def screens(run: Run, result: dict, manifest: dict) -> None:
    page = run.page
    folder = Path(result["output"]).parent
    open_session(run, manifest["long"], "long lesson visible")
    time.sleep(8)
    page.evaluate(f"{THREAD}.scrollTop = 0")
    time.sleep(1)
    screenshot(run, folder / "before-press.png")
    rows = page.evaluate(ROWS)
    page.timed(when(f"{ROWS} > {rows}"), lambda: page.click(BUTTON), "press")
    screenshot(run, folder / "after-press.png")
    page.click(link(manifest["chats"][0]["id"]))
    time.sleep(5)
    open_session(run, manifest["long"], "long lesson again")
    time.sleep(8)
    page.timed(when(OLDEST_AT_TOP), lambda: page.click(TICK), "oldest message")
    screenshot(run, folder / "after-jump.png")


def with_plan_link() -> None:
    """Give the first lesson reply a role-less question on a plan node, so the panel links it."""
    seeded = seeding.long_lesson

    def linked(*args):
        entries = seeded(*args)
        first = next(i for i, e in enumerate(entries) if e.kind == "user")
        reply = entries[first + 1]
        reply.parts.append(
            seeding.ToolCallPart(
                tool_call_id="linked",
                tool_name="explain",
                arguments={"nodeId": "step-1"},
            )
        )
        entries.insert(
            first + 2,
            seeding.ToolResultEntry(
                tool_call_id="linked", tool_name="explain", text="Noted."
            ),
        )
        return entries

    seeding.long_lesson = linked


def short(run: Run, result: dict, manifest: dict) -> None:
    result["open"] = open_session(run, manifest["chats"][0], "short lesson visible")
    time.sleep(8)
    run.stage("open")
    result["open_facts"] = thread_facts(run)


MODES = {
    "full": full,
    "all": everything,
    "jump": jump,
    "fill": fill,
    "plan": plan,
    "screens": screens,
    "short": short,
}


def measure(mode: str, build: Path, output: Path) -> None:
    workspace = Path(tempfile.mkdtemp(prefix="verstehen-window-"))
    data_dir = workspace / "data"
    data_dir.mkdir()
    if mode == "plan":
        with_plan_link()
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
    if mode == "screens":
        result["output"] = str(output)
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
