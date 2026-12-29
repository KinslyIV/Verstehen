"""Closes the offscreen desktop shell over a dead, hung, or slow page; prints what happened."""

import json
import os
import signal
import sys
import time
from collections.abc import Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from verstehen.desktop import shell as desktop_shell
from verstehen.desktop.shell import DesktopShell, quit_on_signals

SILENCE_SECONDS = 1.0


class Window:
    def __init__(self) -> None:
        desktop_shell.expose_page_gc()
        desktop_shell.NOTES_SILENCE_SECONDS = SILENCE_SECONDS
        self.app = QApplication(sys.argv)
        self.shell = DesktopShell(self.app)
        quit_on_signals(self.app)
        self.loads = 0
        self.shell.page.loadFinished.connect(self._loaded)
        self.shell.show()
        self.shell.start_server()
        self.until(lambda: self.loads == 1)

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
    window.until(lambda: window.evaluate("window.health ?? 0"))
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


def main() -> int:
    window = Window()
    scenario = {
        "dead": dead,
        "dies-while-saving": dies_while_saving,
        "timed-close": timed_close,
        "reload-then-sigterm": reload_then_sigterm,
    }[sys.argv[1]]
    result = scenario(window)
    window.shell.close()
    window.shell.dispose()
    print(json.dumps(result))
    return 0


raise SystemExit(main())
