"""Alternating pairs of two desktop variants on normal use (from Neon's bench_pairs.py); MB of
PSS+SwapPss over the whole app. On the headless compositor, with PYTHONPATH holding `bench`:
`memory_bench.py SIDE_A SIDE_B --out FILE [--pairs 3] [--startup]`."""

import argparse
import asyncio
import json
import os
import random
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from bench.cdp import CDP, http_json
from bench.processes import ProcessTree, read_memory, read_status
from bench.seed import assessment, lesson_text, plan_entries, sentence, write_pdf

from verstehen.store.database import DATABASE_FILE, open_database
from verstehen.store.entries import AssistantEntry, EntriesStore, TextPart, UserEntry
from verstehen.store.migrate import migrate
from verstehen.store.session_files import AttachedPath, SessionFilesStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import ModelPick, SettingsStore
from verstehen.store.side_chats import (
    SideAnchor,
    SideChatsStore,
    SideExchange,
    SideThread,
)

REPOSITORY = Path(__file__).resolve().parents[2]
ARTIFACTS = Path.home() / "bench-artifacts"
GATE = ARTIFACTS / "scripts" / "gate.sh"
SLICE = Path(
    "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service/app.slice/app-t3code.slice"
)
# The sides differ only in these variables; "base" runs an exported cc96913a.
SIDES: dict[str, dict[str, str]] = {
    "base": {"PYTHONPATH": str(ARTIFACTS / "baseline/backend/src")},
    "current": {},
    "egl": {"BENCH_SYS_DIR": str(ARTIFACTS / "fake-sys")},
    # The variable alone, inherited by every child: tells the driver's effect from our loading.
    "egl_env": {
        "PYTHONPATH": str(ARTIFACTS / "baseline/backend/src"),
        "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json",
    },
}
# The empty fake /sys keeps the EGL choice off, so these differ from "base" in the allocator alone.
# The launcher script sets mimalloc's options.
_ALONE = {"BENCH_SYS_DIR": str(ARTIFACTS / "no-sys")}
_MIMALLOC = ARTIFACTS / "mimalloc-pkg/root/usr/lib/libmimalloc.so.3"
_JEMALLOC = _ALONE | {"BENCH_ALLOCATOR": "/usr/lib/libjemalloc.so.2"}
SIDES |= {
    "mimalloc": _ALONE | {"BENCH_ALLOCATOR": str(_MIMALLOC)},
    "jemalloc": _JEMALLOC,
    "jemalloc_small": _JEMALLOC
    | {
        "MALLOC_CONF": "dirty_decay_ms:0,muzzy_decay_ms:0,narenas:2,thp:never,tcache:false"
    },
}
# Exchanges in the seeded lesson; 150 makes a heavy one.
EXCHANGES = int(os.environ.get("BENCH_EXCHANGES", "20"))
STAGES = (
    "idle",
    "lesson",
    "side_chat",
    "streamed",
    "quiet_6s",
    "pdf_open",
    "closed_10s",
)
GROUPS = ("window", "server", "renderer", "zygote", "other")
LIBRARIES = ("nvidia", "libegl", "libglx", "mimalloc", "jemalloc", "gallium", "mesa")
VARIABLES = ("__EGL", "LD_PRELOAD", "QTWEBENGINEPROCESS", "MIMALLOC", "MALLOC_CONF")
EPOCH = datetime(2026, 1, 1, tzinfo=UTC)
WEBGL = """(() => {
  const gl = document.createElement('canvas').getContext('webgl2');
  if (!gl) return null;
  gl.clearColor(0.25, 0.5, 0.75, 1);
  gl.clear(gl.COLOR_BUFFER_BIT);
  const pixel = new Uint8Array(4);
  gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  const name = gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
  return name + ' | pixel ' + pixel.join(',');
})()"""
# Scrolls the lesson up and down by 120 px a frame and returns each frame's time.
SCROLL = """new Promise(done => {
  const view = document.querySelector('[data-slot="message-scroller-viewport"]');
  const times = [];
  let direction = -1, frames = 0;
  const tick = t => {
    times.push(t);
    view.scrollTop += 120 * direction;
    if (view.scrollTop <= 0) direction = 1;
    if (view.scrollTop + view.clientHeight >= view.scrollHeight - 1) direction = -1;
    if (++frames < 180) requestAnimationFrame(tick); else done(times);
  };
  requestAnimationFrame(tick);
})"""


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


