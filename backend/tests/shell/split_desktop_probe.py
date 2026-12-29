"""Runs the split shell offscreen through crashes and a close, and prints what happened as JSON."""

import json
import os
import signal
import sys
import time
from collections.abc import Callable

from PySide6.QtWidgets import QApplication

from backend.tests.shell.split_support import alive, descendants
from verstehen.desktop import folder_picker, launch, shell
from verstehen.desktop.demo_runner import register_demo_scheme
from verstehen.desktop.split.shell import SplitShell, StoppedOverlay

TEST_BACKEND = (sys.executable, "-m", "backend.tests.shell.split_test_backend")
BACKEND_MODULES = (
    "fastapi",
    "uvicorn",
    "pydantic_ai",
    "pymupdf",
    "aiosqlite",
    "verstehen.app",
    "verstehen.store",
)


class Window:
    def __init__(self) -> None:
        register_demo_scheme()
        self.app = QApplication(sys.argv)
        self.shell = SplitShell(self.app, TEST_BACKEND)
        self.loads = 0
        self.pages_shown = 0
        self.shell.page.loadFinished.connect(self._loaded)
        self.shell.show()
        self.shell.start_server()

    def _loaded(self, ok: bool) -> None:
        self.pages_shown += ok
        if ok and self.shell.page.url().scheme() == "http":
            self.loads += 1

    def until(self, condition: Callable[[], object], timeout: float = 60) -> None:
        deadline = time.monotonic() + timeout
        while not condition():
            assert time.monotonic() < deadline, "timed out"
            self.app.processEvents()
            time.sleep(0.01)

    def evaluate(self, script: str) -> object:
        results: list[object] = []
        self.shell.page.runJavaScript(script, results.append)
        self.until(lambda: results)
        return results[0]

    def fetch(self, path: str) -> object:
        self.evaluate(
            "window.answer = undefined;"
            f"fetch('{path}', {{method: 'POST'}}).then(r => r.json())"
            ".then(a => window.answer = JSON.stringify(a)); 0"
        )
        self.until(lambda: self.evaluate("window.answer ?? null"))
        return json.loads(str(self.evaluate("window.answer")))

    def kill_renderer(self) -> None:
        ended: list[bool] = []
        self.shell.page.renderProcessTerminated.connect(lambda *_: ended.append(True))
        os.kill(self.shell.page.renderProcessPid(), signal.SIGKILL)
        self.until(lambda: ended)

    def close(self) -> dict[str, object]:
        server = self.shell.backend
        below = descendants(os.getpid())
        backend = server.pid
        started = time.monotonic()
        self.shell.view.close()
        self.until(lambda: not self.shell.view.isVisible())
        self.shell.close()
        result: dict[str, object] = {
            "close_seconds": time.monotonic() - started,
            "backend_alive": backend in below and alive(backend),
            "checks_left": len(self.shell.demo_runner.checks),
        }
        self.shell.dispose()
        return result


def recovery(window: Window) -> dict[str, object]:
    shell_ = window.shell
    result: dict[str, object] = {}
    window.until(lambda: window.loads == 1)
    result["backend_modules_in_shell"] = [
        name for name in BACKEND_MODULES if name in sys.modules
    ]
    window.evaluate(
        "localStorage.setItem('draft', 'unsent words'); history.pushState({}, '', '/session/a'); 0"
    )
    result["picked"] = window.fetch("/api/files/pick-folder")
    result["cancelled"] = window.fetch("/api/files/pick-folder")
    before_url = shell_.page.url().toString()
    before_pid, before_port = shell_.backend.pid, shell_.backend.port
    assert before_pid is not None

    os.kill(before_pid, signal.SIGKILL)
    window.until(lambda: shell_.view.stopped_overlay is not None)
    overlay = shell_.view.stopped_overlay
    assert isinstance(overlay, StoppedOverlay)
    result["overlay"] = [overlay.isVisible(), overlay.message.text()]
    time.sleep(1)
    window.app.processEvents()
    result["restarted_by_itself"] = shell_.backend.running

    spa = os.environ["VERSTEHEN_SPA_DIR"]
    os.environ["VERSTEHEN_SPA_DIR"] = f"{spa}-missing"
    overlay.restart.click()
    window.until(lambda: shell_.view.stopped_overlay not in (None, overlay))
    failed = shell_.view.stopped_overlay
    assert isinstance(failed, StoppedOverlay)
    result["failed_restart_says_why"] = "-missing" in failed.message.text()

    os.environ["VERSTEHEN_SPA_DIR"] = spa
    failed.restart.click()
    window.until(lambda: window.loads == 2)
    result["overlay_after_restart"] = shell_.view.stopped_overlay is not None
    result["new_pid"] = shell_.backend.pid not in (None, before_pid)
    result["same_port"] = shell_.backend.port == before_port
    result["same_url"] = shell_.page.url().toString() == before_url
    result["draft_after_restart"] = window.evaluate("localStorage.getItem('draft')")
    result["health_after_restart"] = window.evaluate(
        "(() => { const r = new XMLHttpRequest(); r.open('GET', '/api/health', false);"
        " r.send(); return r.status })()"
    )

    pid = shell_.backend.pid
    shown = window.pages_shown
    window.kill_renderer()
    assert pid is not None
    result["backend_survived_renderer"] = shell_.backend.pid == pid and alive(pid)
    window.until(lambda: window.pages_shown == shown + 1)
    window.evaluate("document.querySelector('[role=alert] a').click(); 0")
    window.until(lambda: window.pages_shown == shown + 2)
    result["draft_after_renderer"] = window.evaluate("localStorage.getItem('draft')")

    window.evaluate("fetch('/api/probe/demo', {method: 'POST'}).catch(() => {}); 0")
    window.until(lambda: shell_.demo_runner.checks)
    result["demo_check_running"] = True
    return result | window.close()


def dead_renderer(window: Window) -> dict[str, object]:
    window.until(lambda: window.loads == 1)
    window.kill_renderer()
    return window.close()


def main() -> int:
    answers = iter([os.getcwd(), ""])
    launch.PREFERRED_PORT = 0
    folder_picker.choose_project_folder = lambda parent, start_dir: next(answers)
    shell.expose_page_gc()
    scenario = {"recovery": recovery, "dead-renderer": dead_renderer}[sys.argv[1]]
    print(json.dumps(scenario(Window())))
    return 0


raise SystemExit(main())
