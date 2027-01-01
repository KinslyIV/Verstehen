import asyncio
from pathlib import Path

import pytest

from backend.tests.shell.tray_support import (
    TrayHost,
    needs_dbus,
    session_bus,  # noqa: F401
    until,
)
from verstehen.local import icons_directory
from verstehen.local.tray import MenuEntry, Tray

pytestmark = needs_dbus
ENTRIES = [MenuEntry(1, "Open Verstehen"), MenuEntry(2, separator=True)]


class Icon:
    """A tray with a menu this test edits, and what the bar did to it."""

    def __init__(self) -> None:
        self.entries = [*ENTRIES]
        self.chosen: list[int] = []
        self.activated: list[str | None] = []
        self.changes = 0
        self.tray = Tray(
            icons_directory(),
            lambda: self.entries,
            self.chosen.append,
            self.activated.append,
            self._changed,
        )

    def _changed(self) -> None:
        self.changes += 1


def test_the_icon_registers_with_each_watcher_that_appears(session_bus: str):  # noqa: F811
    async def scenario() -> None:
        async with TrayHost(session_bus) as bar:
            icon = Icon()
            await icon.tray.start()
            try:
                assert not icon.tray.registered
                await bar.watch()
                await until(lambda: icon.tray.registered)
                [name] = bar.watcher.registered
                assert await bar.items() == [name]
                await bar.unwatch()
                await until(lambda: not icon.tray.registered)
                await bar.watch()
                await until(lambda: icon.tray.registered)
                assert bar.watcher.registered == [name, name]
            finally:
                await icon.tray.stop()
            assert await bar.items() == []

    asyncio.run(scenario())


def test_the_bar_reads_an_icon_name_and_pixels_and_clicks_open(session_bus: str):  # noqa: F811
    async def scenario() -> None:
        async with TrayHost(session_bus) as bar:
            await bar.watch()
            icon = Icon()
            await icon.tray.start()
            try:
                [name] = bar.watcher.registered
                [properties] = await bar.call(
                    name,
                    "/StatusNotifierItem",
                    "org.freedesktop.DBus.Properties",
                    "GetAll",
                    "s",
                    ["org.kde.StatusNotifierItem"],
                )
                assert properties["IconName"].value == "verstehen"
                assert properties["Menu"].value == "/MenuBar"
                assert not properties["ItemIsMenu"].value
                pixmaps = properties["IconPixmap"].value
                assert [(width, height) for width, height, _ in pixmaps] == [
                    (32, 32),
                    (128, 128),
                ]
                assert len(pixmaps[0][2]) == 32 * 32 * 4

                await bar.activate(name)
                await bar.activate(name, token="from-the-compositor")
                await bar.activate(name)
                assert icon.activated == [None, "from-the-compositor", None]
            finally:
                await icon.tray.stop()

    asyncio.run(scenario())


def test_the_menu_shows_what_is_current_and_reports_clicks(session_bus: str):  # noqa: F811
    async def scenario() -> None:
        async with TrayHost(session_bus) as bar:
            await bar.watch()
            icon = Icon()
            await icon.tray.start()
            try:
                [name] = bar.watcher.registered
                assert await bar.menu(name) == {"Open Verstehen": 1}
                icon.entries = [*ENTRIES, MenuEntry(3, "Busy", enabled=False)]
                about = (name, "/MenuBar", "com.canonical.dbusmenu", "AboutToShow")
                assert await bar.call(*about, "i", [0]) == [True]
                assert await bar.call(*about, "i", [0]) == [False]
                assert await bar.menu(name) == {"Open Verstehen": 1, "(Busy)": 3}
                await bar.click(name, "Open Verstehen")
                assert icon.chosen == [1]
            finally:
                await icon.tray.stop()

    asyncio.run(scenario())


def test_without_a_session_bus_the_tray_does_not_start(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", f"unix:path={tmp_path}/none")

    async def scenario() -> None:
        icon = Icon()
        try:
            await icon.tray.start()
        except Exception:
            await icon.tray.stop()
            return
        raise AssertionError("connected to a bus that does not exist")

    asyncio.run(scenario())


def test_a_failed_or_cancelled_tray_start_closes_its_bus_connection(
    session_bus: str,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
):
    async def fail_register(self: Tray) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(Tray, "_register", fail_register)

    async def scenario() -> None:
        async with TrayHost(session_bus) as bar:
            await bar.watch()
            icon = Icon()
            with pytest.raises(RuntimeError, match="boom"):
                await icon.tray.start()
            assert icon.tray._bus is None
            assert not icon.tray.connected
            assert not icon.tray.registered
            assert await bar.items() == []

    asyncio.run(scenario())
