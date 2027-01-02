"""Reaching the data directory's backend from a window or an external client, starting it if needed.

External clients call `connect_backend()`; its imports stay light."""

import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable, MutableMapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

from verstehen.local import (
    ALREADY_RUNNING_EXIT_CODE,
    BACKEND_FLAG,
    STOP_TIMEOUT_SECONDS,
)
from verstehen.local.channel import Channel
from verstehen.local.endpoint import build_id, open_control_socket, shared_data_dir
from verstehen.local.messages import (
    FROM_BACKEND,
    Cancel,
    FromBackend,
    Hello,
    Kept,
    Quit,
    QuitRefused,
    Request,
    StartFailed,
    Stop,
    Welcome,
)

START_TIMEOUT_SECONDS = 30
KILL_TIMEOUT_SECONDS = 5
# Quitting closes windows, which may be saving, and then shuts the server down.
QUIT_TIMEOUT_SECONDS = 90
POLL_SECONDS = 0.05
# Another backend holds the data directory while it starts or stops; try again after this.
RESPAWN_SECONDS = 0.3
logger = logging.getLogger(__name__)

# Paths a caller may give relative to its own folder; the backend runs in the data directory.
PATH_VARIABLES = (
    "VERSTEHEN_SPA_DIR",
    "VERSTEHEN_ICONS_DIR",
    "VERSTEHEN_FAKE_MODEL_SCRIPT",
    "VERSTEHEN_AGY_COMMAND",
    "VERSTEHEN_CODEX_COMMAND",
)
Send = Callable[[BaseModel], None]


class BackendUnavailable(RuntimeError):
    """No backend could be reached or started; the message says why."""


@dataclass(frozen=True)
class BackendConnection:
    """Where the backend listens and the client token for its `/api/code/external/` routes."""

    base_url: str
    token: str = field(repr=False)
    pid: int


class ControlLink:
    """One connection to the backend: its answer to the hello, then what it asks of a window."""

    def __init__(
        self,
        data_dir: Path,
        hello: Hello,
        on_message: Callable[[Request | Cancel, Send], None] | None = None,
        on_close: Callable[[ControlLink], None] | None = None,
    ) -> None:
        sock = open_control_socket(data_dir)
        if sock is None:
            raise ConnectionRefusedError("No backend is listening.")
        self.reply: Welcome | StartFailed | None = None
        self._answered = threading.Event()
        self._kept = threading.Event()
        self._refusal: str | None = None
        self._on_message = on_message
        self._on_close = on_close
        self.channel = Channel(sock, FROM_BACKEND, self._received, self._closed)
        self.channel.start()
        self.channel.send(hello)

    def _received(self, message: FromBackend) -> None:
        match message:
            case Welcome() | StartFailed():
                self.reply = message
                self._answered.set()
            case Kept():
                self._kept.set()
            case QuitRefused():
                self._refusal = message.reason
                self._kept.set()
            case Request() | Cancel():
                if self._on_message:
                    self._on_message(message, self.channel.send)

    def _closed(self) -> None:
        self._answered.set()
        if self._on_close:
            self._on_close(self)

    def wait(
        self, deadline: float, cancelled: threading.Event
    ) -> Welcome | StartFailed | None:
        """The backend's answer, or None if it hung up, time ran out or the caller gave up."""
        while not self._answered.wait(POLL_SECONDS):
            if cancelled.is_set() or time.monotonic() >= deadline:
                break
        return self.reply

    def stop_backend(self) -> bool:
        """Ask the backend to stop; True once it has gone, False if it has work to keep."""
        self.channel.send(Stop())
        deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
        while not self.channel.closed.wait(POLL_SECONDS):
            if self._kept.is_set() or time.monotonic() >= deadline:
                return False
        return True

    def quit_backend(self, force: bool, timeout: float) -> str | None:
        """Ask the backend to quit; None once it hung up, else why it has not."""
        self.channel.send(Quit(force=force))
        deadline = time.monotonic() + timeout
        while not self.channel.closed.wait(POLL_SECONDS):
            if self._kept.is_set():
                return self._refusal
            if time.monotonic() >= deadline:
                return "Verstehen did not stop in time."
        return self._refusal

    def close(self) -> None:
        self.channel.close()


def backend_command() -> list[str]:
    """The packaged app runs itself again with a flag; from source it runs the module.
    `-P` keeps a project's files in the working directory from shadowing modules."""
    if getattr(sys, "frozen", False):
        return [sys.executable, BACKEND_FLAG]
    return [sys.executable, "-P", "-m", "verstehen.local.server"]


def heap_defaults(environment: MutableMapping[str, str]) -> dict[str, str]:
    """Bound glibc arenas in a Linux process and its children; returns the limits in force.
    A limit named in GLIBC_TUNABLES is the user's own and is left alone."""
    if sys.platform != "linux":
        return {}
    tunables = environment.get("GLIBC_TUNABLES", "").split(":")
    named = {entry.split("=", 1)[0] for entry in tunables}
    return {
        variable: environment.setdefault(variable, default)
        for tunable, variable, default in (
            ("glibc.malloc.arena_max", "MALLOC_ARENA_MAX", "4"),
            ("glibc.malloc.trim_threshold", "MALLOC_TRIM_THRESHOLD_", "131072"),
            ("glibc.malloc.mmap_threshold", "MALLOC_MMAP_THRESHOLD_", "16384"),
        )
        if tunable not in named
    }


