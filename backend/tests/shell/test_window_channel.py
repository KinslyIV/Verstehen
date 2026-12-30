import asyncio
import json
import socket

import pytest

from verstehen.desktop.channel import Channel
from verstehen.desktop.messages import TO_WINDOW, Start
from verstehen.desktop.native_host import NativeHost
from verstehen.desktop.window_link import WindowError, WindowLink
from verstehen.jobs.workers.headless import DemoRunResult

TOKEN = "secret-token-" * 6


class Window:
    """Scripted dialogs and demo checks; a demo of `wait` stays open until cancelled."""

    def __init__(self) -> None:
        self.folder: str | None = "/chosen"
        self.files = ["/a.pdf", "/b.md"]
        self.shown: list[str] = []
        self.started = asyncio.Event()
        self.cancelled = False
        self.closing = False

    async def demo_runner(self, html: str, probe: str | None = None) -> DemoRunResult:
        if html == "wait":
            self.started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.cancelled = True
                raise
        if html == "fail":
            raise ValueError("no renderer")
        return DemoRunResult(probed=bool(probe), probe_result={"html": html})

    async def pick_folder(self) -> str | None:
        if self.closing:
            raise asyncio.CancelledError
        return self.folder

    async def pick_files(self) -> list[str]:
        return self.files

    async def open(self) -> str | None:
        return "/note.md"

    async def create(self) -> str | None:
        return None

    async def show_folder(self, path: str) -> None:
        self.shown.append(path)


def connect(window: Window) -> tuple[WindowLink, Channel]:
    """A server-side link answered by `window`, and the window's end of the channel."""
    host = NativeHost(window.demo_runner, window.pick_folder, window.pick_files, window)
    ours, theirs = socket.socketpair()
    work = {}

    def received(message) -> None:
        if message.type == "request":
            work[message.id] = host.submit(message, channel.send)
        elif message.type == "cancel":
            work[message.id].cancel()

    channel = Channel(ours, TO_WINDOW, received, lambda: None)
    return WindowLink(theirs), channel


async def until(condition) -> None:
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.01)


def test_each_request_returns_what_the_window_answered():
    window = Window()
    link, channel = connect(window)

    async def ask() -> None:
        result = await link.demo_runner("<p>é\n</p>", "1")
        assert result == DemoRunResult(probed=True, probe_result={"html": "<p>é\n</p>"})
        assert await link.folder_picker() == "/chosen"
        assert await link.file_picker() == ["/a.pdf", "/b.md"]
        assert await link.note_picker.open() == "/note.md"
        assert await link.note_picker.create() is None
        await link.note_picker.show_folder("/notes")
        assert window.shown == ["/notes"]
        window.folder, window.files = None, []
        assert await link.folder_picker() is None
        assert await link.file_picker() == []

    asyncio.run(ask())
    channel.close()


def test_a_window_failure_reaches_the_caller_with_its_reason():
    link, channel = connect(Window())

    async def ask() -> None:
        with pytest.raises(WindowError, match="no renderer"):
            await link.demo_runner("fail")

    asyncio.run(ask())
    channel.close()


def test_cancelling_in_the_server_cancels_the_work_in_the_window():
    window = Window()
    link, channel = connect(window)

    async def ask() -> None:
        task = asyncio.create_task(link.demo_runner("wait"))
        await until(window.started.is_set)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await until(lambda: window.cancelled)

    asyncio.run(ask())
    channel.close()


def test_a_closing_window_cancels_the_request():
    window = Window()
    window.closing = True
    link, channel = connect(window)

    async def ask() -> None:
        with pytest.raises(asyncio.CancelledError):
            await link.folder_picker()

    asyncio.run(ask())
    channel.close()


def test_a_vanished_window_cancels_waiting_and_later_requests_and_reports_it():
    window = Window()
    host = NativeHost(window.demo_runner, window.pick_folder, window.pick_files, window)
    ours, theirs = socket.socketpair()
    gone: list[bool] = []
    link = WindowLink(theirs, lambda: gone.append(True))

    async def ask() -> None:
        task = asyncio.create_task(link.demo_runner("wait"))
        await asyncio.sleep(0.05)
        ours.close()
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(asyncio.CancelledError):
            await link.folder_picker()
        await until(lambda: gone)

    asyncio.run(ask())
    assert host


def test_the_token_arrives_over_the_channel():
    ours, theirs = socket.socketpair()
    link = WindowLink(theirs)
    channel = Channel(ours, TO_WINDOW, lambda _: None, lambda: None)
    channel.send(Start(token=TOKEN))
    assert link.wait_for_token(5) == TOKEN
    channel.close()


def test_an_invalid_message_closes_the_channel_without_logging_it(caplog):
    ours, theirs = socket.socketpair()
    gone: list[bool] = []
    link = WindowLink(theirs, lambda: gone.append(True))
    ours.sendall(json.dumps({"type": "start", "tokens": TOKEN}).encode() + b"\n")
    assert link.wait_for_token(5) is None
    asyncio.run(until(lambda: gone))
    assert "invalid message" in caplog.text
    assert TOKEN not in caplog.text
    ours.close()
