"""The backend's control socket: windows attach to it and clients learn how to connect."""

import contextlib
import logging
import os
import secrets
import socket
import threading
from collections.abc import Callable
from pathlib import Path

from verstehen.local.channel import Channel
from verstehen.local.messages import (
    TO_BACKEND,
    Hello,
    Kept,
    Quit,
    QuitRefused,
    StartFailed,
    Stop,
    ToBackend,
    Welcome,
)
from verstehen.local.window_link import WindowLink, Windows
from verstehen.terminal.service import CLAUDE_CODE_SESSION_MARKERS

logger = logging.getLogger(__name__)


def strip_session_markers() -> None:
    """Forget the agent session a client started the backend from, so ours are not nested."""
    for name in CLAUDE_CODE_SESSION_MARKERS:
        os.environ.pop(name, None)


def adopt_environment(environment: dict[str, str]) -> None:
    """Take a window's environment, as terminals had when the window started its own server."""
    environment = {
        **environment,
        "VERSTEHEN_DATA_DIR": os.environ["VERSTEHEN_DATA_DIR"],
    }
    for name in os.environ.keys() - environment.keys():
        del os.environ[name]
    os.environ.update(environment)
    strip_session_markers()


class Peer:
    """One accepted connection; `window` is set once it says it is a window."""

    def __init__(self, control: "Control", connection: socket.socket) -> None:
        self.window: WindowLink | None = None
        self.role = "client"
        self._control = control
        self.channel = Channel(connection, TO_BACKEND, self._received, self._closed)
        self.channel.start()

    def _received(self, message: ToBackend) -> None:
        match message:
            case Hello():
                self._control.hello(self, message)
            case Stop():
                self._control.on_stop_request(self)
            case Quit():
                self._control.on_quit_request(self, message.force)
            case _:
                if self.window:
                    self.window.received(message)

    def _closed(self) -> None:
        self._control.gone(self)


class Control:
    """Listens on the control socket until told to stop, counting the attached windows.

    Its lock makes "no window, so stop" and a new hello mutually exclusive."""

    def __init__(self, path: Path, windows: Windows, build: str) -> None:
        self.path = path
        self.windows = windows
        self.build = build
        self.window_token = secrets.token_hex(32)
        self.client_token = secrets.token_hex(32)
        self.on_activity: Callable[[], None] = lambda: None
        # Until the app runs there is nobody to say whether it has work, so it is kept.
        self.on_stop_request: Callable[[Peer], object] = lambda peer: peer.channel.send(
            Kept()
        )
        self.on_last_window_gone: Callable[[], object] = lambda: None
        self.on_quit_request: Callable[[Peer, bool], object] = lambda peer, force: (
            peer.channel.send(QuitRefused(reason="Verstehen is still starting."))
        )
        # The environment of the window that attached last, for a window opened later.
        self.window_environment: dict[str, str] | None = None
        self._lock = threading.RLock()
        self._port: int | None = None
        self._failure: str | None = None
        self._waiting: list[Peer] = []
        self._closing = False
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)

    def listen(self) -> None:
        """Replace a dead backend's socket; only the holder of the data lock may call this."""
        self.path.unlink(missing_ok=True)
        self._listener.bind(str(self.path))
        self.path.chmod(0o600)
        self._listener.listen()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        with contextlib.suppress(OSError):
            while True:
                connection, _address = self._listener.accept()
                Peer(self, connection)

    def hello(self, peer: Peer, message: Hello) -> None:
        with self._lock:
            if self._closing:
                peer.channel.close()
                return
            peer.role = message.role
            if message.role == "window" and peer.window is None:
                if message.environment is not None:
                    self.window_environment = message.environment
                    if not self.windows.count:
                        adopt_environment(message.environment)
                peer.window = WindowLink(secrets.token_hex(16), peer.channel.send)
                self.windows.attach(peer.window)
                logger.info("A window attached")
            self.on_activity()
            if self._failure is not None:
                peer.channel.send(StartFailed(reason=self._failure))
            elif self._port is None:
                self._waiting.append(peer)
            else:
                self._welcome(peer, self._port)

    def _welcome(self, peer: Peer, port: int) -> None:
        peer.channel.send(
            Welcome(
                port=port,
                token=self.window_token if peer.window else self.client_token,
                pid=os.getpid(),
                build=self.build,
                other_windows=self.windows.count - (peer.window is not None),
                window=peer.window.id if peer.window else None,
            )
        )

    def ready(self, port: int) -> None:
        with self._lock:
            self._port = port
            waiting, self._waiting = self._waiting, []
            for peer in waiting:
                self._welcome(peer, port)

    def start_failed(self, reason: str) -> None:
        with self._lock:
            self._failure = reason
            waiting, self._waiting = self._waiting, []
            for peer in waiting:
                peer.channel.send(StartFailed(reason=reason))

    def gone(self, peer: Peer) -> None:
        with self._lock:
            if peer in self._waiting:
                self._waiting.remove(peer)
            if peer.window is None:
                return
            self.windows.detach(peer.window)
            logger.info("A window detached")
            self.on_activity()
            if not self.windows.count:
                self.on_last_window_gone()

    def stop_if_no_window(self, besides: Peer | None = None) -> bool:
        """Stop listening unless a window other than `besides` is attached; True if this call did."""
        with self._lock:
            own = besides is not None and besides.window is not None
            if self._closing or self.windows.count > own:
                return False
            self.stop_listening()
            return True

    def stop_listening(self) -> None:
        """Later callers find no socket and start a new backend once this one has exited."""
        with self._lock:
            if self._closing:
                return
            self._closing = True
            self.path.unlink(missing_ok=True)
            with contextlib.suppress(OSError):
                self._listener.shutdown(socket.SHUT_RDWR)
            self._listener.close()