def backend_environment(data_dir: Path) -> dict[str, str]:
    environment = {**os.environ, "VERSTEHEN_DATA_DIR": str(data_dir)}
    environment.pop("VERSTEHEN_SERVER", None)
    for name in PATH_VARIABLES:
        if value := environment.get(name):
            # Not `resolve`: a symlinked CLI may behave by the name it is run as.
            environment[name] = os.path.abspath(os.path.expanduser(value))
    heap_defaults(environment)
    if getattr(sys, "frozen", False):
        # The backend outlives this process, so it must not reuse its PyInstaller state.
        environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return environment


def start_backend(data_dir: Path, command: Sequence[str]) -> subprocess.Popen:
    """Start a backend that outlives this process and shares none of its standard streams."""
    logs = data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / "backend-stderr.log").open("ab") as errors:
        process = subprocess.Popen(
            [*command],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=errors,
            start_new_session=True,
            cwd=data_dir,
            env=backend_environment(data_dir),
        )
    logger.info("Started the backend, pid %s", process.pid)
    # Reaps it if it ends while this process still runs.
    threading.Thread(target=process.wait, daemon=True).start()
    return process


def kill_backend(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(STOP_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        logger.warning("The backend did not stop in time; killing it")
        process.kill()
        process.wait(KILL_TIMEOUT_SECONDS)


def is_replaceable(welcome: Welcome) -> bool:
    """A backend from another build that no other window uses; it still decides about its work."""
    return welcome.build != build_id() and welcome.other_windows == 0


def reach_backend(
    hello: Hello,
    on_message: Callable[[Request | Cancel, Send], None] | None = None,
    on_close: Callable[[ControlLink], None] | None = None,
    *,
    timeout: float = START_TIMEOUT_SECONDS,
    command: Sequence[str] | None = None,
    cancelled: threading.Event | None = None,
) -> tuple[ControlLink, Welcome]:
    """Connect to the running backend, or start one. Racing callers end up on the same one."""
    cancelled = cancelled or threading.Event()
    deadline = time.monotonic() + timeout
    process: subprocess.Popen | None = None
    next_start = 0.0
    replaced = False
    try:
        data_dir = shared_data_dir()
        while True:
            if cancelled.is_set():
                raise BackendUnavailable("the connection was given up")
            try:
                link = ControlLink(data_dir, hello, on_message, on_close)
            except ConnectionRefusedError:
                pass
            else:
                reply = link.wait(deadline, cancelled)
                if isinstance(reply, StartFailed):
                    link.close()
                    raise BackendUnavailable(reply.reason)
                if isinstance(reply, Welcome):
                    ours = process is not None and process.pid == reply.pid
                    if ours or replaced or not is_replaceable(reply):
                        return link, reply
                    logger.info("Replacing a backend from another build")
                    if not link.stop_backend():
                        logger.info("The backend has work to finish; using it")
                        return link, reply
                    replaced = True
                link.close()
            if process is not None and (code := process.poll()) is not None:
                if code != ALREADY_RUNNING_EXIT_CODE:
                    raise BackendUnavailable("the server stopped")
                process = None
                next_start = time.monotonic() + RESPAWN_SECONDS
            if time.monotonic() >= deadline:
                if process is not None:
                    kill_backend(process)
                raise BackendUnavailable(f"it took longer than {timeout:g} seconds")
            if process is None and time.monotonic() >= next_start:
                process = start_backend(data_dir, command or backend_command())
            time.sleep(POLL_SECONDS)
    except (OSError, ValueError) as error:
        raise BackendUnavailable(str(error)) from error


def find_backend() -> bool:
    """Whether a healthy backend is running; never starts one."""
    try:
        link = ControlLink(shared_data_dir(), Hello(role="client"))
    except OSError:
        return False
    reply = link.wait(time.monotonic() + START_TIMEOUT_SECONDS, threading.Event())
    link.close()
    return isinstance(reply, Welcome)


def quit_backend(force: bool = False) -> str | None:
    """Quit the running backend, closing its windows. None once none runs, else why it stays.
    Never starts one."""
    try:
        link = ControlLink(shared_data_dir(), Hello(role="client"))
    except ConnectionRefusedError:
        return None
    except OSError as error:
        return str(error)
    try:
        reply = link.wait(time.monotonic() + START_TIMEOUT_SECONDS, threading.Event())
        if isinstance(reply, StartFailed):
            return None
        if reply is None:
            return "Verstehen did not answer."
        if refusal := link.quit_backend(force, QUIT_TIMEOUT_SECONDS):
            return refusal
    finally:
        link.close()
    # A backend from before this command hangs up on it and stays.
    return "This Verstehen is too old to be quit this way." if find_backend() else None


def connect_backend(timeout: float = START_TIMEOUT_SECONDS) -> BackendConnection:
    """The running backend's address and client token, starting it first if needed.

    Blocks; call again after a refused connection or a 401, as a restart changes both."""
    link, welcome = reach_backend(Hello(role="client"), timeout=timeout)
    link.close()
    return BackendConnection(
        f"http://127.0.0.1:{welcome.port}", welcome.token, welcome.pid
    )
