"""The server's side of the channel: the window's dialogs and demo runner as awaitables."""

import asyncio
import itertools
import socket
import threading
from collections.abc import Callable

from pydantic import JsonValue, TypeAdapter

from verstehen.desktop.channel import Channel
from verstehen.desktop.messages import (
    TO_SERVER,
    Call,
    Cancel,
    Cancelled,
    CreateNote,
    DemoRun,
    Failure,
    OpenNote,
    PickFiles,
    PickFolder,
    Ready,
    Request,
    Response,
    ShowFolder,
    Start,
    StartFailed,
    ToServer,
)
from verstehen.jobs.workers.headless import DemoRunResult

OPTIONAL_PATH: TypeAdapter[str | None] = TypeAdapter(str | None)
PATHS: TypeAdapter[list[str]] = TypeAdapter(list[str])


class WindowError(RuntimeError):
    """The window could not do what was asked."""


class WindowLink:
    """Owns the channel in the server process: the start token and the requests to the window."""

    def __init__(
        self, sock: socket.socket, on_window_gone: Callable[[], None] = lambda: None
    ) -> None:
        self._on_window_gone = on_window_gone
        self._started = threading.Event()
        self._token: str | None = None
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future[JsonValue]] = {}
        self.note_picker = WindowNotePicker(self)
        self._channel = Channel(sock, TO_SERVER, self._received, self._closed)

    def wait_for_token(self, timeout: float | None = None) -> str | None:
        """The token from the window's first message, or None if the window went away."""
        self._started.wait(timeout)
        return self._token

    def ready(self) -> None:
        self._channel.send(Ready())

    def start_failed(self, reason: str) -> None:
        self._channel.send(StartFailed(reason=reason))

    async def call(self, call: Call) -> JsonValue:
        """Ask the window; cancelling the wait cancels the work there."""
        request_id = next(self._ids)
        future: asyncio.Future[JsonValue] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            if self._channel.closed.is_set():
                raise asyncio.CancelledError
            self._channel.send(Request(id=request_id, call=call))
            return await future
        except asyncio.CancelledError:
            self._channel.send(Cancel(id=request_id))
            raise
        finally:
            del self._pending[request_id]

    async def demo_runner(self, html: str, probe: str | None = None) -> DemoRunResult:
        return DemoRunResult.model_validate(
            await self.call(DemoRun(html=html, probe=probe))
        )

    async def folder_picker(self) -> str | None:
        return OPTIONAL_PATH.validate_python(await self.call(PickFolder()))

    async def file_picker(self) -> list[str]:
        return PATHS.validate_python(await self.call(PickFiles()))

    def _received(self, message: ToServer) -> None:
        if isinstance(message, Start):
            self._token = message.token
            self._started.set()
        elif future := self._pending.get(message.id):
            future.get_loop().call_soon_threadsafe(settle, future, message)

    def _closed(self) -> None:
        """The channel is gone, which happens only when the window is."""
        self._started.set()
        self._on_window_gone()
        for future in list(self._pending.values()):
            future.get_loop().call_soon_threadsafe(future.cancel)


def settle(
    future: asyncio.Future[JsonValue], message: Response | Failure | Cancelled
) -> None:
    if future.done():
        return
    match message:
        case Response():
            future.set_result(message.result)
        case Failure():
            future.set_exception(WindowError(message.reason))
        case Cancelled():
            future.cancel()


class WindowNotePicker:
    """The `NotePicker` the app sees; each call opens a native dialog in the window."""

    def __init__(self, link: WindowLink) -> None:
        self._link = link

    async def open(self) -> str | None:
        return OPTIONAL_PATH.validate_python(await self._link.call(OpenNote()))

    async def create(self) -> str | None:
        return OPTIONAL_PATH.validate_python(await self._link.call(CreateNote()))

    async def show_folder(self, path: str) -> None:
        await self._link.call(ShowFolder(path=path))
