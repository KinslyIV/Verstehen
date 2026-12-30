"""The server as a child process of the window. POSIX only: it inherits two file descriptors."""

import logging
import os
import secrets
import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import Future

from verstehen.desktop import SERVER_CHILD_FLAG, STOP_TIMEOUT_SECONDS
from verstehen.desktop.channel import Channel
from verstehen.desktop.messages import (
    TO_WINDOW,
    Cancel,
    Ready,
    Request,
    Start,
    StartFailed,
    ToWindow,
)
from verstehen.desktop.native_host import NativeHost
from verstehen.listener import bind_listener

PREFERRED_PORT = 28420
START_TIMEOUT_SECONDS = 30
KILL_TIMEOUT_SECONDS = 5
logger = logging.getLogger(__name__)


class ServerStartupError(Exception):
    """The server process did not start listening; the message says why."""


def server_command() -> list[str]:
    """The packaged app runs itself again with a flag; from source it runs the module."""
    if getattr(sys, "frozen", False):
        return [sys.executable, SERVER_CHILD_FLAG]
    return [sys.executable, "-m", "verstehen.desktop.server"]


def _listen_on(port: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        bind_listener(listener, "127.0.0.1", port)
        listener.listen()
    except OSError:
        listener.close()
        raise
    return listener


def bind_loopback_listener() -> socket.socket:
    """Listen at once, so a second instance cannot take the port while the app loads.

    Uses the preferred port so the page origin stays stable, or any free port."""
    port = int(os.environ.get("VERSTEHEN_DESKTOP_PORT", PREFERRED_PORT))
    if not 0 <= port <= 65535:
        raise ValueError("VERSTEHEN_DESKTOP_PORT must be between 0 and 65535")
    try:
        return _listen_on(port)
    except OSError:
        return _listen_on(0)


def refuse_waiting_connections(listener: socket.socket) -> None:
    """Drop requests queued while no server ran, so the next one never replays them."""
    listener.setblocking(False)
    try:
        while True:
            connection, _address = listener.accept()
            connection.close()
    except BlockingIOError:
        pass
    finally:
        listener.setblocking(True)


class ServerChild:
    """One spawned server: its process, its channel and the requests it is waiting on."""

    def __init__(
        self,
        command: Sequence[str],
        listener: socket.socket,
        token: str,
        host: NativeHost,
    ) -> None:
        ours, theirs = socket.socketpair()
        with theirs:
            inherited = (theirs.fileno(), listener.fileno())
            try:
                # Its own group: a terminal's Ctrl+C must reach only the window, which saves first.
                self.process = subprocess.Popen(
                    [*command, *map(str, inherited)],
                    pass_fds=inherited,
                    stdin=subprocess.DEVNULL,
                    process_group=0,
                )
            except BaseException:
                ours.close()
                raise
        self.settled = threading.Event()
        self.ready = False
        self.failure: str | None = None
        self._host = host
        self._requests: dict[int, Future[None]] = {}
        self.channel = Channel(ours, TO_WINDOW, self._received, self._closed)
        self.channel.send(Start(token=token))

    def _received(self, message: ToWindow) -> None:
        match message:
            case Ready():
                self.ready = True
                self.settled.set()
            case StartFailed():
                self.failure = message.reason
                self.settled.set()
            case Request():
                work = self._host.submit(message, self.channel.send)
                self._requests[message.id] = work
                work.add_done_callback(lambda _: self._requests.pop(message.id, None))
            case Cancel():
                if running := self._requests.get(message.id):
                    running.cancel()

    def _closed(self) -> None:
        self.settled.set()
        for work in list(self._requests.values()):
            work.cancel()


class ServerProcess:
    """Starts, watches and stops one server child at a time on a listener it keeps.

    The page's origin therefore survives a restart. It only ever signals its own child."""

    def __init__(
        self,
        host: NativeHost,
        on_exit: Callable[[], None],
        command: Sequence[str] | None = None,
    ) -> None:
        self.token = secrets.token_hex(32)
        self.port = 0
        self._host = host
        self._on_exit = on_exit
        self._command = command or server_command()
        self._lock = threading.Lock()
        self._stopped = False
        self._listener: socket.socket | None = None
        self._child: ServerChild | None = None

    @property
    def pid(self) -> int | None:
        with self._lock:
            return None if self._child is None else self._child.process.pid

    @property
    def running(self) -> bool:
        with self._lock:
            return self._child is not None and self._child.process.poll() is None

    def start(self) -> None:
        """Spawn a child unless one is running or the window has stopped for good."""
        with self._lock:
            if self._stopped or (
                self._child is not None and self._child.process.poll() is None
            ):
                return
            try:
                if self._listener is None:
                    self._listener = bind_loopback_listener()
                    self.port = self._listener.getsockname()[1]
                else:
                    refuse_waiting_connections(self._listener)
                child = ServerChild(
                    self._command, self._listener, self.token, self._host
                )
            except (OSError, ValueError) as error:
                raise ServerStartupError(str(error)) from error
            self._child = child
        logger.info(
            "Started the server, pid %s on port %s", child.process.pid, self.port
        )
        threading.Thread(target=self._watch, args=(child,), daemon=True).start()

    def wait_until_healthy(self, timeout: float = START_TIMEOUT_SECONDS) -> None:
        """Wait for the child to say it is listening, fail, or die."""
        with self._lock:
            child = self._child
        if child is None:
            return
        if not child.settled.wait(timeout):
            raise ServerStartupError(f"it took longer than {timeout:g} seconds")
        with self._lock:
            if child.ready or self._stopped:
                return
        raise ServerStartupError(child.failure or "the server stopped")

    def _watch(self, child: ServerChild) -> None:
        code = child.process.wait()
        child.channel.closed.wait(KILL_TIMEOUT_SECONDS)
        child.channel.close()
        logger.info("The server process exited with code %s", code)
        with self._lock:
            crashed = self._child is child and child.ready
        if crashed:
            self._on_exit()

    def stop_child(self) -> None:
        """Ask the child to shut down, and kill it if it takes too long."""
        with self._lock:
            child, self._child = self._child, None
        if child is None:
            return
        child.process.terminate()
        try:
            child.process.wait(STOP_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            logger.warning("The server process did not stop in time; killing it")
            child.process.kill()
            child.process.wait(KILL_TIMEOUT_SECONDS)
        child.channel.close()

    def stop(self) -> None:
        """Stop the child for good and release the port; safe to call twice."""
        with self._lock:
            self._stopped = True
        self.stop_child()
        with self._lock:
            listener, self._listener = self._listener, None
        if listener is not None:
            listener.close()