async def seed_normal(data_dir: Path) -> tuple[str, Path]:
    rng = random.Random(42)
    files_dir = data_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = files_dir / "lecture.pdf"
    write_pdf(pdf_path, rng)

    async with open_database(data_dir / DATABASE_FILE) as db:
        await migrate(db)
        settings = SettingsStore(db)
        for slot, model in (
            ("strong", "fake"),
            ("cheap", "fake-title"),
            ("vision", "fake"),
        ):
            await settings.set_model_slot(slot, ModelPick(account="fake", model=model))
        await settings.set("compaction_limit", 100_000_000)

        sess = await SessionsStore(db).create(
            "Derivatives & Secant Slopes", kind="teach"
        )
        entries_store = EntriesStore(db)
        entries = assessment() + plan_entries()
        for i in range(1, EXCHANGES + 1):
            entries.append(UserEntry(text=f"Question {i}: {sentence(rng, 10)}"))
            entries.append(AssistantEntry(parts=[TextPart(text=lesson_text(rng, i))]))
        for offset, entry in enumerate(entries):
            entry.created_at = EPOCH + timedelta(seconds=offset)
        await entries_store.append(sess.id, entries)
        await SessionFilesStore(db).save_attachments(
            sess.id, [AttachedPath(path=str(pdf_path), kind="file")]
        )

        saved = await entries_store.list(sess.id)
        thread = SideThread(
            id="side-1",
            anchor=SideAnchor(
                entry_id=saved[-1].entry_id, block_text=f"Step {EXCHANGES}."
            ),
        )
        side_chats = SideChatsStore(db)
        for j in range(8):
            text = (
                f"Side Q{j // 2 + 1}: {sentence(rng, 8)}"
                if j % 2 == 0
                else f"Side A{j // 2 + 1}: For $\\lim_{{h\\to 0}} \\frac{{f(x+h)-f(x)}}{{h}}$, {sentence(rng, 18)}"
            )
            exchange = SideExchange(
                role="user" if j % 2 == 0 else "assistant", text=text
            )
            await side_chats.append(sess.id, thread, exchange)

    script_path = data_dir / "fake_model.json"
    answer = (
        "Sure! Let's break down the secant slope carefully.\n\n"
        "Given $f(x) = x^2$, the average rate of change on $[x, x+h]$ is:\n\n"
        "$$\\frac{f(x+h) - f(x)}{h} = \\frac{(x+h)^2 - x^2}{h} = 2x + h$$\n\n"
        "```python\ndef secant(f, x, h):\n    return (f(x + h) - f(x)) / h\n```\n\n"
        "As $h \\to 0$, this approaches $2x$. STREAM-DONE-1"
    )
    script_path.write_text(json.dumps([{"text": answer}]))
    return sess.id, script_path


def group_of(pid: int, root: int) -> str:
    try:
        args = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
    except OSError:
        return "other"
    if "--type=renderer" in args:
        return "renderer"
    if "--type=zygote" in args:
        return "zygote"
    if "verstehen.desktop.server" in args:
        return "server"
    return "window" if pid == root else "other"


def gpu_kib(pid: int) -> int:
    """The GPU memory this process's DRM clients hold, which PSS does not count."""
    clients = {}
    try:
        for descriptor in Path(f"/proc/{pid}/fdinfo").iterdir():
            try:
                lines = descriptor.read_text().splitlines()
            except OSError:
                continue
            fields = dict(line.split(":", 1) for line in lines if ":" in line)
            if client := fields.get("drm-client-id"):
                clients[client] = sum(
                    int(value.split()[0]) * (1024 if "MiB" in value else 1)
                    for key, value in fields.items()
                    if key in ("drm-resident-vram", "drm-resident-gtt")
                    or key == "drm-resident-cpu"
                )
    except OSError:
        return 0
    return sum(clients.values())


