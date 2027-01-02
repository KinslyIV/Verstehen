"""The backend process: one per data directory, shared by windows and external clients."""

import asyncio
import gc
import importlib
import logging
import os
import signal
import socket
import threading
from collections.abc import Awaitable, Callable
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from verstehen.config import load_settings
from verstehen.listener import bind_listener
from verstehen.local import ALREADY_RUNNING_EXIT_CODE, STOP_TIMEOUT_SECONDS
from verstehen.local.background import Background
from verstehen.local.control import Control, Peer, strip_session_markers
from verstehen.local.endpoint import (
    Advertisement,
    advertise,
    build_id,
    claim,
    read_advertisement,
    shared_data_dir,
    socket_path,
)
from verstehen.local.lifetime import (
    Activity,
    ActivityMiddleware,
    is_needed,
    wait_until_idle,
)
from verstehen.local.messages import Kept, QuitRefused
from verstehen.local.quitting import QUIT_CANCELLED
from verstehen.local.window_link import WindowError, Windows
from verstehen.logs import configure_logging
from verstehen.serving import VerstehenServer, uvicorn_config

PREFERRED_PORT = 28420
REPOSITORY_SPA_DIR = Path(__file__).resolve().parents[4] / "app" / "build"
logger = logging.getLogger(__name__)


def spa_directory() -> Path:
    """The built app: VERSTEHEN_SPA_DIR, else the repository's app/build."""
    return Path(os.environ.get("VERSTEHEN_SPA_DIR", REPOSITORY_SPA_DIR))


async def answer_quit_request(
    send: Callable[[QuitRefused], None],
    task: asyncio.Task[str | None],
    exiting: Callable[[], bool],
) -> None:
    try:
        refusal = await task
    except asyncio.CancelledError:
        if not task.cancelled():
            raise
        if not exiting():
            send(QuitRefused(reason=QUIT_CANCELLED))
        return
    if refusal:
        send(QuitRefused(reason=refusal))


def _listen_on(port: int) -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        bind_listener(listener, "127.0.0.1", port)
        listener.listen()
    except OSError:
        listener.close()
        raise
    return listener


def bind_loopback_listener(previous: int) -> socket.socket:
    """The preferred port, so the page origin and what it stored stay, else the last one used,
    so a reloading window finds its page again, else any free port."""
    preferred = int(os.environ.get("VERSTEHEN_DESKTOP_PORT", PREFERRED_PORT))
    if not 0 <= preferred <= 65535:
        raise ValueError("VERSTEHEN_DESKTOP_PORT must be between 0 and 65535")
    for port in dict.fromkeys(port for port in (preferred, previous) if port):
        try:
            return _listen_on(port)
        except OSError:
            continue
    return _listen_on(0)


class LocalServer(VerstehenServer):
    """Runs `on_ready` once listening and `on_stopping` first when shutting down, after it
    stops listening for clients."""

    def __init__(
        self,
        config: uvicorn.Config,
        control: Control,
        on_ready: Callable[[], Awaitable[None]],
        on_stopping: Callable[[], Awaitable[None]],
    ) -> None:
        super().__init__(config)
        self._control = control
        self._on_ready = on_ready
        self._on_stopping = on_stopping

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            await self._on_ready()

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        self._control.stop_listening()
        # The backend must release the data directory even if shutting down hangs.
        watchdog = threading.Timer(STOP_TIMEOUT_SECONDS, os._exit, [1])
        watchdog.daemon = True
        watchdog.start()
        await self._on_stopping()
        await super().shutdown(sockets=sockets)


def check_demos_when_a_window_attaches(
    windows: Windows,
    app: FastAPI,
    loop: asyncio.AbstractEventLoop,
    attached: Callable[[], None] = lambda: None,
) -> None:
    """A window is the engine that checks Code demos saved while none was open.
    A window that attaches before the app has started is covered by the check at startup.
    """

    def start() -> None:
        attached()
        if service := getattr(app.state, "code_demo_service", None):
            service.start_pending_checks()

    def on_attach() -> None:
        loop.call_soon_threadsafe(start)

    windows.on_attach = on_attach


async def window_failure(_request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"error": str(error)}, status_code=503)


