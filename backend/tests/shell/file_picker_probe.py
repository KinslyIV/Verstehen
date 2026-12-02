"""Runs DesktopFilePicker offscreen from a worker thread and prints the JSON result."""

import asyncio
import json
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QMetaObject, Qt, QThread
from PySide6.QtWidgets import QApplication, QWidget

from verstehen.desktop.folder_picker import DesktopFilePicker


def main() -> int:
    app = QApplication(sys.argv)
    parent = QWidget()
    answers = iter([["/tmp/a.pdf", "/tmp/b.md"], []])
    seen: dict[str, object] = {}

    def fake_choose(dialog_parent: QWidget | None, start_dir: str) -> list[str]:
        seen["on_qt_thread"] = QThread.currentThread() == app.thread()
        seen["parent_matches"] = dialog_parent is parent
        seen["start_dir_is_home"] = start_dir == str(Path.home())
        return next(answers)

    picker = DesktopFilePicker(parent, choose=fake_choose)
    outcome: list[dict[str, object] | BaseException] = []

    async def exercise() -> dict[str, object]:
        chosen = await picker()
        cancelled = await picker()
        picker.abort_all()
        post_abort_cancelled = False
        try:
            await picker()
        except asyncio.CancelledError:
            post_abort_cancelled = True
        return {
            "chosen": chosen,
            "cancelled": cancelled,
            **seen,
            "post_abort_cancelled": post_abort_cancelled,
        }

    def run_worker() -> None:
        try:
            outcome.append(asyncio.run(exercise()))
        except BaseException as error:
            outcome.append(error)
        QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)

    threading.Thread(target=run_worker, daemon=True).start()
    app.exec()
    if isinstance(outcome[0], BaseException):
        raise outcome[0]
    print(json.dumps(outcome[0]))
    return 0


raise SystemExit(main())
