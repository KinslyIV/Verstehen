"""Run the CEF laptop diagnostic or the rough Pixal comparison over CDP."""

import argparse
import json
import os
import shlex
import signal
import socket
import subprocess
import tempfile
import time
import tomllib
from contextlib import contextmanager
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright
from pss import snapshot

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CEF = HERE / ".venv/bin/python"
SCRIPT = ROOT / "app/verify/scripts/question-probe-answer.json"
MODES = ("cef", "qt-nosandbox", "split-qt-nosandbox")
READY_TEXT = "What do you want to learn?"


def available_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def settings_for(data, port, variant):
    env = dict(os.environ)
    env.pop("VERSTEHEN_SERVER", None)
    env.pop("QTWEBENGINE_CHROMIUM_FLAGS", None)
    env.update(variant)
    env.update(
        VERSTEHEN_DATA_DIR=str(data),
        VERSTEHEN_SPA_DIR=env.get("VERSTEHEN_SPA_DIR", str(ROOT / "app/build")),
        VERSTEHEN_FAKE_MODEL_SCRIPT=str(SCRIPT),
        QTWEBENGINE_REMOTE_DEBUGGING=str(port),
    )
    return env


def stop_process(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(17)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(5)


def connect(playwright, proc, port):
    endpoint = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"Browser process exited with status {proc.returncode}")
        try:
            with urlopen(f"{endpoint}/json/list", timeout=1) as response:
                targets = json.load(response)
                if any(
                    target["url"].startswith("http://127.0.0.1:") for target in targets
                ):
                    break
        except URLError, TimeoutError:
            pass
        time.sleep(0.1)
    else:
        raise TimeoutError("CDP did not announce a page")
    browser = playwright.chromium.connect_over_cdp(
        endpoint, no_defaults=True, timeout=10000
    )
    return browser, browser.contexts[0].pages[0]