async def serve(control: Control, lock: int, previous_port: int) -> None:
    """Run the app until SIGTERM, a quit, a newer build, or (unless kept) it has been idle."""
    windows, activity = control.windows, Activity()
    listener = bind_loopback_listener(previous_port)
    port = listener.getsockname()[1]
    settings = load_settings(
        host="127.0.0.1",
        port=port,
        desktop_token=control.window_token,
        client_token=control.client_token,
        spa_dir=spa_directory(),
    )
    logger.info("Starting mode=desktop data_dir=%s port=%s", settings.data_dir, port)
    config = uvicorn_config(
        settings,
        windows.demo_runner,
        windows.folder_picker,
        windows.file_picker,
        windows.note_picker,
    )
    app = config.app
    assert isinstance(app, FastAPI)
    fastapi: FastAPI = app
    fastapi.state.touch_activity = activity.touch
    fastapi.state.window_count = lambda: windows.count
    fastapi.state.inspect_lesson = windows.inspect_lesson
    app.add_exception_handler(WindowError, window_failure)
    app.add_middleware(ActivityMiddleware, activity=activity)
    loop = asyncio.get_running_loop()

    def stop() -> None:
        server.should_exit = True

    background = Background(control, activity, fastapi, settings.data_dir, stop)
    fastapi.state.background = background
    check_demos_when_a_window_attaches(windows, app, loop, background.window_attached)
    closing: set[asyncio.Task] = set()
    idle: asyncio.Task[None] | None = None

    def keep(task: asyncio.Task) -> None:
        closing.add(task)
        task.add_done_callback(closing.discard)

    def last_window_gone() -> None:
        keep(loop.create_task(app.state.terminal_service.close_open()))
        background.last_window_gone()

    async def stop_when_idle() -> None:
        await wait_until_idle(
            control,
            activity,
            app.state.busy,
            settings.idle_seconds,
            background.wait_while_kept,
        )
        logger.info("Idle for %g seconds; stopping", settings.idle_seconds)
        server.should_exit = True

    def quit_requested(peer: Peer, force: bool) -> None:
        task = background.start_quit("now" if force else "if-finished")
        keep(
            loop.create_task(
                answer_quit_request(peer.channel.send, task, lambda: server.should_exit)
            )
        )

    def stop_if_unneeded(peer: Peer) -> None:
        if is_needed(activity, app.state.busy) or not control.stop_if_no_window(peer):
            peer.channel.send(Kept())
        else:
            logger.info("Stopping for a backend from another build")
            stop()

    async def ready() -> None:
        nonlocal idle
        control.on_last_window_gone = lambda: loop.call_soon_threadsafe(
            last_window_gone
        )
        control.on_stop_request = lambda peer: loop.call_soon_threadsafe(
            stop_if_unneeded, peer
        )
        control.on_quit_request = lambda peer, force: loop.call_soon_threadsafe(
            quit_requested, peer, force
        )
        await background.load()
        advertise(
            lock, Advertisement(pid=os.getpid(), socket=str(control.path), port=port)
        )
        activity.touch()
        control.ready(port)
        idle = loop.create_task(stop_when_idle())

    control.on_activity = activity.touch
    server = LocalServer(config, control, ready, background.close)
    # Until here SIGTERM ends the process at once; uvicorn restores and repeats it after serving.
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop())
    await server.serve(sockets=[listener])
    if idle:
        idle.cancel()
    # A quit that stopped the server has finished; one still waiting is given up.
    background.cancel_quit()
    await asyncio.gather(*closing, return_exceptions=True)
    if not server.started and not server.should_exit:
        raise RuntimeError("the server stopped before it was ready")


def load_app() -> None:
    """Import the app with the collector paused: loading modules makes little garbage."""
    gc.disable()
    try:
        importlib.import_module("verstehen.app")
    finally:
        gc.enable()


def main() -> int:
    data_dir = shared_data_dir()
    lock = claim(data_dir)
    if lock is None:
        return ALREADY_RUNNING_EXIT_CODE
    os.environ["VERSTEHEN_DATA_DIR"] = str(data_dir)
    os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
    strip_session_markers()
    configure_logging(data_dir)
    previous = read_advertisement(data_dir)
    previous_port = previous.port if previous else 0
    control = Control(socket_path(data_dir), Windows(), build_id())
    control.listen()
    advertise(
        lock,
        Advertisement(pid=os.getpid(), socket=str(control.path), port=previous_port),
    )
    try:
        load_app()
        asyncio.run(serve(control, lock, previous_port))
    except (Exception, SystemExit) as error:
        logger.exception("The API server failed")
        reason = str(error) if isinstance(error, Exception) else ""
        control.start_failed(reason or "the server stopped before it was ready")
        return 1
    finally:
        control.stop_listening()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
