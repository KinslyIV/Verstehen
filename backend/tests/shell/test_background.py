"""The switch, the menu and quitting, against scripted windows and a private session bus."""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI

from backend.tests.shell.test_window_channel import Window, connect
from backend.tests.shell.tray_support import (
    TrayHost,
    needs_dbus,
    session_bus,  # noqa: F401
    until,
)
from verstehen.local import quitting
from verstehen.local.background import Background
from verstehen.local.control import Control
from verstehen.local.lifetime import Activity
from verstehen.local.messages import QuitRefused
from verstehen.local.server import answer_quit_request
from verstehen.local.window_link import Windows


@pytest.fixture(autouse=True)
def closed_sockets() -> Iterator[None]:
    yield
    for control in CONTROLS:
        control.stop_listening()
    CONTROLS.clear()


CONTROLS: list[Control] = []


class Store:
    def __init__(self, on: bool = False) -> None:
        self.on = on

    async def read_keep_running(self) -> bool:
        return self.on

    async def set_keep_running(self, on: bool) -> None:
        self.on = on


class Backend:
    """A `Background` over a scripted app: `work` is what is unfinished."""

    def __init__(self, tmp_path: Path, *, on: bool = False) -> None:
        self.work: list[str] = []
        self.stopped = 0
        self.store = Store(on)
        app = FastAPI()
        app.state.settings_store = self.store
        app.state.unfinished = lambda: list(self.work)
        app.state.busy = lambda: bool(self.work)
        self.control = Control(tmp_path / "control.sock", Windows(), "build")
        CONTROLS.append(self.control)
        self.background = Background(
            self.control, Activity(), app, tmp_path, self._stop
        )

    def _stop(self) -> None:
        self.stopped += 1

    def open_window(self, name: str = "one") -> Window:
        window = Window()
        channel = connect(window, self.control.windows, name)
        window.on_close = channel.close
        return window


def test_quit_is_refused_while_work_is_unfinished(tmp_path: Path):
    async def scenario() -> None:
        backend = Backend(tmp_path)
        window = backend.open_window()
        backend.work = ["a reply"]
        refusal = await backend.background.start_quit("if-finished")
        assert refusal == "Still working: a reply."
        assert backend.control.windows.count == 1 and not backend.stopped
        assert window.raised == []

    asyncio.run(scenario())


def test_quit_closes_every_window_and_then_stops(tmp_path: Path):
    async def scenario() -> None:
        backend = Backend(tmp_path)
        backend.open_window("one")
        backend.open_window("two")
        assert await backend.background.start_quit("if-finished") is None
        assert backend.control.windows.count == 0 and backend.stopped == 1

    asyncio.run(scenario())


def test_a_window_with_a_note_it_cannot_save_stops_even_a_forced_quit(tmp_path: Path):
    async def scenario() -> None:
        backend = Backend(tmp_path)
        backend.open_window().keeps_open = True
        backend.work = ["a reply"]
        assert await backend.background.start_quit("now") == quitting.NOTE_KEPT
        assert backend.control.windows.count == 1 and not backend.stopped

    asyncio.run(scenario())


def test_a_forced_quit_ends_a_window_that_never_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(quitting, "CLOSE_SECONDS", 0.2)

    async def scenario() -> None:
        backend = Backend(tmp_path)
        backend.open_window()  # closes without ever going away
        backend.control.windows.links()[0]._send = lambda message: None
        assert (
            await backend.background.start_quit("if-finished")
            == quitting.WINDOW_TIMED_OUT
        )
        assert await backend.background.start_quit("now") is None
        assert backend.stopped == 1

    asyncio.run(scenario())


def test_quit_when_finished_waits_for_the_work_and_can_be_called_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(quitting, "POLL_SECONDS", 0.01)

    async def scenario() -> None:
        backend = Backend(tmp_path)
        backend.work = ["a background job"]
        task = backend.background.start_quit("when-finished")
        assert backend.background.status().quit_pending
        await asyncio.sleep(0.05)
        assert not backend.stopped
        backend.background.cancel_quit()
        await asyncio.sleep(0.05)
        assert task.cancelled() and not backend.background.status().quit_pending

        task = backend.background.start_quit("when-finished")
        backend.work = []
        assert await asyncio.wait_for(task, 5) is None
        assert backend.stopped == 1

    asyncio.run(scenario())


def test_a_window_that_attaches_calls_off_a_waiting_quit(tmp_path: Path):
    async def scenario() -> None:
        backend = Backend(tmp_path)
        backend.work = ["a reply"]
        task = backend.background.start_quit("when-finished")
        backend.background.window_attached()
        await asyncio.sleep(0.05)
        assert task.cancelled()

    asyncio.run(scenario())


def test_the_switch_holds_the_backend_until_it_is_turned_off(
    tmp_path: Path, monkeypatch
):
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)

    async def scenario() -> None:
        backend = Backend(tmp_path)
        background = backend.background
        assert background.status().tray == "off"
        assert not await background.wait_while_kept()

        await background.set_keep_running(True)
        # Kept although there is no tray to show, which the learner is told.
        assert backend.store.on and background.status().tray == "missing"
        waiting = asyncio.create_task(background.wait_while_kept())
        await asyncio.sleep(0.05)
        assert not waiting.done()

        await background.set_keep_running(False)
        assert await asyncio.wait_for(waiting, 5)
        assert background.status().tray == "off"

    asyncio.run(scenario())


