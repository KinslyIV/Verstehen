"""Runs the desktop shell offscreen, probes the page, and prints the result as JSON."""

import asyncio
import json
import os
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWidgets import QApplication

from verstehen.desktop import launch
from verstehen.desktop import shell as desktop_shell
from verstehen.desktop.shell import DesktopShell

SCRIPT = "document.body.innerText"
SAVE_DIR = Path(os.environ.get("PROBE_SAVE_DIR", "."))
EXPECTED_TEXT = sys.argv[2]
STARTUP_TIMEOUT_SECONDS = 30
SERVER_MODULES = (
    "fastapi",
    "uvicorn",
    "pydantic_ai",
    "pymupdf",
    "aiosqlite",
    "verstehen.app",
    "verstehen.serving",
    "verstehen.store",
    "verstehen.session",
    "verstehen.terminal",
)


def main() -> int:
    launch.expose_page_gc()
    app = QApplication(sys.argv)
    shell = DesktopShell(app)
    navigations: list[str] = []
    shell.page.urlChanged.connect(lambda url: navigations.append(url.toString()))
    if os.environ.get("PROBE_MICROPHONE"):

        def answer_permission(*args, **kwargs):
            result["requested_microphone"] = True
            return desktop_shell.QMessageBox.StandardButton.Yes

        desktop_shell.QMessageBox.question = answer_permission
    shell.show()
    overlay = shell.view.starting_overlay
    assert overlay is not None
    result: dict[str, object] = {
        "startup_url": shell.page.url().toString(),
        "startup_text": overlay.accessibleName(),
        "startup_visible": overlay.isVisible(),
    }
    shell.view.resize(960, 640)
    result["startup_covers_view"] = overlay.geometry() == shell.view.rect()
    shell.page.loadStarted.connect(
        lambda: result.update(
            startup_visible_during_load=shell.view.starting_overlay is not None
        )
    )
    shell.server_failed.connect(
        lambda _: result.update(
            startup_removed_on_failure=shell.view.starting_overlay is None
        )
    )
    shell.start_server()
    opened: list[str] = []
    asked: list[str] = []
    desktop_shell.open_externally = lambda url: opened.append(url.toString())

    def choose_save_path(parent, suggested: Path) -> str:
        asked.append(suggested.name)
        return str(SAVE_DIR / suggested.name) if len(asked) == 1 else ""

    desktop_shell.choose_save_path = choose_save_path

    def probe() -> None:
        result["navigations"] = navigations
        result["startup_removed"] = shell.view.starting_overlay is None
        result["page_background"] = shell.page.backgroundColor().name()
        result["server_modules_in_window"] = [
            name for name in SERVER_MODULES if name in sys.modules
        ]
        result["origin"] = shell.page.origin
        result["opened"] = opened
        result["has_icon"] = not shell.view.windowIcon().isNull()
        result["wheel_scroll_lines"] = app.wheelScrollLines()
        result["url"] = shell.page.url().toString()
        settings = shell.page.settings()
        attribute = QWebEngineSettings.WebAttribute
        result["cache_limit"] = shell.profile.httpCacheMaximumSize()
        result["unused_features"] = [
            settings.testAttribute(getattr(attribute, name))
            for name in ("PdfViewerEnabled", "PluginsEnabled", "DnsPrefetchEnabled")
        ]
        result["can_copy"] = settings.testAttribute(
            attribute.JavascriptCanAccessClipboard
        )
        result["can_paste"] = settings.testAttribute(attribute.JavascriptCanPaste)
        shell.page.runJavaScript(
            "JSON.stringify(window.refusedLinks)",
            lambda links: result.update(refused_links=json.loads(links)),
        )
        result["devtools_before_f12"] = shell.devtools is not None
        if os.environ.get("VERSTEHEN_DEVTOOLS") == "1":
            shell.view.activateWindow()
            QTest.keyClick(shell.view, Qt.Key.Key_F12)
            QTimer.singleShot(2000, record_devtools)
        QTimer.singleShot(3500, finish)

    def record_devtools() -> None:
        assert shell.devtools is not None
        result["devtools_shown"] = shell.devtools.isVisible()
        result["devtools_url"] = shell.devtools.url().toString()
        shell.devtools.close()
        result["devtools_detached_on_close"] = (
            shell.devtools is None and shell.page.devToolsPage() is None
        )
        shell.view.activateWindow()
        QTimer.singleShot(200, reopen_devtools)

    def reopen_devtools() -> None:
        shell.view.activateWindow()
        QTest.keyClick(shell.view, Qt.Key.Key_F12)
        result["devtools_reopened"] = (
            shell.devtools is not None and shell.devtools.isVisible()
        )

    def finish() -> None:
        result["asked"] = asked
        result["saved"] = {
            file.name: file.read_text() for file in sorted(SAVE_DIR.iterdir())
        }
        if os.environ.get("PROBE_BACKEND_ASKS"):
            shell.view.showMinimized()
            ask_to_close()
            QTimer.singleShot(100, wait_for_refusal)
            return
        if os.environ.get("PROBE_CANCEL_CLOSE"):
            cancel_pending_close()
            QTimer.singleShot(100, wait_for_cancel)
            return
        shell.view.close()
        if os.environ.get("PROBE_NOTE_CONFLICT"):
            QTimer.singleShot(500, resolve_note)

    def ask_to_close() -> None:
        async def ask() -> None:
            await shell.window_controls.bring_forward("probe-token")
            result["close_answer"] = await shell.window_controls.close()

        threading.Thread(target=asyncio.run, args=(ask(),), daemon=True).start()

    def cancel_pending_close() -> None:
        async def run() -> None:
            task = asyncio.create_task(shell.window_controls.close())
            await asyncio.sleep(0.2)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                result["close_cancelled"] = True
            await shell.window_controls.bring_forward("cancel-token")

        threading.Thread(target=asyncio.run, args=(run(),), daemon=True).start()

    def wait_for_cancel() -> None:
        if not result.get("close_cancelled"):
            QTimer.singleShot(100, wait_for_cancel)
            return

        def finish_after_save() -> None:
            result["kept_open_after_save"] = shell.view.isVisible()
            result["checking_notes"] = shell.view._checking_notes
            shell.view.close()

        shell.page.runJavaScript(
            "window.saved = true", lambda _: QTimer.singleShot(300, finish_after_save)
        )

    def wait_for_refusal() -> None:
        if "close_answer" not in result:
            QTimer.singleShot(100, wait_for_refusal)
            return
        result["kept_open"] = shell.view.isVisible()
        result["minimized"] = shell.view.isMinimized()
        result["token_left"] = "XDG_ACTIVATION_TOKEN" in os.environ
        shell.page.runJavaScript("window.resolved = true", lambda _: ask_to_close())

    def resolve_note() -> None:
        result["kept_open"] = shell.view.isVisible()
        shell.page.runJavaScript("window.resolved = true", lambda _: shell.view.close())

    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS

    def probe_once_shown(text: str) -> None:
        # The outline goes a moment after the text shows, once the app's frame is painted.
        loading = EXPECTED_TEXT not in text or shell.view.starting_overlay is not None
        if loading and time.monotonic() < deadline:
            QTimer.singleShot(200, wait_until_shown)
        else:
            result["text"] = text
            probe()

    def wait_until_shown() -> None:
        shell.page.runJavaScript(SCRIPT, probe_once_shown)

    QTimer.singleShot(int(sys.argv[1]) * 1000, wait_until_shown)
    app.exec()
    result["devtools_closed_with_window"] = (
        shell.devtools is None or not shell.devtools.isVisible()
    )
    shell.close()
    shell.dispose()
    print(json.dumps(result))
    return 0


raise SystemExit(main())
