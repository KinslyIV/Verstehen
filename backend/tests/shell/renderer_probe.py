"""Drives the offscreen desktop shell over a dead, hung or slow page, or a dead server."""

import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from verstehen.desktop import launch
from verstehen.desktop import shell as desktop_shell
from verstehen.desktop.shell import DesktopShell, quit_on_signals
from verstehen.local.client import START_TIMEOUT_SECONDS, connect_backend

SILENCE_SECONDS = 1.0


class Window:
    def __init__(self) -> None:
        launch.expose_page_gc()
        desktop_shell.NOTES_SILENCE_SECONDS = SILENCE_SECONDS
        self.app = QApplication(sys.argv)
        self.shell = DesktopShell(self.app)
        quit_on_signals(self.app)
        self.loads = 0
        self.shell.page.loadFinished.connect(self._loaded)
        self.starts = 0
        self.shell.server_started.connect(self._started)
        self.shell.show()
        self.shell.start_server()
        # The server's own start budget first, so the page load keeps its own limit.
        self.until(lambda: self.starts == 1, START_TIMEOUT_SECONDS)
        self.until(lambda: self.loads == 1)

    def _started(self) -> None:
        self.starts += 1

    def _loaded(self, ok: bool) -> None:
        self.loads += ok

    def until(self, done: Callable[[], object], seconds: float = 15) -> None:
        deadline = time.monotonic() + seconds
        while not done():
            assert time.monotonic() < deadline, "timed out"
            self.app.processEvents()
            time.sleep(0.01)

    def evaluate(self, script: str) -> object:
        answer: list[object] = []
        self.shell.page.runJavaScript(script, answer.append)
        self.until(lambda: answer)
        return answer[0]

    def evaluate_once(self, script: str, seconds: float = 1) -> object:
        """The script's answer, or None when none comes in time: a page that is reloading drops it."""
        answer: list[object] = []
        self.shell.page.runJavaScript(script, answer.append)
        deadline = time.monotonic() + seconds
        while not answer and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.01)
        return answer[0] if answer else None

    def kill_renderer(self) -> None:
        ended: list[bool] = []
        self.shell.page.renderProcessTerminated.connect(lambda *_: ended.append(True))
        os.kill(self.shell.page.renderProcessPid(), signal.SIGKILL)
        self.until(lambda: ended)

    def close(self) -> float:
        started = time.monotonic()
        self.shell.view.close()
        self.until(lambda: not self.shell.view.isVisible())
        return time.monotonic() - started


class Notebook(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"""<script>
            let count = 0;
            onmessage = () => parent.postMessage(++count, '*');
            parent.postMessage(count, '*');
        </script>""")


def renderer_pids() -> set[int]:
    """Find this shell's renderers even on kernels without /proc/<pid>/task/<tid>/children."""
    processes = subprocess.check_output(["ps", "-eo", "pid=,ppid="], text=True)
    children: dict[int, list[int]] = {}
    for line in processes.splitlines():
        pid, parent = map(int, line.split())
        children.setdefault(parent, []).append(pid)

    pids = set()
    pending = [os.getpid()]
    while pending:
        for pid in children.get(pending.pop(), []):
            try:
                args = (
                    Path(f"/proc/{pid}/cmdline")
                    .read_bytes()
                    .replace(b"\0", b" ")
                    .split()
                )
            except FileNotFoundError:
                continue
            if b"--type=zygote" in args:
                pending.append(pid)
            elif b"--type=renderer" in args:
                pids.add(pid)
    return pids