@needs_dbus
def test_the_tray_follows_the_switch_and_the_menu_follows_the_work(
    tmp_path: Path,
    session_bus: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(quitting, "POLL_SECONDS", 0.01)

    async def scenario() -> None:
        async with TrayHost(session_bus) as bar:
            await bar.watch()
            backend = Backend(tmp_path)
            background = backend.background
            await background.set_keep_running(True)
            try:
                await until(lambda: background.status().tray == "shown")
                [name] = await bar.items()
                assert list(await bar.menu(name)) == [
                    "Open Verstehen",
                    "Quit Verstehen",
                ]

                # A menu drawn before work began must not end it.
                stale = (await bar.menu(name))["Quit Verstehen"]
                backend.work = ["a reply"]
                background._chosen(stale)
                await asyncio.sleep(0.05)
                assert not backend.stopped
                assert list(await bar.menu(name)) == [
                    "Open Verstehen",
                    "(Still working: a reply.)",
                    "Quit when finished",
                    "Quit now",
                ]

                await bar.click(name, "Quit when finished")
                assert list(await bar.menu(name)) == [
                    "Open Verstehen",
                    "(Quitting when finished: a reply)",
                    "Quit now",
                    "Don't quit",
                ]
                await bar.click(name, "Don't quit")
                assert "Quit when finished" in await bar.menu(name)

                window = backend.open_window()
                background.window_attached()
                await bar.activate(name, token="activation")
                await until(lambda: window.raised == ["activation"])

                await bar.click(name, "Quit now")
                await until(lambda: backend.stopped == 1)
                assert backend.control.windows.count == 0
            finally:
                await background.close()
            assert await bar.items() == []

    asyncio.run(scenario())


@needs_dbus
def test_turning_the_switch_off_removes_the_icon_at_once(
    tmp_path: Path,
    session_bus: str,  # noqa: F811
):
    async def scenario() -> None:
        async with TrayHost(session_bus) as bar:
            await bar.watch()
            backend = Backend(tmp_path, on=True)
            await backend.background.load()
            await until(lambda: backend.background.status().tray == "shown")
            await backend.background.set_keep_running(False)
            async with asyncio.timeout(5):
                while await bar.items():
                    await asyncio.sleep(0.01)
            await backend.background.close()

    asyncio.run(scenario())


def test_a_refusing_window_beats_an_unresponsive_window_even_on_forced_quit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(quitting, "CLOSE_SECONDS", 5.0)

    async def scenario() -> None:
        backend = Backend(tmp_path)
        backend.open_window("one").keeps_open = True
        backend.open_window("two")
        backend.control.windows.links()[1]._send = lambda message: None
        answer = await asyncio.wait_for(backend.background.start_quit("now"), 1.0)
        assert answer == quitting.NOTE_KEPT
        assert backend.stopped == 0

    asyncio.run(scenario())


def test_if_finished_quit_refuses_immediately_while_quit_when_finished_waits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(quitting, "POLL_SECONDS", 0.01)

    async def scenario() -> None:
        backend = Backend(tmp_path)
        backend.work = ["a reply"]
        pending = backend.background.start_quit("when-finished")
        try:
            refusal = await asyncio.wait_for(
                backend.background.start_quit("if-finished"), 1.0
            )
            assert refusal == "Still working: a reply."
            assert not pending.done()
            assert backend.background.status().quit_pending
        finally:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)

    asyncio.run(scenario())


@needs_dbus
def test_concurrent_tray_starts_leave_no_icon_after_turning_off(
    tmp_path: Path,
    session_bus: str,  # noqa: F811
):
    async def scenario() -> None:
        async with TrayHost(session_bus) as bar:
            await bar.watch()
            backend = Backend(tmp_path, on=True)
            await backend.background.load()
            backend.background.window_attached()
            await until(lambda: backend.background.status().tray == "shown")
            assert len(await bar.items()) == 1
            await backend.background.set_keep_running(False)
            async with asyncio.timeout(5):
                while await bar.items():
                    await asyncio.sleep(0.01)
            await backend.background.close()

    asyncio.run(scenario())


@needs_dbus
def test_left_clicking_the_tray_calls_off_a_waiting_quit_even_with_a_window_open(
    tmp_path: Path,
    session_bus: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(quitting, "POLL_SECONDS", 0.01)

    async def scenario() -> None:
        async with TrayHost(session_bus) as bar:
            await bar.watch()
            backend = Backend(tmp_path)
            background = backend.background
            await background.set_keep_running(True)
            try:
                await until(lambda: background.status().tray == "shown")
                [name] = await bar.items()
                window = backend.open_window()
                background.window_attached()
                backend.work = ["a reply"]
                await bar.click(name, "Quit when finished")
                assert background.status().quit_pending
                await bar.activate(name, token="raise-token")
                await until(
                    lambda: (
                        window.raised == ["raise-token"]
                        and not background.status().quit_pending
                    )
                )
                backend.work = []
                await asyncio.sleep(0.05)
                assert backend.stopped == 0
                assert backend.control.windows.count == 1
            finally:
                await background.close()

    asyncio.run(scenario())


def test_cancelling_a_quit_sends_quit_refused_unless_the_server_is_exiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(quitting, "CLOSE_SECONDS", 5.0)

    async def scenario() -> None:
        for exiting, expected in (
            (False, [QuitRefused(reason=quitting.QUIT_CANCELLED)]),
            (True, []),
        ):
            backend = Backend(tmp_path)
            backend.open_window()
            backend.control.windows.links()[0]._send = lambda message: None
            sent: list[QuitRefused] = []
            task = backend.background.start_quit("if-finished")
            answer = asyncio.create_task(
                answer_quit_request(sent.append, task, lambda exiting=exiting: exiting)
            )
            await asyncio.sleep(0.02)
            backend.background.cancel_quit()
            await asyncio.wait_for(answer, 1.0)
            assert sent == expected

    asyncio.run(scenario())
