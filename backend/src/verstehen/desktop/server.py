"""The desktop's server process: `server CHANNEL_FD LISTENER_FD`, both inherited from the window."""

import asyncio
import logging
import os
import signal
import socket
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from verstehen.config import load_settings
from verstehen.desktop import STOP_TIMEOUT_SECONDS
from verstehen.desktop.window_link import WindowError, WindowLink
from verstehen.logs import configure_logging
from verstehen.serving import VerstehenServer, uvicorn_config

REPOSITORY_SPA_DIR = Path(__file__).resolve().parents[4] / "app" / "build"
logger = logging.getLogger(__name__)


def spa_directory() -> Path:
    """The built app: VERSTEHEN_SPA_DIR, else the repository's app/build."""
    return Path(os.environ.get("VERSTEHEN_SPA_DIR", REPOSITORY_SPA_DIR))


class WindowServer(VerstehenServer):
    """Tells the window once it is listening."""

    def __init__(self, config: uvicorn.Config, on_ready: Callable[[], None]) -> None:
        super().__init__(config)
        self._on_ready = on_ready

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            self._on_ready()


async def window_failure(_request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"error": str(error)}, status_code=503)


def take_socket(fd: str) -> socket.socket:
    """Adopt an inherited socket and keep it from every process this one starts."""
    inherited = socket.socket(fileno=int(fd))
    inherited.set_inheritable(False)
    return inherited


def stop_this_process() -> None:
    """The window is gone: stop as for SIGTERM, and leave even if shutting down hangs."""
    watchdog = threading.Timer(STOP_TIMEOUT_SECONDS, os._exit, [1])
    watchdog.daemon = True
    watchdog.start()
    os.kill(os.getpid(), signal.SIGTERM)


def serve(link: WindowLink, listener: socket.socket, token: str) -> None:
    """Run the app on the window's listener until SIGTERM."""
    settings = load_settings(
        host="127.0.0.1",
        port=listener.getsockname()[1],
        desktop_token=token,
        spa_dir=spa_directory(),
    )
    configure_logging(settings.data_dir)
    logger.info(
        "Starting mode=desktop data_dir=%s port=%s", settings.data_dir, settings.port
    )
    config = uvicorn_config(
        settings,
        link.demo_runner,
        link.folder_picker,
        link.file_picker,
        link.note_picker,
    )
    assert isinstance(config.app, FastAPI)
    config.app.add_exception_handler(WindowError, window_failure)
    server = WindowServer(config, link.ready)
    # Until here SIGTERM ends the process at once; uvicorn restores and repeats it after serving.
    signal.signal(signal.SIGTERM, lambda *_: setattr(server, "should_exit", True))
    asyncio.run(server.serve(sockets=[listener]))
    if not server.started and not server.should_exit:
        raise RuntimeError("the server stopped before it was ready")


def main(argv: list[str] | None = None) -> int:
    channel_fd, listener_fd = argv if argv is not None else sys.argv[1:]
    channel, listener = take_socket(channel_fd), take_socket(listener_fd)
    link = WindowLink(channel, stop_this_process)
    token = link.wait_for_token()
    if token is None:
        return 1
    try:
        serve(link, listener, token)
    except (Exception, SystemExit) as error:
        logger.exception("The API server failed")
        reason = str(error) if isinstance(error, Exception) else ""
        link.start_failed(reason or "the server stopped before it was ready")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
