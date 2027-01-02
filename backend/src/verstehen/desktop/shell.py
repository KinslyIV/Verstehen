import json
import logging
import os
import signal
import sys
import threading
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QEventLoop,
    QObject,
    QStandardPaths,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QDesktopServices,
    QIcon,
    QKeySequence,
    QResizeEvent,
    QShortcut,
)
from PySide6.QtNetwork import QNetworkCookie
from PySide6.QtWebEngineCore import (
    QWebEngineDownloadRequest,
    QWebEngineNewWindowRequest,
    QWebEnginePage,
    QWebEnginePermission,
    QWebEngineProfile,
    QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QWidget

from verstehen.config import TOKEN_COOKIE, resolve_data_dir
from verstehen.desktop.backend_link import BackendLink
from verstehen.desktop.demo_runner import DesktopDemoRunner, register_demo_scheme
from verstehen.desktop.folder_picker import (
    DesktopFilePicker,
    DesktopFolderPicker,
    DesktopNotePicker,
)
from verstehen.desktop.lesson_view import DesktopLessonView
from verstehen.desktop.links import navigation_for
from verstehen.desktop.native_host import NativeHost
from verstehen.desktop.outline import (
    StartingOutline,
    Theme,
    save_theme,
    saved_theme,
)
from verstehen.desktop.pages import failure_page, server_stopped_page, stopped_page
from verstehen.desktop.window_controls import WindowControls
from verstehen.local import WINDOW_COOKIE, icons_directory
from verstehen.local.client import BackendUnavailable, find_backend

WINDOW_SIZE = (1280, 800)
# One wheel notch scrolls 120 px, as in Chromium; Qt's default of 3 lines gives 60 px.
WHEEL_SCROLL_LINES = 6
# How long a closing window waits for any answer from the page; each answer restarts it.
NOTES_SILENCE_SECONDS = 15.0
# How often the stopped page looks for a backend that someone else started.
BACKEND_POLL_SECONDS = 1.0
# The starting outline goes once the app has painted its frame; these limits end it anyway.
FRAME_POLL_MS = 30
FRAME_LIMIT_MS = 3000
LOAD_LIMIT_MS = 30_000
# The longest start-up waits for the window to appear before it carries on without it.
FIRST_FRAME_LIMIT_SECONDS = 0.3
# True once the app's main area has been on screen for a frame.
APP_FRAME_SCRIPT = (
    "(() => { if (!window.verstehenPainted && document.querySelector('[data-app-frame]'))"
    " requestAnimationFrame(() => requestAnimationFrame(() => window.verstehenPainted = true));"
    " return window.verstehenPainted === true; })()"
)
THEME_SCRIPT = "localStorage.getItem('mode-watcher-mode')"
logger = logging.getLogger(__name__)


def window_icon() -> QIcon:
    icon = QIcon()
    for file in sorted(icons_directory().glob("*.png")):
        icon.addFile(str(file))
    return icon


def open_externally(url: QUrl) -> None:
    QDesktopServices.openUrl(url)


def refused_link_script(url: str) -> str:
    """The script that tells the app a link was refused; window.open returns a window either way."""
    return f"window.dispatchEvent(new CustomEvent('verstehen:link-refused', {{ detail: {json.dumps(url)} }}))"


def choose_save_path(parent: QWidget, suggested: Path) -> str:
    """Ask where to save a download; an empty string means the user cancelled."""
    path, _ = QFileDialog.getSaveFileName(parent, "Save file", str(suggested))
    return path


class ShellPage(QWebEnginePage):
    """The app page: it stays on the app's origin and sends allowed links to the desktop.

    It may write to the clipboard (Copy buttons) but not read it (no JavaScript paste)."""

    restart_requested = Signal()

    def __init__(self, profile: QWebEngineProfile, parent: QObject) -> None:
        super().__init__(profile, parent)
        self.origin: str | None = None
        self.server_stopped = False
        self._showing_html = False
        self.settings().setAttribute(
            QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True
        )
        for attribute in (
            QWebEngineSettings.WebAttribute.PdfViewerEnabled,
            QWebEngineSettings.WebAttribute.PluginsEnabled,
            QWebEngineSettings.WebAttribute.DnsPrefetchEnabled,
        ):
            self.settings().setAttribute(attribute, False)
        self.newWindowRequested.connect(self._open_requested_window)

        self.permissionRequested.connect(self._permission_requested)

    @Slot(QWebEnginePermission)
    def _permission_requested(self, permission: QWebEnginePermission) -> None:
        if (
            self.origin
            and not self.server_stopped
            and permission.origin().toString().rstrip("/") == self.origin
            and permission.permissionType()
            == QWebEnginePermission.PermissionType.MediaAudioCapture
            and QMessageBox.question(
                QApplication.activeWindow(),
                "Live voice",
                "Allow Verstehen to send microphone audio and lesson context to Codex? "
                "The transcript will be saved in side chat and follow its tutor sharing setting.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            == QMessageBox.StandardButton.Yes
        ):
            permission.grant()
        else:
            permission.deny()

    def show_html(self, content: str) -> None:
        """Show a page of our own; only the navigation this starts may load a data: URL."""
        self._showing_html = True
        self.setHtml(content)

    def acceptNavigationRequest(self, url, type, isMainFrame) -> bool:
        if self._showing_html and url.scheme() == "data":
            self._showing_html = False
            return True
        match navigation_for(url.toString(), self.origin, is_main_frame=isMainFrame):
            case "load":
                if self.server_stopped and isMainFrame:
                    self.restart_requested.emit()
                    return False
                return True
            case "open-externally":
                open_externally(url)
            case "block":
                pass
        return False

    @Slot(QWebEngineNewWindowRequest)
    def _open_requested_window(self, request: QWebEngineNewWindowRequest) -> None:
        url = request.requestedUrl()
        if (
            navigation_for(url.toString(), None, is_main_frame=True)
            == "open-externally"
        ):
            open_externally(url)
        else:
            self.runJavaScript(refused_link_script(url.toString()))


class ShellView(QWidget):
    """The window: the web view, once added, under the starting outline. Closing it detaches
    from the backend before the app exits."""

    def __init__(self, shell: "DesktopShell") -> None:
        super().__init__()
        self._shell = shell
        self._checking_notes = False
        self._notes_saved = False
        self._close_attempt = 0
        self._silence = QTimer(self)
        self._silence.setSingleShot(True)
        self._silence.setTimerType(Qt.TimerType.PreciseTimer)
        self._silence.timeout.connect(self._give_up_on_notes)
        self._outline_limit = QTimer(self)
        self._outline_limit.setSingleShot(True)
        self._outline_limit.timeout.connect(self.hide_starting_overlay)
        self.starting_overlay: StartingOutline | None = None
        self.web: QWebEngineView | None = None
        # Told False when unsaved notes keep the window open after a close.
        self.close_refused: list[Callable[[], None]] = []

    def show_first_frame(self) -> None:
        """Show the window and paint it now, ahead of the slow start of the web engine."""
        self.show()
        deadline = time.monotonic() + FIRST_FRAME_LIMIT_SECONDS
        events = QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents
        while self.isVisible() and not self.windowHandle().isExposed():
            if time.monotonic() >= deadline:
                break
            QApplication.processEvents(events)
        QApplication.processEvents(events)

    def add_page(self, page: QWebEnginePage) -> None:
        self.web = QWebEngineView(self)
        self.web.setPage(page)
        self.web.setGeometry(self.rect())
        self.web.show()
        self.setFocusProxy(self.web)
        self.web.setFocus()
        if self.starting_overlay is not None:
            self.starting_overlay.raise_()

    def show_starting_overlay(self) -> None:
        theme = self._shell.theme()
        overlay = StartingOutline(self, theme)
        overlay.setGeometry(self.rect())
        self.starting_overlay = overlay
        if self.web is not None:
            self.web.page().setBackgroundColor(QColor(theme.background))
        if self.isVisible():
            overlay.show()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        for child in (self.web, self.starting_overlay):
            if child is not None:
                child.setGeometry(self.rect())

    def hide_starting_overlay(self) -> None:
        self._outline_limit.stop()
        if self.starting_overlay is not None:
            self.starting_overlay.hide()
            self.starting_overlay.deleteLater()
            self.starting_overlay = None

    def expect_app(self) -> None:
        """Bound how long the outline waits for a load that never finishes."""
        self._outline_limit.start(LOAD_LIMIT_MS)

    def await_app_frame(self, loaded: bool) -> None:
        """Keep the outline until the loaded page has painted the app."""
        if not loaded:
            self.hide_starting_overlay()
        elif self.starting_overlay is not None:
            self._outline_limit.start(FRAME_LIMIT_MS)
            self._look_for_frame()

    def _look_for_frame(self) -> None:
        if self.starting_overlay is not None:
            self._shell.page.runJavaScript(APP_FRAME_SCRIPT, self._frame_looked_for)

    def _frame_looked_for(self, painted: object) -> None:
        if painted is True:
            self.hide_starting_overlay()
            self._shell.remember_theme()
        else:
            QTimer.singleShot(FRAME_POLL_MS, self._look_for_frame)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.web is None:
            # Closed during the first frame: there is no page to ask, only a backend to leave.
            self._shell.abandon()
            super().closeEvent(event)
            return
        page = self._shell.page
        # A dead renderer has no process id and never answers.
        if not self._notes_saved and page.origin and page.renderProcessPid():
            event.ignore()
            if not self._checking_notes:
                self._checking_notes = True
                self._close_attempt += 1
                self._shell.remember_theme()
                self._check_notes(self._close_attempt)
            return
        self._shell.close()
        super().closeEvent(event)

    @property
    def is_closing(self) -> bool:
        return self._notes_saved or self._shell.closing

    def cancel_close(self) -> None:
        """Abort a pending close while it still waits for notes to finish saving."""
        if not self._checking_notes or self._notes_saved:
            return
        self._close_attempt += 1
        self._silence.stop()
        self._checking_notes = False
        self.close_refused.clear()

    def stop_waiting_for_notes(self) -> None:
        """Finish a close that waits on a page which can no longer answer."""
        if self._checking_notes:
            self._give_up_on_notes()

    def _give_up_on_notes(self) -> None:
        logger.warning("Closing without an answer from the page about unsaved notes")
        self._finish_close()

    def _finish_close(self) -> None:
        self._silence.stop()
        self._checking_notes = False
        self._notes_saved = True
        self.close()

    def _check_notes(self, attempt: int) -> None:
        if (
            self._notes_saved
            or not self._checking_notes
            or attempt != self._close_attempt
        ):
            return
        self._silence.start(int(NOTES_SILENCE_SECONDS * 1000))
        self._shell.page.runJavaScript(
            "window.saveNotesForClose?.() ?? 'ready'",
            partial(self._notes_status, attempt),
        )

    def _notes_status(self, attempt: int, status: object) -> None:
        if (
            self._notes_saved
            or not self._checking_notes
            or attempt != self._close_attempt
        ):
            return
        self._silence.stop()
        if status == "saving":
            QTimer.singleShot(50, partial(self._check_notes, attempt))
        elif status == "ready":
            self._finish_close()
        else:
            self._checking_notes = False
            refused, self.close_refused = self.close_refused, []
            for tell in refused:
                tell()


class DevToolsView(QWebEngineView):
    """A DevTools window that detaches and disposes its renderer when closed."""

    def __init__(self, on_close: Callable[[], None]) -> None:
        super().__init__()
        self._on_close = on_close

    def closeEvent(self, event: QCloseEvent) -> None:
        self._on_close()
        super().closeEvent(event)


class DesktopShell(QObject):
    """The Qt window: it shows the starting screen, attaches to the backend, then loads the app."""

    server_started = Signal()
    server_failed = Signal(str)
    server_exited = Signal()
    backend_found = Signal()

    def __init__(
        self, app: QApplication, backend_link: BackendLink | None = None
    ) -> None:
        super().__init__()
        app.setWheelScrollLines(WHEEL_SCROLL_LINES)
        self._data_dir = resolve_data_dir(create=False)
        self.closing = False
        self.backend_link = backend_link or BackendLink()
        # Set from the moment the server dies until the next one has loaded this path.
        self._return_path: str | None = None
        self._stop_looking = threading.Event()
        self.demo_runner = DesktopDemoRunner()
        self.view = ShellView(self)
        self.view.setWindowTitle("Verstehen")
        self.view.setWindowIcon(window_icon())
        self.view.resize(*WINDOW_SIZE)
        self.view.show_starting_overlay()
        # Creating the profile starts the web engine, which takes long enough to show first.
        self.view.show_first_frame()
        if self.closing:
            return
        # Qt has read it by now, and programs opened from the window must not get it.
        if "QT_WIDGETS_RHI" not in os.environ:
            os.unsetenv("QT_WIDGETS_RHI")
        self.profile = QWebEngineProfile("verstehen", self)
        self.profile.setPersistentStoragePath(str(self._data_dir / "webengine"))
        self.profile.setHttpCacheMaximumSize(8 * 1024 * 1024)
        self.profile.setCachePath(str(self._data_dir / "webengine-cache"))
        self.folder_picker = DesktopFolderPicker(self.view)
        self.file_picker = DesktopFilePicker(self.view)
        self.note_picker = DesktopNotePicker(self.view)
        self.window_controls = WindowControls(self.view)
        native_host = NativeHost(
            self.demo_runner,
            self.folder_picker,
            self.file_picker,
            self.note_picker,
            self.window_controls,
            DesktopLessonView(
                self.view,
                lambda: self.view.web if self.view.starting_overlay is None else None,
            ),
        )
        self.page = ShellPage(self.profile, self)
        self.page.renderProcessTerminated.connect(self._renderer_ended)
        self.page.restart_requested.connect(self._restart_server)
        self.page.setBackgroundColor(QColor(self.theme().background))
        self.view.add_page(self.page)
        self.devtools: QWebEngineView | None = None
        if os.environ.get("VERSTEHEN_DEVTOOLS") == "1":
            self._enable_devtools()
        self.profile.downloadRequested.connect(self._save_download)
        self.server_started.connect(self._load_app)
        self.server_failed.connect(self._show_failure)
        self.server_exited.connect(self._server_exited)
        self.backend_found.connect(self._restart_server)
        # Last: the requests a link begun before the window has queued run from here on.
        self.backend_link.serve(native_host, on_lost=self.server_exited.emit)

    def show(self) -> None:
        self.view.show()

    def theme(self) -> Theme:
        return saved_theme(self._data_dir)

    def remember_theme(self) -> None:
        """Save the theme the page shows, which the next starting outline takes."""
        self.page.runJavaScript(THEME_SCRIPT, partial(save_theme, self._data_dir))

    def start_server(self) -> None:
        """Attach to the backend off the Qt thread; the result returns by signal."""
        threading.Thread(target=self._start_and_wait, daemon=True).start()

    def _start_and_wait(self) -> None:
        if self.closing:
            return
        try:
            self.backend_link.connect()
        except BackendUnavailable as error:
            if not self.closing:
                self.server_failed.emit(str(error))
        else:
            if not self.closing:
                self.server_started.emit()

    def _origin(self) -> str:
        return f"http://127.0.0.1:{self.backend_link.port}"

    @Slot()
    def _load_app(self) -> None:
        if not self.backend_link.attached:
            return
        origin = self._origin()
        for name, value in (
            (TOKEN_COOKIE, self.backend_link.token),
            (WINDOW_COOKIE, self.backend_link.window),
        ):
            cookie = QNetworkCookie(name.encode(), value.encode())
            cookie.setDomain("127.0.0.1")
            cookie.setPath("/")
            cookie.setHttpOnly(True)
            cookie.setSameSitePolicy(QNetworkCookie.SameSite.Strict)
            self.profile.cookieStore().setCookie(cookie, QUrl(origin))
        self.page.origin = origin
        path, self._return_path = self._return_path, None
        # Only this load ends the starting screen; a refused Reload link also finishes a load.
        self.page.loadFinished.connect(
            self.view.await_app_frame, Qt.ConnectionType.SingleShotConnection
        )
        self.view.expect_app()
        self.page.load(QUrl(f"{origin}{path or '/'}"))

    @Slot(str)
    def _show_failure(self, reason: str) -> None:
        log_path = self._data_dir / "logs" / "verstehen.log"
        if self._return_path:
            self._show_server_stopped(f"It didn't restart: {reason}. See {log_path}")
            return
        self.view.hide_starting_overlay()
        self.page.show_html(failure_page(reason, log_path))

    @Slot()
    def _renderer_ended(self) -> None:
        if self.closing:
            return
        logger.error("The page's renderer process ended")
        self.view.stop_waiting_for_notes()
        # Qt cannot load a new page from inside this signal.
        QTimer.singleShot(0, self._show_stopped)

    def _show_stopped(self) -> None:
        if self.closing or not self.page.origin:
            return
        url = self.page.url().toString()
        if not url.startswith(f"{self.page.origin}/"):
            url = f"{self.page.origin}/"
        self.view.hide_starting_overlay()
        self.page.show_html(stopped_page(url))

    @Slot()
    def _server_exited(self) -> None:
        """Keep the window open and offer a restart that returns to the same page."""
        if self.closing or self.backend_link.attached:
            return
        if not self.page.origin:
            # Nothing has loaded to return to, so this is a start that failed.
            self._show_failure("the server stopped")
            return
        url = self.page.url().toString()
        if url.startswith(f"{self.page.origin}/"):
            self._return_path = url.removeprefix(self.page.origin)
        self._return_path = self._return_path or "/"
        self._show_server_stopped("Changes that had not been saved yet may be lost.")

    def _show_server_stopped(self, detail: str) -> None:
        assert self._return_path is not None
        self.view.hide_starting_overlay()
        self.page.server_stopped = True
        self.page.show_html(
            server_stopped_page(detail, f"{self.page.origin}{self._return_path}")
        )
        self._stop_looking.set()
        self._stop_looking = threading.Event()
        threading.Thread(
            target=self._look_for_backend, args=(self._stop_looking,), daemon=True
        ).start()

    def _look_for_backend(self, stop: threading.Event) -> None:
        """Reload by itself once another client has started a backend."""
        while not stop.wait(BACKEND_POLL_SECONDS):
            if find_backend():
                self.backend_found.emit()
                return

    @Slot()
    def _restart_server(self) -> None:
        if self.closing or not self.page.server_stopped:
            return
        logger.info("Restarting the server")
        self._stop_looking.set()
        self.page.server_stopped = False
        self.view.show_starting_overlay()
        self.start_server()

    @Slot(QWebEngineDownloadRequest)
    def _save_download(self, download: QWebEngineDownloadRequest) -> None:
        """Save a download where the user chooses, starting in their Downloads folder."""
        downloads = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation
        )
        path = choose_save_path(
            self.view, Path(downloads) / download.downloadFileName()
        )
        if not path:
            download.cancel()
            return
        chosen = Path(path)
        download.setDownloadDirectory(str(chosen.parent))
        download.setDownloadFileName(chosen.name)
        download.accept()

    def abandon(self) -> None:
        """Give up a window closed before the web engine started."""
        self.closing = True
        self.backend_link.close()

    def close(self) -> None:
        """Close DevTools and detach from the backend; called when the window closes."""
        if self.devtools is not None:
            self.devtools.close()
        self.closing = True
        self._stop_looking.set()
        # Detach first, so the backend reports a closed window, not a cancelled request.
        self.backend_link.close()
        self.demo_runner.abort_all()
        self.folder_picker.abort_all()
        self.file_picker.abort_all()
        self.note_picker.abort_all()

    def dispose(self) -> None:
        """Delete the pages before the profile, as Qt requires."""
        self._detach_devtools()
        self.page.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def _enable_devtools(self) -> None:
        QShortcut(QKeySequence("F12"), self.view, self._open_devtools)

    def _open_devtools(self) -> None:
        if self.devtools is not None:
            self.devtools.show()
            self.devtools.raise_()
            self.devtools.activateWindow()
            return
        self.devtools = DevToolsView(self._detach_devtools)
        self.devtools.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.page.setDevToolsPage(self.devtools.page())
        self.devtools.show()

    def _detach_devtools(self) -> None:
        devtools, self.devtools = self.devtools, None
        if devtools is None:
            return
        self.page.setDevToolsPage(None)  # type: ignore[arg-type]
        devtools.deleteLater()


def quit_on_signals(app: QApplication) -> None:
    """Close the app on each SIGINT or SIGTERM; the timer polls once the event loop runs."""
    quitting = False

    def request_quit(*_: object) -> None:
        nonlocal quitting
        quitting = True

    def check_quit() -> None:
        nonlocal quitting
        if quitting:
            quitting = False
            app.quit()

    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, request_quit)
    heartbeat = QTimer(app)
    heartbeat.timeout.connect(check_quit)
    heartbeat.start(50)


def run_desktop(backend_link: BackendLink) -> int:
    """Open the desktop window and run until it closes."""
    # A window painted before the web view exists must already composite on the GPU as the
    # view needs, or Qt replaces the window. `putenv` keeps this out of the backend.
    if "QT_WIDGETS_RHI" not in os.environ:
        os.putenv("QT_WIDGETS_RHI", "1")
    register_demo_scheme()
    app = QApplication(sys.argv)
    app.setApplicationName("Verstehen")
    app.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings)
    shell = DesktopShell(app, backend_link)
    if shell.closing:
        return 0
    quit_on_signals(app)
    shell.show()
    shell.start_server()
    code = app.exec()
    shell.close()
    shell.dispose()
    return code
