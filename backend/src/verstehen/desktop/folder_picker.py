import asyncio
import contextlib
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QFileDialog, QWidget


def choose_project_folder(parent: QWidget | None, start_dir: str) -> str:
    """Ask the user for a project directory; an empty string means cancelled."""
    return QFileDialog.getExistingDirectory(parent, "Choose project folder", start_dir)


def choose_files(parent: QWidget | None, start_dir: str) -> list[str]:
    """Ask the user for any number of files; an empty list means cancelled."""
    chosen, _filter = QFileDialog.getOpenFileNames(parent, "Choose files", start_dir)
    return chosen


def call_in_loop(
    outcome: asyncio.Future[Any], callback: Callable[..., object], *args: object
) -> None:
    """Run `callback` on the waiter's event loop unless that loop has already closed."""
    with contextlib.suppress(RuntimeError):
        outcome.get_loop().call_soon_threadsafe(callback, *args)


def resolve[Chosen](
    outcome: asyncio.Future[Chosen | None], result: Chosen | None
) -> None:
    if not outcome.done():
        outcome.set_result(result)


class DesktopDialogPicker[Chosen](QObject):
    """Opens a native dialog on the Qt thread, one at a time; await it from the server thread."""

    _requested = Signal(object)

    def __init__(
        self,
        parent: QWidget | None,
        choose: Callable[[QWidget | None, str], Chosen],
        start_dir: str | None,
    ) -> None:
        super().__init__()
        self._parent = parent
        self._choose = choose
        self._start_dir = start_dir or str(Path.home())
        self._lock = asyncio.Lock()
        self._state_lock = threading.Lock()
        self._waiters: set[asyncio.Future[Chosen | None]] = set()
        self._closed = False
        self._requested.connect(self._pick, Qt.ConnectionType.QueuedConnection)

    async def __call__(self) -> Chosen | None:
        async with self._lock:
            outcome: asyncio.Future[Chosen | None] = (
                asyncio.get_running_loop().create_future()
            )
            with self._state_lock:
                if self._closed:
                    raise asyncio.CancelledError
                self._waiters.add(outcome)
            self._requested.emit(outcome)
            try:
                return await outcome
            finally:
                with self._state_lock:
                    self._waiters.discard(outcome)

    @Slot(object)
    def _pick(self, outcome: asyncio.Future[Chosen | None]) -> None:
        with self._state_lock:
            closed = self._closed
        if closed or outcome.cancelled():
            call_in_loop(outcome, outcome.cancel)
            return
        chosen = self._choose(self._parent, self._start_dir)
        with self._state_lock:
            closed = self._closed
        if closed:
            call_in_loop(outcome, outcome.cancel)
            return
        call_in_loop(outcome, resolve, outcome, chosen or None)

    @Slot()
    def abort_all(self) -> None:
        """Cancel pending dialog waiters when the desktop window closes."""
        with self._state_lock:
            self._closed = True
            waiters = list(self._waiters)
            self._waiters.clear()
        for outcome in waiters:
            call_in_loop(outcome, outcome.cancel)


class DesktopFolderPicker(DesktopDialogPicker[str]):
    """The native project-folder dialog; resolves to None on cancel."""

    def __init__(
        self,
        parent: QWidget | None = None,
        choose: Callable[[QWidget | None, str], str] | None = None,
        start_dir: str | None = None,
    ) -> None:
        super().__init__(parent, choose or choose_project_folder, start_dir)


class DesktopFilePicker(DesktopDialogPicker[list[str]]):
    """The native multi-file dialog; resolves to an empty list on cancel."""

    def __init__(
        self,
        parent: QWidget | None = None,
        choose: Callable[[QWidget | None, str], list[str]] | None = None,
        start_dir: str | None = None,
    ) -> None:
        super().__init__(parent, choose or choose_files, start_dir)

    async def __call__(self) -> list[str]:
        return await super().__call__() or []
