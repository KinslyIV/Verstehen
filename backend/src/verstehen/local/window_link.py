"""The backend's side of its windows: their dialogs and demo runner as awaitables."""

import asyncio
import itertools
from collections.abc import Callable
from contextvars import ContextVar

from pydantic import BaseModel, JsonValue, TypeAdapter

from verstehen.jobs.workers.headless import DemoRunResult
from verstehen.local.messages import (
    Call,
    Cancel,
    Cancelled,
    CreateNote,
    DemoRun,
    Failure,
    InspectLesson,
    OpenNote,
    PickFiles,
    PickFolder,
    Request,
    Response,
    ShowFolder,
)

OPTIONAL_PATH: TypeAdapter[str | None] = TypeAdapter(str | None)
PATHS: TypeAdapter[list[str]] = TypeAdapter(list[str])
# The id of the window whose request is being served, if a window made it.
requesting_window: ContextVar[str | None] = ContextVar(
    "requesting_window", default=None
)


class WindowError(RuntimeError):
    """The window could not do what was asked, or no window is open."""


class WindowClosed(WindowError):
    """The window closed before it answered."""


class WindowLink:
    """One attached window and the requests it is answering."""

    def __init__(self, id: str, send: Callable[[BaseModel], None]) -> None:
        self.id = id
        self._send = send
        self._closed = False
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future[JsonValue]] = {}

    async def call(self, call: Call) -> JsonValue:
        """Ask the window; cancelling the wait cancels the work there."""
        request_id = next(self._ids)
        future: asyncio.Future[JsonValue] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = future
        try:
            if self._closed:
                raise window_closed()
            self._send(Request(id=request_id, call=call))
            return await future
        except asyncio.CancelledError:
            self._send(Cancel(id=request_id))
            raise
        finally:
            del self._pending[request_id]

    def received(self, message: Response | Failure | Cancelled) -> None:
        """Settle a request; called from the thread that reads the window."""
        if future := self._pending.get(message.id):
            future.get_loop().call_soon_threadsafe(settle, future, message)

    def close(self) -> None:
        self._closed = True
        for future in list(self._pending.values()):
            future.get_loop().call_soon_threadsafe(fail, future, window_closed())


def window_closed() -> WindowClosed:
    return WindowClosed("The Verstehen window closed.")


def fail(future: asyncio.Future[JsonValue], error: Exception) -> None:
    if not future.done():
        future.set_exception(error)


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


class Windows:
    """The attached windows. A call goes to the window that asked, else the newest one."""

    def __init__(self) -> None:
        self._links: dict[str, WindowLink] = {}
        self.note_picker = WindowNotePicker(self)
        # Called from the thread that attaches the window.
        self.on_attach: Callable[[], None] = lambda: None

    @property
    def count(self) -> int:
        return len(self._links)

    def links(self) -> list[WindowLink]:
        return list(self._links.values())

    def attach(self, link: WindowLink) -> None:
        self._links[link.id] = link
        self.on_attach()

    def detach(self, link: WindowLink) -> None:
        self._links.pop(link.id, None)
        link.close()

    async def call(self, call: Call) -> JsonValue:
        links = dict(self._links)
        link = links.get(requesting_window.get() or "") or next(
            reversed(links.values()), None
        )
        if link is None:
            raise WindowError("No Verstehen window is open.")
        return await link.call(call)

    async def demo_runner(
        self,
        html: str,
        probe: str | None = None,
        sandboxed: bool = False,
        screenshot: bool = False,
    ) -> DemoRunResult:
        """Run the demo in a window; if that window closes meanwhile, run it again in another one."""
        call = DemoRun(
            html=html, probe=probe, sandboxed=sandboxed, screenshot=screenshot
        )
        while True:
            try:
                return DemoRunResult.model_validate(await self.call(call))
            except WindowClosed:
                if not self._links:
                    raise

    async def folder_picker(self) -> str | None:
        return OPTIONAL_PATH.validate_python(await self.call(PickFolder()))

    async def file_picker(self) -> list[str]:
        return PATHS.validate_python(await self.call(PickFiles()))

    async def inspect_lesson(self, session_id: str, screenshot: bool) -> str | None:
        link = self._links.get(requesting_window.get() or "")
        if link is None:
            return None
        async with asyncio.timeout(5):
            return OPTIONAL_PATH.validate_python(
                await link.call(
                    InspectLesson(session_id=session_id, screenshot=screenshot)
                )
            )


class WindowNotePicker:
    """The `NotePicker` the app sees; each call opens a native dialog in a window."""

    def __init__(self, windows: Windows) -> None:
        self._windows = windows

    async def open(self) -> str | None:
        return OPTIONAL_PATH.validate_python(await self._windows.call(OpenNote()))

    async def create(self) -> str | None:
        return OPTIONAL_PATH.validate_python(await self._windows.call(CreateNote()))

    async def show_folder(self, path: str) -> None:
        await self._windows.call(ShowFolder(path=path))
