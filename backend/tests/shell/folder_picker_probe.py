"""Runs DesktopFolderPicker offscreen across threads and prints the JSON result."""

import asyncio
import json
import sys
import threading
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QEventLoop,
    QMetaObject,
    Qt,
    QThread,
    QTimer,
)
from PySide6.QtWidgets import QApplication, QWidget

from verstehen.desktop.folder_picker import DesktopFolderPicker


def main() -> int:
    app = QApplication(sys.argv)
    parent = QWidget()
    calls: list[dict[str, object]] = []
    responses = iter(
        ["/tmp/chosen-project", "", "/tmp/concurrent-a", "/tmp/concurrent-b"]
    )
    in_choose = False
    overlapped = False

    def fake_choose(dialog_parent: QWidget | None, start_dir: str) -> str:
        nonlocal in_choose, overlapped
        if in_choose:
            overlapped = True
        in_choose = True
        try:
            calls.append(
                {
                    "on_qt_thread": QThread.currentThread() == app.thread(),
                    "parent_matches": dialog_parent is parent,
                    "start_dir_is_home": start_dir == str(Path.home()),
                }
            )
            if len(calls) <= 4:
                return next(responses)
            loop = QEventLoop()
            QTimer.singleShot(0, picker.abort_all)
            QTimer.singleShot(20, loop.quit)
            loop.exec()
            return "/tmp/ignored-after-abort"
        finally:
            in_choose = False

    picker = DesktopFolderPicker(parent, choose=fake_choose)
    outcome: list[dict[str, object] | BaseException] = []

    async def exercise() -> dict[str, object]:
        first = await picker()
        second = await picker()
        concurrent = await asyncio.gather(picker(), picker())
        inflight_cancelled = False
        try:
            await picker()
        except asyncio.CancelledError:
            inflight_cancelled = True
        post_abort_cancelled = False
        try:
            await picker()
        except asyncio.CancelledError:
            post_abort_cancelled = True
        return {
            "first": first,
            "second": second,
            "concurrent": list(concurrent),
            "overlapped": overlapped,
            "inflight_cancelled": inflight_cancelled,
            "post_abort_cancelled": post_abort_cancelled,
            "calls": calls,
        }

    def run_worker() -> None:
        try:
            outcome.append(asyncio.run(exercise()))
        except BaseException as error:
            outcome.append(error)
        QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)

    threading.Thread(target=run_worker, daemon=True).start()
    app.exec()
    parent.deleteLater()
    picker.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if isinstance(outcome[0], BaseException):
        raise outcome[0]
    print(json.dumps(outcome[0]))
    return 0


raise SystemExit(main())
