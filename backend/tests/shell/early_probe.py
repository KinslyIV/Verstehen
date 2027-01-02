"""Drives what happens to the desktop window before its page exists, and prints JSON."""

import json
import os
import signal
import subprocess
import sys
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from verstehen.desktop import launch
from verstehen.desktop import shell as desktop_shell
from verstehen.desktop.backend_link import BackendLink

LIMIT_SECONDS = 30


def closed_while_painting() -> dict[str, object]:
    """A close that arrives during the first frame."""
    engines: list[bool] = []
    paint = desktop_shell.ShellView.show_first_frame

    def close_while_painting(self: desktop_shell.ShellView) -> None:
        QTimer.singleShot(0, self.close)
        # Ends a run that wrongly went on to the event loop.
        QTimer.singleShot(5000, lambda: QApplication.exit(2))
        paint(self)

    class RecordedProfile(desktop_shell.QWebEngineProfile):
        def __init__(self, *args) -> None:
            engines.append(True)
            super().__init__(*args)

    desktop_shell.ShellView.show_first_frame = close_while_painting
    desktop_shell.QWebEngineProfile = RecordedProfile
    link = BackendLink()
    code = desktop_shell.run_desktop(link)
    # A link that was closed attaches to nothing.
    link.connect()
    return {"code": code, "engine_started": bool(engines), "attached": link.attached}


def child_environment() -> dict[str, object]:
    """What a program opened from the running window inherits."""
    result: dict[str, object] = {}

    def look(self: desktop_shell.DesktopShell) -> None:
        command = ["sh", "-c", 'printf %s "${QT_WIDGETS_RHI-unset}"']
        done = subprocess.run(command, capture_output=True, text=True, check=True)
        result["rhi"] = done.stdout
        QTimer.singleShot(0, QApplication.quit)

    desktop_shell.DesktopShell.start_server = look
    desktop_shell.run_desktop(BackendLink())
    return result


def lost_before_load() -> dict[str, object]:
    """The backend dies after the window took its link, before any page loaded."""
    app = QApplication(sys.argv)

    def until(done) -> None:
        deadline = time.monotonic() + LIMIT_SECONDS
        while not done():
            assert time.monotonic() < deadline, "timed out"
            app.processEvents()
            time.sleep(0.01)

    link = BackendLink()
    link.begin()
    until(lambda: link.attached)
    shell = desktop_shell.DesktopShell(app, link)
    loads: list[bool] = []
    shell.page.loadFinished.connect(loads.append)
    pid = link.pid
    assert pid is not None
    os.kill(pid, signal.SIGKILL)
    until(lambda: not link.attached)
    shell.show()
    shell.start_server()
    until(lambda: loads)
    # Long enough for a second start or page to show up.
    end = time.monotonic() + 3
    until(lambda: time.monotonic() >= end)
    text: list[str] = []
    shell.page.runJavaScript("document.body.innerText", text.append)
    until(lambda: text)
    result: dict[str, object] = {"said": text[0], "attached": link.attached}
    shell.close()
    shell.dispose()
    return result


launch.expose_page_gc()
scenario = {
    "closed-while-painting": closed_while_painting,
    "child-environment": child_environment,
    "lost-before-load": lost_before_load,
}[sys.argv[1]]
print(json.dumps(scenario()))
