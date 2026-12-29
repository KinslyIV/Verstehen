"""The backend child: `backend CHANNEL_FD LISTENER_FD`, both inherited from the shell."""

import asyncio
import logging
import os
import socket
import sys
import threading

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from verstehen.cli import VerstehenServer, configure_logging, uvicorn_config
from verstehen.config import Settings, load_settings
from verstehen.desktop.launch import STOP_TIMEOUT_SECONDS, spa_directory
from verstehen.desktop.split.link import ShellError, ShellLink

logger = logging.getLogger(__name__)


async def shell_failure(_request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"error": str(error)}, status_code=503)


class ShellBackendServer(VerstehenServer):
    """Tells the shell once it is listening."""

    def __init__(self, link: ShellLink, settings: Settings) -> None:
        config = uvicorn_config(
            settings,
            link.demo_runner,
            link.folder_picker,
            link.file_picker,
            link.note_picker,
        )
        app = config.app
        assert isinstance(app, FastAPI)
        app.add_exception_handler(ShellError, shell_failure)
        super().__init__(config)
        self._link = link

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            self._link.ready()


def take_socket(fd: str) -> socket.socket:
    """Adopt an inherited socket and keep it from every process this one starts."""
    inherited = socket.socket(fileno=int(fd))
    inherited.set_inheritable(False)
    return inherited


def exit_unless_stopped_in_time() -> None:
    """Leave no orphan when the shell is gone, even if shutting down hangs."""
    watchdog = threading.Timer(STOP_TIMEOUT_SECONDS, os._exit, [1])
    watchdog.daemon = True
    watchdog.start()


def leave_at_once() -> None:
    """Told to stop while still starting: nothing is open yet, so importing on is wasted."""
    os._exit(0)


async def serve(
    server: ShellBackendServer, listener: socket.socket, link: ShellLink
) -> None:
    link.attach(lambda: setattr(server, "should_exit", True))
    await server.serve(sockets=[listener])


def run(link: ShellLink, listener: socket.socket, token: str) -> str | None:
    """Serve until told to stop; the result says why the server never started."""
    try:
        settings = load_settings(
            host="127.0.0.1",
            port=listener.getsockname()[1],
            desktop_token=token,
            spa_dir=spa_directory(),
        )
        configure_logging(settings)
        logger.info(
            "Starting mode=desktop-split data_dir=%s port=%s",
            settings.data_dir,
            settings.port,
        )
        server = ShellBackendServer(link, settings)
        if link.stop_requested.is_set():
            return None
        asyncio.run(serve(server, listener, link))
    except (Exception, SystemExit) as error:
        logger.exception("The API server failed")
        return str(error) or type(error).__name__
    if not server.started and not link.stop_requested.is_set():
        return "the server stopped before it was ready"
    return None


def main(argv: list[str] | None = None) -> int:
    os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
    channel_fd, listener_fd = argv if argv is not None else sys.argv[1:]
    channel, listener = take_socket(channel_fd), take_socket(listener_fd)
    link = ShellLink(channel, exit_unless_stopped_in_time, leave_at_once)
    token = link.wait_for_token()
    if token is None:
        return 1
    failure = run(link, listener, token)
    if failure is not None:
        link.start_failed(failure)
    link.close()
    logging.shutdown()
    return 0 if failure is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
