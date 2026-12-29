"""Usage (under on.sh): probe.py COMPOSITOR_DIR VARIANT OUTPUT.json."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from bench import environment, processes
from bench.cdp import CDP, http_json
from bench.launcher import (
    App,
    app_environment,
    become_subreaper,
    free_port,
    load_variant,
)
from bench.page import Page
from bench.run import wait_for_start
from bench.sampler import Sampler
from bench.scenarios import COMPOSER, visible
from bench.seed import model_script, seed

WEBGL = """(() => {
  const gl = document.createElement('canvas').getContext('webgl2');
  if (!gl) return null;
  const info = gl.getExtension('WEBGL_debug_renderer_info');
  return gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
})()"""
# Each frame changes the page, so the compositor keeps presenting.
FRAMES = """new Promise(done => {
  const box = document.body.appendChild(document.createElement('div'));
  box.style.cssText = 'position:fixed;left:0;top:0;width:8px;height:8px;z-index:9999';
  const times = [];
  const tick = t => {
    times.push(t);
    box.style.background = times.length % 2 ? '#f00' : '#00f';
    if (t - times[0] < 3000) requestAnimationFrame(tick);
    else { box.remove(); done(times); }
  };
  requestAnimationFrame(tick);
})"""


SETTINGS = ("MALLOC", "LD_PRELOAD", "MIMALLOC", "__EGL", "GLIBC_TUNABLES")


def settings(pid: int) -> dict:
    """The allocator settings a process was executed with, and what it has mapped."""
    try:
        environ = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
        maps = Path(f"/proc/{pid}/maps").read_text().splitlines()
    except OSError:
        return {}
    libraries = {line.split()[-1].rsplit("/", 1)[-1] for line in maps if ".so" in line}
    status = processes.read_status(pid)
    return {
        "env": sorted(v.decode() for v in environ if v.decode().startswith(SETTINGS)),
        "seccomp": int(status.get("Seccomp", -1)),
        "threads": int(status.get("Threads", 0)),
        "glibc_heap": any(line.endswith("[heap]") for line in maps),
        "allocators": sorted(n for n in libraries if "malloc" in n),
        "nvidia_libraries": sorted(n for n in libraries if "nvidia" in n.lower()),
    }


def windows(root: Path) -> list[dict]:
    env = os.environ | {"XDG_RUNTIME_DIR": str(root / "runtime")}
    out = subprocess.run(
        ["hyprctl", "-i", "0", "clients", "-j"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    ).stdout
    keys = ("class", "pid", "xwayland", "size", "mapped", "fullscreen", "floating")
    return [{key: window.get(key) for key in keys} for window in json.loads(out)]


def main() -> None:
    root, name, output = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    become_subreaper()
    workspace = Path(tempfile.mkdtemp(prefix="verstehen-probe-"))
    data_dir = workspace / "data"
    data_dir.mkdir()
    seed(data_dir, workspace, 0)
    script = workspace / "script.json"
    script.write_text(json.dumps(model_script(0)))
    port = free_port()
    variant = load_variant(name)
    env = app_environment(variant, data_dir, script, port)
    app = App(variant, env, workspace / "app.log")
    app.start()
    sampler = Sampler(app, time.monotonic())
    sampler.start()
    result: dict = {"variant": name}
    try:
        log = data_dir / "logs" / "verstehen.log"
        _, target = wait_for_start(app, port, log, sampler)
        page = Page(CDP(target["webSocketDebuggerUrl"]))
        page.wait_for(visible(COMPOSER), "the app is interactive", 60)
        page.sleep(3)
        result |= environment.page_facts(page, port)
        browser = CDP(http_json(port, "version")["webSocketDebuggerUrl"])
        result["browser_command_line"] = browser.call("SystemInfo.getInfo")[
            "commandLine"
        ]
        browser.close()
        result["app_url"] = target["url"].split("?")[0]
        result["webgl_renderer"] = page.evaluate(WEBGL)
        times = page.evaluate(FRAMES)
        gaps = sorted(b - a for a, b in zip(times, times[1:]))
        result["frames_per_second"] = round(1000 * len(gaps) / sum(gaps), 1)
        result["frame_gap_ms"] = {
            "median": round(gaps[len(gaps) // 2], 2),
            "p95": round(gaps[int(len(gaps) * 0.95)], 2),
            "max": round(gaps[-1], 2),
        }
        result["windows"] = windows(root)
        sampler.take()
        classes = sampler.classes()
        result["processes"] = [
            {"class": classes[pid], "args": processes.read_cmdline(pid)} | settings(pid)
            for pid in sorted(app.descendants())
            if pid in classes
        ]
    finally:
        sampler.stop()
        result["teardown"] = app.stop()
        shutil.rmtree(workspace, ignore_errors=True)
    text = json.dumps(result, indent=1).replace(str(Path.home()), "~")
    output.write_text(text + "\n")


if __name__ == "__main__":
    main()