def app_pids(tree: ProcessTree) -> list[int]:
    return [tree.root, *tree.read()]


def sample(tree: ProcessTree) -> dict:
    totals = dict.fromkeys(GROUPS, 0.0)
    counts = dict.fromkeys(GROUPS, 0)
    gpu = 0.0
    for pid in app_pids(tree):
        if memory := read_memory(pid):
            group = group_of(pid, tree.root)
            totals[group] += (memory.pss + memory.swap) / 1024
            counts[group] += 1
        gpu += gpu_kib(pid) / 1024
    out = {group: round(total, 1) for group, total in totals.items()}
    return out | {
        "total": round(sum(totals.values()), 1),
        "gpu": round(gpu, 1),
        "processes": sum(counts.values()),
    }


def inspect(tree: ProcessTree) -> list[dict]:
    """What each process has mapped, its sandbox state and the variables it was started with."""
    found = []
    for pid in app_pids(tree):
        try:
            maps = Path(f"/proc/{pid}/maps").read_text().splitlines()
        except OSError:
            continue
        libraries = {
            line.split()[-1].rsplit("/", 1)[-1] for line in maps if ".so" in line
        }
        try:
            environ = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        except OSError:
            environ = []
        found.append(
            {
                "group": group_of(pid, tree.root),
                "seccomp": int(read_status(pid).get("Seccomp", -1)),
                "libraries": sorted(
                    name
                    for name in libraries
                    if any(part in name.lower() for part in LIBRARIES)
                ),
                "variables": sorted(
                    value.decode(errors="replace")
                    for value in environ
                    if value.decode(errors="replace").startswith(VARIABLES)
                ),
            }
        )
    return found


def evaluate(cdp: CDP, expression: str):
    reply = cdp.call(
        "Runtime.evaluate",
        {"expression": expression, "returnByValue": True, "awaitPromise": True},
    )
    return reply.get("result", {}).get("value")


