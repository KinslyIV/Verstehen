"""Showing the window from the backend: raise the open one, else start a window process."""

import asyncio
import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from verstehen.local.control import Control
from verstehen.local.messages import RaiseWindow
from verstehen.local.notify import send_notification
from verstehen.local.window_link import WindowClosed, WindowError

# How long a window that was just started may take to attach before a click starts another.
OPENING_SECONDS = 30.0
NO_DISPLAY = "Verstehen can't find your display. Open it from your app launcher."
logger = logging.getLogger(__name__)


def window_command() -> list[str]:
    """The packaged app runs itself again; from source it runs the module."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "desktop"]
    return [sys.executable, "-P", "-m", "verstehen", "desktop"]


def window_environment(
    base: Mapping[str, str], data_dir: Path, activation_token: str | None
) -> dict[str, str] | None:
    """A clean window's environment from `base`, or None when no display can be found."""
    environment = {**base, "VERSTEHEN_DATA_DIR": str(data_dir)}
    for name in ("XDG_ACTIVATION_TOKEN", "DESKTOP_STARTUP_ID"):
        environment.pop(name, None)
    if activation_token:
        environment["XDG_ACTIVATION_TOKEN"] = activation_token
    if getattr(sys, "frozen", False):
        environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    if environment.get("WAYLAND_DISPLAY") or environment.get("DISPLAY"):
        return environment
    # A backend an agent started over SSH has neither; the compositor's socket still exists.
    runtime = environment.get("XDG_RUNTIME_DIR")
    sockets = sorted(Path(runtime).glob("wayland-[0-9]*")) if runtime else []
    if socket := next((path for path in sockets if path.is_socket()), None):
        environment["WAYLAND_DISPLAY"] = socket.name
        return environment
    return None


class WindowLauncher:
    """Never starts a second window while one is attached or still starting."""

    def __init__(
        self, control: Control, data_dir: Path, command: Sequence[str] | None = None
    ) -> None:
        self._control = control
        self._data_dir = data_dir
        self._command = command
        self._process: subprocess.Popen | None = None
        self._started = 0.0
        self._tasks: set[asyncio.Task[None]] = set()

    def open(self, activation_token: str | None = None) -> None:
        if self._control.windows.count:
            self._spawn_task(self._raise(activation_token))
        elif not self._opening():
            self._start(activation_token)

    def attached(self) -> None:
        self._process = None

    def _opening(self) -> bool:
        return (
            self._process is not None
            and self._process.poll() is None
            and time.monotonic() - self._started < OPENING_SECONDS
        )

    def _start(self, activation_token: str | None) -> None:
        environment = window_environment(
            self._control.window_environment or os.environ,
            self._data_dir,
            activation_token,
        )
        if environment is None:
            self._spawn_task(send_notification(NO_DISPLAY))
            return
        logs = self._data_dir / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        try:
            with (logs / "desktop-stderr.log").open("ab") as errors:
                process = subprocess.Popen(
                    [*(self._command or window_command())],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=errors,
                    start_new_session=True,
                    cwd=self._data_dir,
                    env=environment,
                )
        except OSError:
            logger.exception("Could not start a window")
            return
        logger.info("Started a window, pid %s", process.pid)
        self._process, self._started = process, time.monotonic()
        threading.Thread(target=process.wait, daemon=True).start()

    async def _raise(self, activation_token: str | None) -> None:
        while self._control.windows.count:
            try:
                await self._control.windows.call(
                    RaiseWindow(activation_token=activation_token)
                )
                return
            except WindowClosed:
                continue
            except WindowError as error:
                if not self._control.windows.count:
                    break
                logger.warning("Could not raise the window: %s", error)
                return
        if not self._opening():
            self._start(activation_token)

    def _spawn_task(self, work) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
