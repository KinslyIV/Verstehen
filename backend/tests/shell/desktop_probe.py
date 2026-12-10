"""Runs the desktop shell offscreen, probes the page, and prints the result as JSON."""

import json
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWidgets import QApplication

from verstehen.desktop import shell as desktop_shell
from verstehen.desktop.shell import DesktopShell

SCRIPT = "document.body.innerText"
SAVE_DIR = Path(os.environ.get("PROBE_SAVE_DIR", "."))
EXPECTED_TEXT = sys.argv[2]
STARTUP_TIMEOUT_SECONDS = 30


def main() -> int:
    app = QApplication(sys.argv)
    shell = DesktopShell(app)
    shell.show()
    result: dict[str, object] = {
        "backend_loaded_when_shown": "verstehen.app" in sys.modules
    }
    shell.start_server()
    opened: list[str] = []
    asked: list[str] = []
    desktop_shell.open_externally = lambda url: opened.append(url.toString())

    def choose_save_path(parent, suggested: Path) -> str:
        asked.append(suggested.name)
        return str(SAVE_DIR / suggested.name) if len(asked) == 1 else ""

    desktop_shell.choose_save_path = choose_save_path

    def probe() -> None:
        result["backend_loaded_after_start"] = "verstehen.app" in sys.modules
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
        if shell.devtools is not None:
            shell.view.activateWindow()
            QTest.keyClick(shell.view, Qt.Key.Key_F12)
            QTimer.singleShot(2000, record_devtools)
        QTimer.singleShot(3000, finish)

    def record_devtools() -> None:
        assert shell.devtools is not None
        result["devtools_shown"] = shell.devtools.isVisible()
        result["devtools_url"] = shell.devtools.url().toString()

    def finish() -> None:
        result["asked"] = asked
        result["saved"] = {
            file.name: file.read_text() for file in sorted(SAVE_DIR.iterdir())
        }
        shell.view.close()
        result["devtools_closed_with_window"] = (
            shell.devtools is None or not shell.devtools.isVisible()
        )

    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS

    def probe_once_shown(text: str) -> None:
        if EXPECTED_TEXT not in text and time.monotonic() < deadline:
            QTimer.singleShot(200, wait_until_shown)
        else:
            result["text"] = text
            probe()

    def wait_until_shown() -> None:
        shell.page.runJavaScript(SCRIPT, probe_once_shown)

    QTimer.singleShot(int(sys.argv[1]) * 1000, wait_until_shown)
    app.exec()
    shell.close()
    shell.dispose()
    print(json.dumps(result))
    return 0


raise SystemExit(main())