def wait_for(cdp: CDP, expression: str, timeout: float = 25.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if evaluate(cdp, f"Boolean({expression})"):
            return
        time.sleep(0.02)
    raise RuntimeError(f"Timed out waiting for: {expression}")


def click_text(cdp: CDP, selector: str, text: str) -> None:
    evaluate(
        cdp,
        f"[...document.querySelectorAll('{selector}')]"
        f".find(e => e.textContent?.trim() === '{text}')?.click()",
    )


def page_socket(port: int) -> str:
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        try:
            for target in http_json(port, "list"):
                if target.get("type") == "page" and "127.0.0.1" in target.get(
                    "url", ""
                ):
                    return target["webSocketDebuggerUrl"]
        except OSError:
            pass
        time.sleep(0.05)
    raise RuntimeError("No page to debug")


def gpu_features(port: int) -> dict:
    """Chromium's GPU feature status, to see that a variant kept the same drawing path."""
    browser = CDP(http_json(port, "version")["webSocketDebuggerUrl"])
    try:
        gpu = browser.call("SystemInfo.getInfo")["gpu"]
    finally:
        browser.close()
    return {
        "features": gpu.get("featureStatus"),
        "display": gpu.get("auxAttributes", {}).get("glRenderer"),
    }


def pressure() -> dict:
    """The T3 slice's memory state; a run under pressure does not count."""
    some = (SLICE / "memory.pressure").read_text().split()
    return {
        "current_mb": round(int((SLICE / "memory.current").read_text()) / 1048576),
        "some_avg10": float(some[1].split("=")[1]),
        "some_total_us": int(some[4].split("=")[1]),
    }


def run_one(side: str, startup_only: bool = False) -> dict:
    subprocess.run([str(GATE)], check=True, stdout=subprocess.DEVNULL)
    with tempfile.TemporaryDirectory(prefix=f"vbench-{side}-") as folder:
        data_dir = Path(folder)
        session_id, script = asyncio.run(seed_normal(data_dir))
        cdp_port = free_port()
        env = os.environ | {
            "VERSTEHEN_DATA_DIR": str(data_dir),
            "VERSTEHEN_FAKE_MODEL_SCRIPT": str(script),
            "VERSTEHEN_SPA_DIR": str(REPOSITORY / "app" / "build"),
            "VERSTEHEN_DESKTOP_PORT": str(free_port()),
            "QTWEBENGINE_REMOTE_DEBUGGING": str(cdp_port),
            "QTWEBENGINE_CHROMIUM_FLAGS": "--allow-sandbox-debugging",
        }
        env |= SIDES[side]
        result: dict = {"side": side, "before": pressure(), "stages": {}, "timings": {}}
        with (data_dir / "stderr.log").open("wb") as stderr:
            started = time.perf_counter()
            process = subprocess.Popen(
                [sys.executable, str(Path(__file__).with_name("launch.py"))],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=stderr,
            )
            tree = ProcessTree(process.pid)
            cdp = None
            try:
                cdp = CDP(page_socket(cdp_port))
                measure(cdp, tree, session_id, started, result, startup_only)
                result["gpu_features"] = gpu_features(cdp_port)
            finally:
                if cdp:
                    cdp.close()
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
        log = (data_dir / "stderr.log").read_text(errors="replace")
        result["code"] = next(
            (line for line in log.splitlines() if line.startswith("bench:")), ""
        ).replace(str(Path.home()), "~")
        desktop_log = data_dir / "logs" / "desktop.log"
        if desktop_log.exists():
            result["desktop_log"] = [
                line.split(" ", 2)[-1]
                for line in desktop_log.read_text().splitlines()
                if "EGL" in line or "alloc" in line
            ]
        result["after"] = pressure()
        return result


def measure(
    cdp: CDP,
    tree: ProcessTree,
    session_id: str,
    started: float,
    result: dict,
    startup_only: bool,
) -> None:
    viewport = "document.querySelector('[data-slot=\"message-scroller-viewport\"]')"
    cdp.call("Performance.enable")
    wait_for(cdp, "document.querySelector('[role=\"textbox\"][aria-placeholder]')")
    result["timings"]["startup_ms"] = round((time.perf_counter() - started) * 1000)
    if startup_only:
        return
    time.sleep(2.5)

    def snapshot(name: str) -> None:
        result["stages"][name] = sample(tree)

    snapshot("idle")
    start = time.perf_counter()
    evaluate(
        cdp, f"document.querySelector('a[href=\"/session/{session_id}\"]')?.click()"
    )
    wait_for(cdp, f"{viewport}?.textContent?.includes('Step {EXCHANGES}.')")
    result["timings"]["lesson_open_ms"] = round((time.perf_counter() - start) * 1000)
    time.sleep(2)
    snapshot("lesson")

    evaluate(
        cdp,
        "document.querySelector('button[aria-label=\"Toggle right panel\"]')?.click()",
    )
    time.sleep(1)
    click_text(cdp, 'button, [role="tab"]', "Side chat")
    time.sleep(1.5)
    snapshot("side_chat")

    evaluate(
        cdp,
        """(() => {
            const box = document.querySelector('[role="textbox"][aria-placeholder]');
            box.focus();
            document.execCommand('insertText', false, 'Explain secant slope again.');
        })()""",
    )
    time.sleep(0.3)
    start = time.perf_counter()
    evaluate(
        cdp,
        """(() => {
            const send = document.querySelector('button[aria-label="Send"]')
                || [...document.querySelectorAll('button')].find(b => b.textContent?.trim() === 'Send' || b.getAttribute('aria-label')?.includes('Send'));
            send?.click();
        })()""",
    )
    wait_for(cdp, f"{viewport}?.textContent?.includes('STREAM-DONE-1')")
    result["timings"]["stream_ms"] = round((time.perf_counter() - start) * 1000)
    time.sleep(2)
    snapshot("streamed")

    # A quiet spell lets the idle cleanup run on the lesson.
    time.sleep(6)
    snapshot("quiet_6s")

    click_text(cdp, 'button, [role="tab"]', "Files")
    time.sleep(1)
    click_text(cdp, "button, a, div", "lecture.pdf")
    time.sleep(3)
    snapshot("pdf_open")

    evaluate(cdp, "document.querySelector('a[href=\"/session/new\"]')?.click()")
    time.sleep(10)
    snapshot("closed_10s")

    # Scrolling and WebGL come last, so they do not change the memory stages.
    evaluate(
        cdp, f"document.querySelector('a[href=\"/session/{session_id}\"]')?.click()"
    )
    wait_for(cdp, f"{viewport}?.textContent?.includes('Step {EXCHANGES}.')")
    time.sleep(2)
    times = evaluate(cdp, SCROLL)
    gaps = sorted(b - a for a, b in zip(times, times[1:]))
    result["timings"]["scroll_ms"] = round(sum(gaps))
    result["timings"]["scroll_p95_ms"] = round(gaps[int(len(gaps) * 0.95)], 1)
    result["webgl"] = evaluate(cdp, WEBGL)
    result["processes"] = inspect(tree)


def summarize(runs: dict[str, list[dict]], first: str, second: str) -> str:
    lines = [f"PSS+SwapPss, MB. Raw pairs as {first} -> {second}; median difference."]
    header = f"{'stage':11}" + "".join(
        f" | pair {i}       " for i in range(1, len(runs[first]) + 1)
    )
    for group in ("total", *GROUPS, "gpu"):
        lines += ["", f"[{group}]", header + " | median Δ"]
        for stage in STAGES:
            before = [run["stages"][stage][group] for run in runs[first]]
            after = [run["stages"][stage][group] for run in runs[second]]
            pairs = "".join(f" | {a:6.1f} {b:6.1f}" for a, b in zip(before, after))
            delta = statistics.median(b - a for a, b in zip(before, after))
            lines.append(f"{stage:11}{pairs} | {delta:+7.1f}")
    lines += ["", "[timings, ms]"]
    for name in runs[first][0]["timings"]:
        before = [run["timings"][name] for run in runs[first]]
        after = [run["timings"][name] for run in runs[second]]
        pairs = "".join(f" | {a:6} {b:6}" for a, b in zip(before, after))
        delta = statistics.median(b - a for a, b in zip(before, after))
        lines.append(f"{name:14}{pairs} | {delta:+7.1f}")
    lines += ["", "[memory of the T3 slice around each run]"]
    for side, side_runs in runs.items():
        for index, run in enumerate(side_runs, 1):
            before, after = run["before"], run["after"]
            stalled = (after["some_total_us"] - before["some_total_us"]) / 1000
            lines.append(
                f"{side:10} run {index}: current {before['current_mb']}->{after['current_mb']} MB, "
                f"avg10 {before['some_avg10']}->{after['some_avg10']}, stalled {stalled:.0f} ms; "
                f"webgl {run['webgl']}"
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("first", choices=SIDES)
    parser.add_argument("second", choices=SIDES)
    parser.add_argument("--pairs", type=int, default=3)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--startup", action="store_true", help="only time the start")
    args = parser.parse_args()
    runs: dict[str, list[dict]] = {args.first: [], args.second: []}
    for index in range(args.pairs):
        order = (args.first, args.second)
        for side in order if index % 2 == 0 else order[::-1]:
            run = run_one(side, args.startup)
            runs[side].append(run)
            if args.startup:
                print(f"{side} {run['timings']} {run['before']}", flush=True)
                continue
            stages = run["stages"]
            print(
                f"pair {index + 1} {side:10} "
                + " ".join(f"{name}={stages[name]['total']}" for name in STAGES)
                + f" | {run['timings']} | {run['before']} {run['after']}",
                flush=True,
            )
            args.out.with_suffix(".json").write_text(json.dumps(runs, indent=1) + "\n")
    if args.startup:
        args.out.with_suffix(".json").write_text(json.dumps(runs, indent=1) + "\n")
        summary = "".join(
            f"{side}: {times} median {statistics.median(times)} ms\n"
            for side, side_runs in runs.items()
            if (times := [run["timings"]["startup_ms"] for run in side_runs])
        )
        args.out.with_suffix(".txt").write_text(summary)
        print(summary)
        return
    summary = summarize(runs, args.first, args.second)
    args.out.with_suffix(".txt").write_text(summary)
    print(summary)


if __name__ == "__main__":
    main()
