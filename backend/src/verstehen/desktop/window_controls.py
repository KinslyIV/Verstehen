"""What the backend's tray asks of the window: come to the front, or close."""

import asyncio
import os
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, Qt, Signal, Slot

from verstehen.desktop.folder_picker import call_in_loop, resolve

if TYPE_CHECKING:
    from verstehen.desktop.shell import ShellView


class WindowControls(QObject):
    """Its coroutines are awaited off the Qt thread; the window is touched on it."""

    _front_requested = Signal(object, object)
    _close_requested = Signal(object)
    _cancel_close_requested = Signal()

    def __init__(self, view: ShellView) -> None:
        super().__init__()
        self._view = view
        queued = Qt.ConnectionType.QueuedConnection
        self._front_requested.connect(self._bring_forward, queued)
        self._close_requested.connect(self._close, queued)
        self._cancel_close_requested.connect(self._cancel_close, queued)

    async def bring_forward(self, activation_token: str | None) -> None:
        outcome: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._front_requested.emit(activation_token, outcome)
        await outcome

    async def close(self) -> bool:
        """False if unsaved notes keep the window open; a closed one never answers."""
        outcome: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._close_requested.emit(outcome)
        try:
            return await outcome
        except asyncio.CancelledError:
            self._cancel_close_requested.emit()
            raise

    @Slot(object, object)
    def _bring_forward(
        self, activation_token: str | None, outcome: asyncio.Future[Any] | None
    ) -> None:
        view = self._view
        if view.close_refused:
            view.cancel_close()
        if view.is_closing:
            return
        view.setWindowState(view.windowState() & ~Qt.WindowState.WindowMinimized)
        view.show()
        view.raise_()
        # Qt's Wayland backend takes the compositor's permission from this variable.
        if activation_token:
            os.environ["XDG_ACTIVATION_TOKEN"] = activation_token
        view.activateWindow()
        os.environ.pop("XDG_ACTIVATION_TOKEN", None)
        if outcome is not None:
            call_in_loop(outcome, resolve, outcome, None)

    @Slot(object)
    def _close(self, outcome: asyncio.Future[Any]) -> None:
        if outcome.cancelled():
            return

        def refused() -> None:
            # Bring the note that could not be saved where the learner sees it.
            self._bring_forward(None, None)
            call_in_loop(outcome, resolve, outcome, False)

        self._view.close_refused.append(refused)
        self._view.close()

    @Slot()
    def _cancel_close(self) -> None:
        if self._view.close_refused:
            self._view.cancel_close()