def isolation(window: Window) -> dict[str, object]:
    main_pid = window.shell.page.renderProcessPid()
    window.evaluate("""
        const replies = {};
        onmessage = event => replies[event.origin] = event.data;
        const demo = document.createElement('iframe');
        demo.sandbox = 'allow-scripts';
        demo.srcdoc = `<body>demo<script>parent.postMessage(document.body.innerText, '*')</script>`;
        document.body.append(demo);
    """)
    window.until(lambda: window.evaluate("replies.null === 'demo'"))
    demo = renderer_pids()
    assert demo == {main_pid}, demo
    with (
        ThreadingHTTPServer(("127.0.0.2", 0), Notebook) as first,
        ThreadingHTTPServer(("127.0.0.2", 0), Notebook) as second,
    ):
        for server in (first, second):
            Thread(target=server.serve_forever, daemon=True).start()
        window.evaluate(f"""
            const left = document.createElement('div'), right = document.createElement('div');
            document.body.append(left, right);
            const notebooks = [{first.server_port}, {second.server_port}].map(port => {{
                const frame = document.createElement('iframe');
                frame.sandbox = 'allow-scripts allow-same-origin allow-forms allow-downloads';
                frame.src = 'http://127.0.0.2:' + port + '/';
                left.append(frame);
                return frame;
            }});
            const count = frame => replies[new URL(frame.src).origin];
        """)
        window.until(
            lambda: window.evaluate("notebooks.every(frame => count(frame) === 0)")
        )
        notebooks = renderer_pids()
        assert demo < notebooks and len(notebooks) == 2, notebooks
        window.evaluate("notebooks[0].contentWindow.postMessage('ping', '*')")
        window.until(lambda: window.evaluate("count(notebooks[0]) === 1"))
        window.evaluate("""
            right.moveBefore(notebooks[0], null);
            notebooks[0].contentWindow.postMessage('ping', '*');
        """)
        window.until(lambda: window.evaluate("count(right.firstChild) === 2"))
        window.evaluate("notebooks.forEach(frame => frame.remove())")
        window.until(lambda: renderer_pids() == demo, seconds=5)
        for server in (first, second):
            server.shutdown()
    return {
        "demo": len(demo),
        "notebooks": len(notebooks),
        "after_removal": len(renderer_pids()),
    }


def dead(window: Window) -> dict[str, object]:
    window.kill_renderer()
    window.close()
    return {"closed": True}


def dies_while_saving(window: Window) -> dict[str, object]:
    # Longer than any wait here, so only the crash itself can end the wait.
    desktop_shell.NOTES_SILENCE_SECONDS = 600
    window.shell.view.close()
    window.until(lambda: window.evaluate("window.asked ?? 0"))
    kept_open = window.shell.view.isVisible()
    window.kill_renderer()
    window.until(lambda: not window.shell.view.isVisible())
    return {"kept_open_while_saving": kept_open, "closed": True}


def timed_close(window: Window) -> dict[str, object]:
    return {"seconds": window.close()}


def reload_then_sigterm(window: Window) -> dict[str, object]:
    window.evaluate("history.pushState({}, '', '/session/one'); 0")
    window.evaluate("localStorage.setItem('draft', 'kept'); 0")
    before = f"{window.shell.page.origin}/session/one"
    window.until(lambda: window.shell.page.url().toString() == before)
    window.kill_renderer()
    window.until(lambda: window.loads == 2)
    said = str(window.evaluate("document.body.innerText"))
    window.evaluate("document.querySelector('a').click(); 0")
    window.until(lambda: window.loads == 3)
    window.until(lambda: window.evaluate_once("window.health ?? 0"))
    result = {
        "said": said,
        "same_url": window.shell.page.url().toString() == before,
        "draft": window.evaluate("localStorage.getItem('draft')"),
        "health": window.evaluate("window.health ?? null"),
    }
    window.kill_renderer()
    os.kill(os.getpid(), signal.SIGTERM)
    QTimer.singleShot(10_000, lambda: window.app.exit(2))
    result["exit_code"] = window.app.exec()
    return result


