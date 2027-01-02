"""What the backend asks of a window: its native dialogs and demo checks."""

import asyncio
import logging
import threading
from collections.abc import Awaitable, Callable
from concurrent.futures import Future
from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel
from pydantic_core import to_jsonable_python

from verstehen.local.messages import (
    Call,
    Cancelled,
    CloseWindow,
    CreateNote,
    DemoRun,
    Failure,
    InspectLesson,
    OpenNote,
    PickFiles,
    PickFolder,
    RaiseWindow,
    Request,
    Response,
    ShowFolder,
)

if TYPE_CHECKING:
    from verstehen.jobs.workers.headless import DemoRunner
    from verstehen.terminal.folder_picker import FilePicker, FolderPicker, NotePicker

logger = logging.getLogger(__name__)


class WindowActions(Protocol):
    """The window itself, as the backend's tray acts on it."""

    async def bring_forward(self, activation_token: str | None) -> None: ...
    async def close(self) -> bool: ...


class NativeHost:
    """Answers requests on an event loop thread that lives as long as the window."""

    def __init__(
        self,
        demo_runner: DemoRunner,
        folder_picker: FolderPicker,
        file_picker: FilePicker,
        note_picker: NotePicker,
        window: WindowActions,
        inspect_lesson: Callable[[str, bool], Awaitable[str | None]] | None = None,
    ) -> None:
        self._demo_runner = demo_runner
        self._folder_picker = folder_picker
        self._file_picker = file_picker
        self._note_picker = note_picker
        self._window = window
        self._inspect_lesson = inspect_lesson
        self._loop = asyncio.new_event_loop()
        threading.Thread(target=self._loop.run_forever, daemon=True).start()

    def submit(
        self, request: Request, reply: Callable[[BaseModel], None]
    ) -> Future[None]:
        """Answer `request` through `reply`; cancelling the future cancels the work."""
        return asyncio.run_coroutine_threadsafe(
            self._answer(request, reply), self._loop
        )

    async def _answer(
        self, request: Request, reply: Callable[[BaseModel], None]
    ) -> None:
        try:
            result = await self._run(request.call)
            reply(Response(id=request.id, result=to_jsonable_python(result)))
        except asyncio.CancelledError:
            reply(Cancelled(id=request.id))
            raise
        except Exception as error:
            logger.exception("The window could not answer %s", request.call.method)
            reply(Failure(id=request.id, reason=str(error) or type(error).__name__))

    async def _run(self, call: Call) -> object:
        match call:
            case DemoRun():
                return await self._demo_runner(
                    call.html, call.probe, call.sandboxed, call.screenshot
                )
            case PickFolder():
                return await self._folder_picker()
            case PickFiles():
                return await self._file_picker()
            case OpenNote():
                return await self._note_picker.open()
            case CreateNote():
                return await self._note_picker.create()
            case ShowFolder():
                return await self._note_picker.show_folder(call.path)
            case InspectLesson():
                if self._inspect_lesson:
                    return await self._inspect_lesson(call.session_id, call.screenshot)
                return None
            case RaiseWindow():
                return await self._window.bring_forward(call.activation_token)
            case CloseWindow():
                return await self._window.close()
