"""The backend as a child process of the shell. POSIX only: it inherits two file descriptors."""

import logging
import secrets
import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence

from verstehen.desktop.launch import (
    START_TIMEOUT_SECONDS,
    STOP_TIMEOUT_SECONDS,
    ServerStartupError,
    bind_loopback_listener,
)
from verstehen.desktop.split.host import BackendConnection, ShellHost

BACKEND_COMMAND = (sys.executable, "-m", "verstehen.desktop.split.backend")
KILL_TIMEOUT_SECONDS = 5
logger = logging.getLogger(__name__)


def refuse_waiting_connections(listener: socket.socket) -> None:
    """Drop requests queued while no backend ran, so the next one never replays them."""
    listener.setblocking(False)
    try:
        while True:
            connection, _address = listener.accept()
            connection.close()
    except BlockingIOError:
        pass
    finally:
        listener.setblocking(True)


class BackendProcess:
    """Starts, watches and stops one backend child at a time on a listener it keeps.

    The page's origin therefore survives a restart. It only ever signals its own child."""

    def __init__(
        self,
        host: ShellHost,
        on_exit: Callable[[], None],
        command: Sequence[str] = BACKEND_COMMAND,
    ) -> None:
        self.token = secrets.token_hex(32)
        self.port = 0
        self._host = host
        self._on_exit = on_exit
        self._command = command
        self._lock = threading.Lock()
        self._stopped = False
        self._listener: socket.socket | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._connection: BackendConnection | None = None

    @property
    def pid(self) -> int | None:
        with self._lock:
            return None if self._process is None else self._process.pid

    @property
    def running(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    def start(self) -> None:
        """Spawn a child unless one is running or the shell has stopped for good."""
        with self._lock:
            if self._stopped:
                return
            if self._process is not None and self._process.poll() is None:
                return
            try:
                listener = self._open_listener()
                process, connection = self._spawn(listener)
            except OSError as error:
                raise ServerStartupError(str(error)) from error
            self._process, self._connection = process, connection
            connection.start(self.token)
            threading.Thread(
                target=self._watch, args=(process, connection), daemon=True
            ).start()

    def _open_listener(self) -> socket.socket:
        if self._listener is None:
            listener = bind_loopback_listener()
            listener.listen()
            self._listener = listener
            self.port = listener.getsockname()[1]
        else:
            refuse_waiting_connections(self._listener)
        return self._listener

    def _spawn(
        self, listener: socket.socket
    ) -> tuple[subprocess.Popen[bytes], BackendConnection]:
        ours, theirs = socket.socketpair()
        try:
            inherited = (theirs.fileno(), listener.fileno())
            process = subprocess.Popen(
                [*self._command, *map(str, inherited)],
                pass_fds=inherited,
                stdin=subprocess.DEVNULL,
                process_group=0,
            )
        except BaseException:
            ours.close()
            raise
        finally:
            theirs.close()
        logger.info("Started the backend, pid %s on port %s", process.pid, self.port)
        return process, self._host.connect(ours)

    def wait_until_healthy(self, timeout: float = START_TIMEOUT_SECONDS) -> None:
        """Wait for the child to say it is listening, fail, or die."""
        with self._lock:
            process, connection = self._process, self._connection
        if connection is None or process is None:
            return
        if not connection.settled.wait(timeout):
            raise ServerStartupError(f"it took longer than {timeout:g} seconds")
        if connection.ready:
            return
        with self._lock:
            if self._stopped:
                return
        raise ServerStartupError(connection.failure or "the server stopped")

    def _watch(
        self, process: subprocess.Popen[bytes], connection: BackendConnection
    ) -> None:
        code = process.wait()
        connection.wait_closed(KILL_TIMEOUT_SECONDS)
        connection.close()
        logger.info("The backend exited with code %s", code)
        with self._lock:
            crashed = self._process is process and connection.ready
        if crashed:
            self._on_exit()

    def stop_child(self) -> None:
        """Ask the child to shut down, and kill it if it takes too long."""
        with self._lock:
            process, self._process = self._process, None
            connection, self._connection = self._connection, None
        if process is None or connection is None:
            return
        connection.shut_down()
        try:
            process.wait(STOP_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            logger.warning("The backend did not stop in time; killing it")
            process.kill()
            process.wait(KILL_TIMEOUT_SECONDS)
        connection.close()

    def stop(self) -> None:
        """Stop the child for good and release the port; safe to call twice."""
        with self._lock:
            self._stopped = True
        self.stop_child()
        with self._lock:
            listener, self._listener = self._listener, None
        if listener is not None:
            listener.close()
