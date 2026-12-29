"""The Qt window over a backend child process; it offers a restart when the child stops."""

import logging
from collections.abc import Sequence

from PySide6.QtCore import Qt, QUrl, Slot
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QVBoxLayout, QWidget

from verstehen.desktop.shell import DesktopShell
from verstehen.desktop.split.host import ShellHost
from verstehen.desktop.split.process import BACKEND_COMMAND, BackendProcess

STOPPED_MESSAGE = "The server stopped."
STOPPED_PAGE = "<style>body{background:#09090b}</style>"
logger = logging.getLogger(__name__)


class StoppedOverlay(QWidget):
    """Says the server is gone and offers the one explicit way to start it again."""

    def __init__(self, parent: QWidget, message: str) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setStyleSheet(
            "background: #09090b; color: #fafafa; font-size: 14px;"
            "QPushButton { background: #27272a; border-radius: 6px; padding: 8px 20px; }"
        )
        self.message = QLabel(message, self)
        self.message.setWordWrap(True)
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.restart = QPushButton("Restart", self)
        layout = QVBoxLayout(self)
        layout.addStretch()
        layout.addWidget(self.message)
        layout.addWidget(self.restart, alignment=Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()


class SplitShell(DesktopShell):
    """`DesktopShell` with the server in a child process that it supervises."""

    def __init__(
        self, app: QApplication, command: Sequence[str] = BACKEND_COMMAND
    ) -> None:
        self._command = command
        self._return_url: QUrl | None = None
        self._restarting = False
        self._renderer_gone = False
        super().__init__(app)
        self.page.loadStarted.connect(self._renderer_back)
        self.page.loadFinished.connect(self._keep_overlay_on_top)
        self.page.renderProcessTerminated.connect(self._renderer_ended)

    def _create_server(self) -> BackendProcess:
        self.host = ShellHost(
            self.demo_runner, self.folder_picker, self.file_picker, self.note_picker
        )
        self.backend = BackendProcess(self.host, self.server_exited.emit, self._command)
        return self.backend

    def page_can_save_notes(self) -> bool:
        return not self._renderer_gone

    @Slot()
    def _renderer_back(self) -> None:
        self._renderer_gone = False

    @Slot()
    def _renderer_ended(self) -> None:
        self._renderer_gone = True
        self.view.stop_waiting_for_notes()

    def _abandon_start(self) -> None:
        self.backend.stop_child()

    def _app_url(self, origin: str) -> QUrl:
        url, self._return_url = self._return_url, None
        return url or super()._app_url(origin)

    @Slot()
    def _load_app(self) -> None:
        if self.backend.running:
            self._restarting = False
            super()._load_app()

    @Slot()
    def _server_exited(self) -> None:
        if self._closing or self.backend.running:
            return
        url = self.page.url()
        if self._serving and url.toString().startswith(f"{self.page.origin}/"):
            self._return_url = url
        self._serving = False
        self.page.show_html(STOPPED_PAGE)
        self._show_stopped(STOPPED_MESSAGE)

    @Slot(str)
    def _show_failure(self, reason: str) -> None:
        if not self._restarting:
            super()._show_failure(reason)
            return
        self.view.hide_starting_overlay()
        log_path = self._data_dir / "logs" / "verstehen.log"
        self._show_stopped(f"The server didn't restart: {reason}. See {log_path}")

    def _show_stopped(self, message: str) -> None:
        self._hide_stopped()
        self.view.hide_starting_overlay()
        overlay = StoppedOverlay(self.view, message)
        overlay.restart.clicked.connect(self.restart)
        overlay.setGeometry(self.view.rect())
        overlay.show()
        overlay.raise_()
        self.view.stopped_overlay = overlay

    def _hide_stopped(self) -> None:
        overlay, self.view.stopped_overlay = self.view.stopped_overlay, None
        if overlay is not None:
            overlay.hide()
            overlay.deleteLater()

    @Slot()
    def _keep_overlay_on_top(self) -> None:
        if self.view.stopped_overlay is not None:
            self.view.stopped_overlay.raise_()

    @Slot()
    def restart(self) -> None:
        """Start a new backend on the same origin; only the user asks for this."""
        if self._closing or self.backend.running:
            return
        logger.info("Restarting the backend")
        self._restarting = True
        self._hide_stopped()
        self.view.show_starting_overlay()
        self.start_server()

    def close(self) -> None:
        self.host.stop_serving()
        super().close()