def server_dies(window: Window) -> dict[str, object]:
    shell, page = window.shell, window.shell.page
    window.evaluate("history.pushState({}, '', '/session/one'); 0")
    window.evaluate("localStorage.setItem('draft', 'kept'); 0")
    before = f"{page.origin}/session/one"
    window.until(lambda: page.url().toString() == before)
    first = shell.backend_link.pid
    assert first is not None

    def says(act: Callable[[], object]) -> str:
        """What the next page of the window's own says after `act`, which may start a server."""
        loads = window.loads
        act()
        window.until(
            lambda: window.loads > loads and page.url().scheme() == "data",
            START_TIMEOUT_SECONDS,
        )
        return str(window.evaluate("document.body.innerText"))

    def reload() -> None:
        window.evaluate("document.querySelector('a').click(); 0")

    result: dict[str, object] = {"said": says(lambda: os.kill(first, signal.SIGKILL))}
    for _ in range(100):
        window.app.processEvents()
        time.sleep(0.01)
    result["restarted_by_itself"] = shell.backend_link.attached

    spa = os.environ["VERSTEHEN_SPA_DIR"]
    os.environ["VERSTEHEN_SPA_DIR"] = f"{spa}-missing"
    result["said_after_failure"] = says(reload)

    os.environ["VERSTEHEN_SPA_DIR"] = spa
    loads = window.loads
    reload()
    window.until(lambda: not page.server_stopped)
    for _ in range(3):
        window.app.processEvents()
    overlay = shell.view.starting_overlay
    result["starting_screen"] = overlay is not None and overlay.isVisible()
    window.until(lambda: window.starts == 2, START_TIMEOUT_SECONDS)
    window.until(lambda: page.url().toString() == before and window.loads > loads)
    window.until(lambda: window.evaluate_once("window.health ?? 0"))
    window.until(lambda: shell.view.starting_overlay is None)
    second = shell.backend_link.pid
    result |= {
        "starting_screen_removed": shell.view.starting_overlay is None,
        "new_process": second not in (None, first),
        "same_url": page.url().toString() == before,
        "draft": window.evaluate("localStorage.getItem('draft')"),
        "health": window.evaluate("window.health ?? null"),
    }
    window.close()
    assert second is not None
    deadline = time.monotonic() + 30
    while Path(f"/proc/{second}").exists() and time.monotonic() < deadline:
        window.app.processEvents()
        time.sleep(0.1)
    result["server_left_after_idling"] = Path(f"/proc/{second}").exists()
    return result


def late_frame(window: Window) -> dict[str, object]:
    """The page draws the app's frame some time after it loaded."""
    view = window.shell.view
    outline = view.starting_overlay
    window.until(lambda: view.starting_overlay is None)
    saved = Path(os.environ["VERSTEHEN_DATA_DIR"]) / "window-theme"
    window.until(saved.exists)
    view.show_starting_overlay()
    assert view.starting_overlay is not None
    return {
        "kept_after_load": outline is not None,
        "framed_when_removed": window.evaluate(
            "document.querySelector('[data-app-frame]') !== null"
        ),
        "next_background": view.starting_overlay.theme.background,
    }


def no_frame(window: Window) -> dict[str, object]:
    kept = window.shell.view.starting_overlay is not None
    window.until(lambda: window.shell.view.starting_overlay is None)
    return {"kept_after_load": kept, "removed": True}


def client_restarts(window: Window) -> dict[str, object]:
    shell, page = window.shell, window.shell.page
    window.evaluate("history.pushState({}, '', '/session/one'); 0")
    window.evaluate("localStorage.setItem('draft', 'kept'); 0")
    before = f"{page.origin}/session/one"
    window.until(lambda: page.url().toString() == before)
    first = shell.backend_link.pid
    assert first is not None
    os.kill(first, signal.SIGKILL)
    window.until(lambda: page.server_stopped)
    client = connect_backend()
    window.until(lambda: window.starts == 2, START_TIMEOUT_SECONDS)
    window.until(lambda: page.url().toString() == before)
    window.until(lambda: window.evaluate_once("window.health ?? 0"))
    return {
        "reconnected_to_the_clients": shell.backend_link.pid == client.pid,
        "same_url": page.url().toString() == before,
        "draft": window.evaluate("localStorage.getItem('draft')"),
        "health": window.evaluate("window.health ?? null"),
    }


def main() -> int:
    window = Window()
    scenario = {
        "isolation": isolation,
        "dead": dead,
        "dies-while-saving": dies_while_saving,
        "timed-close": timed_close,
        "reload-then-sigterm": reload_then_sigterm,
        "server-dies": server_dies,
        "client-restarts": client_restarts,
        "late-frame": late_frame,
        "no-frame": no_frame,
    }[sys.argv[1]]
    result = scenario(window)
    window.shell.close()
    window.shell.dispose()
    print(json.dumps(result))
    return 0


raise SystemExit(main())
