"""The backend's side of the channel: the shell's dialogs and demo runner as awaitables."""

import asyncio
import itertools
import socket
import threading
from collections.abc import Callable

from pydantic import JsonValue, TypeAdapter

from verstehen.desktop.split.channel import Channel
from verstehen.desktop.split.messages import (
    TO_BACKEND,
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
    Shutdown,
    Start,
    StartFailed,
    ToBackend,
)
from verstehen.jobs.workers.headless import (
    LOAD_TIMEOUT_SECONDS,
    SETTLE_SECONDS,
    DemoRunResult,
)

# Above the runner's own limits: it waits for the load, settles, then waits for the probe.
DEMO_TIMEOUT_SECONDS = 2 * LOAD_TIMEOUT_SECONDS + SETTLE_SECONDS + 30
SHOW_FOLDER_TIMEOUT_SECONDS = 10

OPTIONAL_PATH: TypeAdapter[str | None] = TypeAdapter(str | None)
PATHS: TypeAdapter[list[str]] = TypeAdapter(list[str])


class ShellError(RuntimeError):
    """The shell could not do what was asked."""


class ShellLink:
    """Owns the channel in the backend: the start token, requests, and the order to stop."""

    def __init__(
        self,
        sock: socket.socket,
        on_shell_gone: Callable[[], None] = lambda: None,
        on_stop_before_serving: Callable[[], None] = lambda: None,
    ) -> None:
        self._on_shell_gone = on_shell_gone
        self._on_stop_before_serving = on_stop_before_serving
        self._closing = False
        self.stop_requested = threading.Event()
        self._started = threading.Event()
        self._token: str | None = None
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: Callable[[], None] | None = None
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future[JsonValue]] = {}
        self.note_picker = ShellNotePicker(self)
        self._channel = Channel(sock, TO_BACKEND, self._received, self._closed)
        self._channel.start()

    def wait_for_token(self, timeout: float | None = None) -> str | None:
        """The token from the shell's first message, or None if the shell went away."""
        self._started.wait(timeout)
        return self._token

    def attach(self, stop: Callable[[], None]) -> None:
        """Run `stop` on the running loop when the shell asks or disappears, even before now."""
        with self._lock:
            self._loop = asyncio.get_running_loop()
            self._stop = stop
        if self.stop_requested.is_set():
            stop()

    def ready(self) -> None:
        self._channel.send(Ready())

    def start_failed(self, reason: str) -> None:
        self._channel.send(StartFailed(reason=reason))

    def close(self) -> None:
        """Hang up ourselves, which is no order to stop."""
        self._closing = True
        self._channel.close()

    def _received(self, message: ToBackend) -> None:
        match message:
            case Start():
                self._token = message.token
                self._started.set()
            case Shutdown():
                self._request_stop()
            case _:
                if future := self._pending.get(message.id):
                    future.get_loop().call_soon_threadsafe(settle, future, message)

    def _closed(self) -> None:
        """The channel is gone, normally because the shell is."""
        self._started.set()
        if self._closing:
            return
        self._on_shell_gone()
        self._request_stop()
        for future in list(self._pending.values()):
            future.get_loop().call_soon_threadsafe(future.cancel)

    def _request_stop(self) -> None:
        self.stop_requested.set()
        with self._lock:
            loop, stop = self._loop, self._stop
            if stop is None:
                self._on_stop_before_serving()
        if loop is not None and stop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(stop)

    async def _call(self, call: Call, timeout: float | None = None) -> JsonValue:
        request_id = next(self._ids)
        future: asyncio.Future[JsonValue] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            if self._channel.closed.is_set():
                raise asyncio.CancelledError
            self._channel.send(Request(id=request_id, call=call))
            async with asyncio.timeout(timeout):
                return await future
        except asyncio.CancelledError, TimeoutError:
            self._channel.send(Cancel(id=request_id))
            raise
        finally:
            del self._pending[request_id]

    async def demo_runner(self, html: str, probe: str | None = None) -> DemoRunResult:
        result = await self._call(DemoRun(html=html, probe=probe), DEMO_TIMEOUT_SECONDS)
        return DemoRunResult.model_validate(result)

    async def folder_picker(self) -> str | None:
        return OPTIONAL_PATH.validate_python(await self._call(PickFolder()))

    async def file_picker(self) -> list[str]:
        return PATHS.validate_python(await self._call(PickFiles()))


def settle(
    future: asyncio.Future[JsonValue], message: Response | Failure | Cancelled
) -> None:
    if future.done():
        return
    match message:
        case Response():
            future.set_result(message.result)
        case Failure():
            future.set_exception(ShellError(message.reason))
        case Cancelled():
            future.cancel()


class ShellNotePicker:
    """The `NotePicker` the app sees; each call opens a native dialog in the shell."""

    def __init__(self, link: ShellLink) -> None:
        self._link = link

    async def open(self) -> str | None:
        return OPTIONAL_PATH.validate_python(await self._link._call(OpenNote()))

    async def create(self) -> str | None:
        return OPTIONAL_PATH.validate_python(await self._link._call(CreateNote()))

    async def show_folder(self, path: str) -> None:
        await self._link._call(ShowFolder(path=path), SHOW_FOLDER_TIMEOUT_SECONDS)
