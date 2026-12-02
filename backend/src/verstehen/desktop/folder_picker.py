import asyncio
import contextlib
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QFileDialog, QWidget


def choose_project_folder(parent: QWidget | None, start_dir: str) -> str:
    """Ask the user for a project directory; an empty string means cancelled."""
    return QFileDialog.getExistingDirectory(parent, "Choose project folder", start_dir)


def call_in_loop(
    outcome: asyncio.Future[str | None], callback: Callable[..., object], *args: object
) -> None:
    """Run `callback` on the waiter's event loop unless that loop has already closed."""
    with contextlib.suppress(RuntimeError):
        outcome.get_loop().call_soon_threadsafe(callback, *args)


def resolve(outcome: asyncio.Future[str | None], result: str | None) -> None:
    if not outcome.done():
        outcome.set_result(result)


class DesktopFolderPicker(QObject):
    """Opens a native folder dialog on the Qt thread; await it from the server thread."""

    _requested = Signal(object)

    def __init__(
        self,
        parent: QWidget | None = None,
        choose: Callable[[QWidget | None, str], str] | None = None,
        start_dir: str | None = None,
    ) -> None:
        super().__init__()
        self._parent = parent
        self._choose = choose or choose_project_folder
        self._start_dir = start_dir or str(Path.home())
        self._lock = asyncio.Lock()
        self._state_lock = threading.Lock()
        self._waiters: set[asyncio.Future[str | None]] = set()
        self._closed = False
        self._requested.connect(self._pick, Qt.ConnectionType.QueuedConnection)

    async def __call__(self) -> str | None:
        async with self._lock:
            outcome: asyncio.Future[str | None] = (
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
    def _pick(self, outcome: asyncio.Future[str | None]) -> None:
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
        """Cancel pending folder-dialog waiters when the desktop window closes."""
        with self._state_lock:
            self._closed = True
            waiters = list(self._waiters)
            self._waiters.clear()
        for outcome in waiters:
            call_in_loop(outcome, outcome.cancel)
