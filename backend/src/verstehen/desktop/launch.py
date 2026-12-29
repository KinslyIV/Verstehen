"""What any desktop shell needs to start the server, without importing the server itself."""

import os
import socket
from pathlib import Path
from typing import Protocol

from verstehen.listener import bind_listener

PREFERRED_PORT: int = 28420
START_TIMEOUT_SECONDS = 30
STOP_TIMEOUT_SECONDS = 10
REPOSITORY_SPA_DIR = Path(__file__).resolve().parents[4] / "app" / "build"


class ServerStartupError(Exception):
    """The API server did not become healthy; the message says why."""


class AppServer(Protocol):
    """The server behind a desktop window; `stop` is final."""

    token: str
    port: int

    def start(self) -> None: ...

    def wait_until_healthy(self, timeout: float = START_TIMEOUT_SECONDS) -> None: ...

    def stop(self) -> None: ...


def spa_directory() -> Path:
    """The built app: VERSTEHEN_SPA_DIR, else the repository's app/build."""
    return Path(os.environ.get("VERSTEHEN_SPA_DIR", REPOSITORY_SPA_DIR))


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
