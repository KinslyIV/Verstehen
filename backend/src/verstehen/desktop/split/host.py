"""The shell's side of the channel; any toolkit can use it with its own dialogs and demo runner."""

import asyncio
import logging
import socket
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

from pydantic_core import to_jsonable_python

from verstehen.desktop.split.channel import Channel
from verstehen.desktop.split.messages import (
    TO_SHELL,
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
    ToShell,
)

if TYPE_CHECKING:
    from verstehen.jobs.workers.headless import DemoRunner
    from verstehen.terminal.folder_picker import FilePicker, FolderPicker, NotePicker

logger = logging.getLogger(__name__)


class ShellHost:
    """Answers backend requests on an event loop thread that lives as long as the shell."""

    def __init__(
        self,
        demo_runner: DemoRunner,
        folder_picker: FolderPicker,
        file_picker: FilePicker,
        note_picker: NotePicker,
    ) -> None:
        self._demo_runner = demo_runner
        self._folder_picker = folder_picker
        self._file_picker = file_picker
        self._note_picker = note_picker
        self.serving = True
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()

    def connect(
        self, sock: socket.socket, on_close: Callable[[], None] = lambda: None
    ) -> "BackendConnection":
        return BackendConnection(self, sock, on_close)

    def stop_serving(self) -> None:
        """Answer every later request as cancelled; the window is closing."""
        self.serving = False

    async def run(self, call: Call) -> object:
        match call:
            case DemoRun():
                return await self._demo_runner(call.html, call.probe)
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


class BackendConnection:
    """One backend child: its readiness, and its requests as tasks on the host's loop."""

    def __init__(
        self, host: ShellHost, sock: socket.socket, on_close: Callable[[], None]
    ) -> None:
        self._host = host
        self._on_close = on_close
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self.settled = threading.Event()
        self.ready = False
        self.failure: str | None = None
        self._channel = Channel(sock, TO_SHELL, self._received, self._closed)
        self._channel.start()

    def start(self, token: str) -> None:
        self._channel.send(Start(token=token))

    def shut_down(self) -> None:
        self._channel.send(Shutdown())

    def wait_closed(self, timeout: float) -> None:
        self._channel.closed.wait(timeout)

    def close(self) -> None:
        self._channel.close()

    def _received(self, message: ToShell) -> None:
        match message:
            case Ready():
                self.ready = True
                self.settled.set()
            case StartFailed():
                self.failure = message.reason
                self.settled.set()
            case _:
                self._host.loop.call_soon_threadsafe(self._handle, message)

    def _closed(self) -> None:
        self.settled.set()
        self._host.loop.call_soon_threadsafe(self._cancel_all)
        self._on_close()

    def _handle(self, message: Request | Cancel) -> None:
        match message:
            case Request():
                if not self._host.serving:
                    self._channel.send(Cancelled(id=message.id))
                    return
                task = self._host.loop.create_task(self._answer(message))
                self._tasks[message.id] = task
                task.add_done_callback(lambda _: self._tasks.pop(message.id, None))
            case Cancel():
                if task := self._tasks.get(message.id):
                    task.cancel()

    def _cancel_all(self) -> None:
        for task in self._tasks.values():
            task.cancel()

    async def _answer(self, request: Request) -> None:
        try:
            result = await self._host.run(request.call)
            self._channel.send(
                Response(id=request.id, result=to_jsonable_python(result))
            )
        except asyncio.CancelledError:
            self._channel.send(Cancelled(id=request.id))
            raise
        except Exception as error:
            logger.exception("The shell could not answer %s", request.call.method)
            self._channel.send(
                Failure(id=request.id, reason=str(error) or type(error).__name__)
            )
