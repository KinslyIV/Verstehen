import asyncio
import json
import socket
from collections.abc import Callable

import pytest

from verstehen.desktop.native_host import NativeHost
from verstehen.jobs.workers.headless import DemoRunResult
from verstehen.local.channel import Channel
from verstehen.local.messages import FROM_BACKEND, TO_BACKEND
from verstehen.local.window_link import (
    WindowError,
    WindowLink,
    Windows,
    requesting_window,
)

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
        self.answers_wait = False
        self.inspections: list[tuple[str, bool]] = []
        # The window's answers to the tray: what raised it, and what a close does.
        self.raised: list[str | None] = []
        self.keeps_open = False
        self.on_close: Callable[[], None] = lambda: None

    async def bring_forward(self, activation_token: str | None) -> None:
        self.raised.append(activation_token)

    async def close(self) -> bool:
        if not self.keeps_open:
            self.on_close()
        return not self.keeps_open

    async def demo_runner(
        self,
        html: str,
        probe: str | None = None,
        sandboxed: bool = False,
        screenshot: bool = False,
    ) -> DemoRunResult:
        if html == "wait":
            self.started.set()
            if self.answers_wait:
                return DemoRunResult(probe_result={"html": html})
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

    async def inspect_lesson(self, session_id: str, screenshot: bool) -> str:
        self.inspections.append((session_id, screenshot))
        return "lesson view"


def connect(window: Window, windows: Windows, name: str = "one") -> Channel:
    """Attach `window` to the backend's `windows`; returns the window's end of the channel."""
    host = NativeHost(
        window.demo_runner,
        window.pick_folder,
        window.pick_files,
        window,
        window,
        window.inspect_lesson,
    )
    ours, theirs = socket.socketpair()
    work = {}

    def received(message) -> None:
        if message.type == "request":
            work[message.id] = host.submit(message, channel.send)
        elif message.type == "cancel":
            work[message.id].cancel()

    channel = Channel(ours, FROM_BACKEND, received, lambda: None)

    def answered(message) -> None:
        link.received(message)

    server = Channel(theirs, TO_BACKEND, answered, lambda: windows.detach(link))
    link = WindowLink(name, server.send)
    windows.attach(link)
    channel.start()
    server.start()
    return channel


async def until(condition) -> None:
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.01)


def test_each_request_returns_what_the_window_answered():
    window, windows = Window(), Windows()
    channel = connect(window, windows)

    async def ask() -> None:
        result = await windows.demo_runner("<p>é\n</p>", "1")
        assert result == DemoRunResult(probed=True, probe_result={"html": "<p>é\n</p>"})
        assert await windows.folder_picker() == "/chosen"
        assert await windows.file_picker() == ["/a.pdf", "/b.md"]
        assert await windows.note_picker.open() == "/note.md"
        assert await windows.note_picker.create() is None
        await windows.note_picker.show_folder("/notes")
        assert window.shown == ["/notes"]
        window.folder, window.files = None, []
        assert await windows.folder_picker() is None
        assert await windows.file_picker() == []

    asyncio.run(ask())
    channel.close()


def test_a_call_goes_to_the_window_that_asked_and_else_to_the_newest():
    first, second, windows = Window(), Window(), Windows()
    first.folder, second.folder = "/first", "/second"
    channels = [connect(first, windows, "a"), connect(second, windows, "b")]

    async def ask() -> None:
        assert await windows.folder_picker() == "/second"
        requesting_window.set("a")
        assert await windows.folder_picker() == "/first"
        requesting_window.set("gone")
        assert await windows.folder_picker() == "/second"

    asyncio.run(ask())
    for channel in channels:
        channel.close()


def test_a_window_failure_reaches_the_caller_with_its_reason():
    windows = Windows()
    channel = connect(Window(), windows)

    async def ask() -> None:
        with pytest.raises(WindowError, match="no renderer"):
            await windows.demo_runner("fail")

    asyncio.run(ask())
    channel.close()


def test_lesson_capture_only_uses_the_requesting_window():
    first, second, windows = Window(), Window(), Windows()
    channels = [connect(first, windows, "a"), connect(second, windows, "b")]

    async def ask() -> None:
        assert await windows.inspect_lesson("lesson", True) is None
        token = requesting_window.set("a")
        try:
            assert await windows.inspect_lesson("lesson", True) == "lesson view"
            assert first.inspections == [("lesson", True)]
            assert second.inspections == []
        finally:
            requesting_window.reset(token)

    try:
        asyncio.run(ask())
    finally:
        for channel in channels:
            channel.close()


def test_cancelling_in_the_backend_cancels_the_work_in_the_window():
    window, windows = Window(), Windows()
    channel = connect(window, windows)

    async def ask() -> None:
        task = asyncio.create_task(windows.demo_runner("wait"))
        await until(window.started.is_set)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await until(lambda: window.cancelled)

    asyncio.run(ask())
    channel.close()


def test_a_closing_window_cancels_the_request():
    window, windows = Window(), Windows()
    window.closing = True
    channel = connect(window, windows)

    async def ask() -> None:
        with pytest.raises(asyncio.CancelledError):
            await windows.folder_picker()

    asyncio.run(ask())
    channel.close()


def test_a_vanished_window_fails_what_it_was_asked_and_nothing_hangs_afterwards():
    window, windows = Window(), Windows()
    channel = connect(window, windows)

    async def ask() -> None:
        task = asyncio.create_task(windows.demo_runner("wait"))
        await until(window.started.is_set)
        channel.close()
        with pytest.raises(WindowError, match="window closed"):
            await task
        await until(lambda: not windows.count)
        with pytest.raises(WindowError, match="No Verstehen window is open"):
            await windows.folder_picker()

    asyncio.run(ask())


def test_a_demo_run_interrupted_by_its_window_closing_runs_again_in_a_remaining_window():
    older, newer, windows = Window(), Window(), Windows()
    older.answers_wait = True
    channels = [connect(older, windows, "a"), connect(newer, windows, "b")]

    async def ask() -> None:
        task = asyncio.create_task(windows.demo_runner("wait"))
        await until(newer.started.is_set)
        channels[1].close()
        result = await task
        assert result.probe_result == {"html": "wait"}
        assert older.started.is_set() and windows.count == 1

    asyncio.run(ask())
    channels[0].close()


def test_an_invalid_message_closes_the_channel_without_logging_it(caplog):
    ours, theirs = socket.socketpair()
    gone: list[bool] = []
    server = Channel(theirs, TO_BACKEND, lambda _: None, lambda: gone.append(True))
    server.start()
    ours.sendall(json.dumps({"type": "hello", "tokens": TOKEN}).encode() + b"\n")
    asyncio.run(until(lambda: gone))
    assert "invalid message" in caplog.text
    assert TOKEN not in caplog.text
    ours.close()