@contextmanager
def launch(playwright, mode, log_path):
    variant = tomllib.loads((HERE.parent / f"variants/{mode}.toml").read_text())
    port = available_port()
    with tempfile.TemporaryDirectory(prefix=f"verstehen-{mode}-") as name:
        work = Path(name)
        env = settings_for(work / "data", port, variant["env"])
        terminal = work / "terminal"
        terminal.write_text(
            "#!/bin/sh\nexec env -i "
            f'HOME={shlex.quote(str(work))} PATH=/usr/bin:/bin TERM="${{TERM:-xterm}}" /bin/sh\n'
        )
        terminal.chmod(0o700)
        env["SHELL"] = str(terminal)
        with log_path.open("w") as log:
            proc = subprocess.Popen(
                variant["command"],
                cwd=ROOT,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                browser, page = connect(playwright, proc, port)
                page.set_default_timeout(12000)
                expect(page.get_by_role("textbox", name=READY_TEXT)).to_be_visible(
                    timeout=20000
                )
                yield proc, browser, page, work / "data"
            finally:
                stop_process(proc)
                print(f"{mode} process status: {proc.returncode}", flush=True)


def api(page, path, method="GET", body=None):
    response = page.evaluate(
        """async ([path, method, body]) => {
            const args = {method};
            if (body !== null) {
                args.headers = {'Content-Type': 'application/json'};
                args.body = JSON.stringify(body);
            }
            const res = await fetch(path, args);
            return {status: res.status, body: await res.json()};
        }""",
        [path, method, body],
    )
    assert response["status"] < 300, response
    return response["body"]


def start_lesson(page):
    api(
        page,
        "/api/settings",
        "PATCH",
        {
            "models": {
                "strong": {"account": "fake", "model": "fake"},
                "cheap": {"account": "fake", "model": "fake-title"},
                "vision": {"account": "fake", "model": "fake"},
            }
        },
    )
    composer = page.get_by_role("textbox", name=READY_TEXT)
    composer.click()
    page.keyboard.type("Teach me about derivatives")
    expect(composer).to_contain_text("Teach me about derivatives")
    page.get_by_role("button", name="Send", exact=True).click()
    expect(page.get_by_test_id("question-dock")).to_contain_text(
        "What is the slope of a horizontal line?"
    )


def rough(results):
    with sync_playwright() as playwright:
        for cycle in range(len(MODES)):
            for mode in MODES[cycle:] + MODES[:cycle]:
                label = f"{cycle + 1}-{mode}"
                with launch(playwright, mode, results / f"{label}.log") as (
                    proc,
                    browser,
                    page,
                    _,
                ):
                    viewport = page.evaluate(
                        "() => [innerWidth, innerHeight, devicePixelRatio]"
                    )
                    time.sleep(3)
                    idle = snapshot(proc.pid)
                    start_lesson(page)
                    time.sleep(3)
                    lesson = snapshot(proc.pid)
                    write_json(
                        results / f"{label}.json",
                        {
                            "chromium": browser.version,
                            "viewport": viewport,
                            "idle": idle,
                            "lesson": lesson,
                        },
                    )
                    print(
                        f"{label} PSS KiB idle={idle['pss_kib']} lesson={lesson['pss_kib']}",
                        flush=True,
                    )


def run_blank_probe(results, name, args, env):
    with tempfile.TemporaryDirectory(prefix="cef-blank-") as directory:
        with (results / f"{name}.log").open("w") as log:
            proc = subprocess.Popen(
                [str(CEF), str(HERE / "probe.py"), *args],
                cwd=directory,
                env={**env, "TMPDIR": directory},
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                return proc.wait(22)
            except subprocess.TimeoutExpired:
                return "timeout"
            finally:
                stop_process(proc)


def laptop(results):
    if not os.environ.get("WAYLAND_DISPLAY"):
        raise ValueError("Run from the laptop's Wayland desktop session")
    env = dict(os.environ)
    env.pop("DISPLAY", None)
    env.pop("QTWEBENGINE_REMOTE_DEBUGGING", None)
    native = run_blank_probe(results, "native-wayland", ["--ozone", "wayland"], env)
    env.pop("CHROME_DEVEL_SANDBOX", None)
    env["DISPLAY"] = os.environ.get("DISPLAY", "")
    sandbox = run_blank_probe(
        results, "namespace-sandbox", ["--enable-sandbox", "--namespace-only"], env
    )
    native_log = (results / "native-wayland.log").read_text(errors="replace")
    sandbox_log = (results / "namespace-sandbox.log").read_text(errors="replace")
    report = {
        "native_wayland_exit": native,
        "native_wayland_loaded_blank": native == 0 and "load about:blank" in native_log,
        "namespace_sandbox_exit": sandbox,
        "namespace_sandbox_started_on_blank": (
            "load about:blank" in sandbox_log
            and "You are adequately sandboxed." in sandbox_log
        ),
        "shell_window_backend": "unavailable",
    }
    write_json(results / "laptop.json", report)
    with sync_playwright() as playwright:
        with launch(playwright, "cef", results / "cef.log") as (_, browser, page, _):
            browser_cdp = browser.new_browser_cdp_session()
            report["gpu"] = browser_cdp.send("SystemInfo.getInfo")["gpu"]
            report["shell_window_backend"] = "XWayland"
            report.update(
                page.evaluate("""() => ({
                webgl2: !!document.createElement('canvas').getContext('webgl2'),
                device_scale_factor: window.devicePixelRatio,
                viewport: [innerWidth, innerHeight]
            })""")
            )
            write_json(results / "laptop.json", report)
            page.screenshot(path=results / "cef.png", timeout=12000)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("laptop", "rough"))
    parser.add_argument("results", type=Path)
    args = parser.parse_args()
    args.results.mkdir(parents=True, exist_ok=True)
    (laptop if args.mode == "laptop" else rough)(args.results.resolve())


def interrupted(*_):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupted)
    main()
