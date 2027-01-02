"""A private session bus with a scripted tray watcher and host, for the tray tests."""

import asyncio
import shutil
import subprocess
from collections.abc import Iterator

import pytest
from dbus_fast import Message, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.annotations import DBusStr
from dbus_fast.service import ServiceInterface, dbus_method

WATCHER = "org.kde.StatusNotifierWatcher"
needs_dbus = pytest.mark.skipif(
    shutil.which("dbus-daemon") is None, reason="needs dbus-daemon"
)


@pytest.fixture
def session_bus(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """A bus of this test's own; the user's session bus is never reached."""
    daemon = subprocess.Popen(
        ["dbus-daemon", "--session", "--nofork", "--print-address"],
        stdout=subprocess.PIPE,
        text=True,
    )
    with daemon:
        assert daemon.stdout is not None
        address = daemon.stdout.readline().strip()
        monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
        yield address
        daemon.terminate()


class Watcher(ServiceInterface):
    """The part of a bar that icons register with."""

    def __init__(self) -> None:
        super().__init__(WATCHER)
        self.registered: list[str] = []

    @dbus_method()
    def RegisterStatusNotifierItem(self, service: DBusStr) -> None:
        self.registered.append(service)


class TrayHost:
    """A connection that plays the bar: it can be the watcher, and it uses the icons."""

    def __init__(self, address: str) -> None:
        self.address = address
        self.watcher = Watcher()
        self._exported = False

    async def __aenter__(self) -> TrayHost:
        self.bus = await MessageBus(bus_address=self.address).connect()
        return self

    async def __aexit__(self, *_: object) -> None:
        self.bus.disconnect()

    async def watch(self) -> None:
        if not self._exported:
            self.bus.export("/StatusNotifierWatcher", self.watcher)
            self._exported = True
        await self.bus.request_name(WATCHER)

    async def unwatch(self) -> None:
        await self.bus.release_name(WATCHER)

    async def call(
        self,
        destination: str,
        path: str,
        interface: str,
        member: str,
        signature: str = "",
        body: list | None = None,
    ) -> list:
        reply = await self.bus.call(
            Message(
                destination=destination,
                path=path,
                interface=interface,
                member=member,
                signature=signature,
                body=body or [],
            )
        )
        assert reply is not None
        assert reply.error_name is None, reply.body
        return reply.body

    async def items(self) -> list[str]:
        """The tray icons' bus names."""
        [names] = await self.call(
            "org.freedesktop.DBus",
            "/org/freedesktop/DBus",
            "org.freedesktop.DBus",
            "ListNames",
        )
        return [name for name in names if "StatusNotifierItem" in name]

    async def menu(self, item: str) -> dict[str, int]:
        """The menu as the bar would draw it: each label, with its id."""
        [_, root] = await self.call(
            item,
            "/MenuBar",
            "com.canonical.dbusmenu",
            "GetLayout",
            "iias",
            [0, -1, []],
        )
        entries = {}
        for child in root[2]:
            id, properties, _children = child.value
            if "label" in properties:
                enabled = properties["enabled"].value
                label = properties["label"].value
                entries[label if enabled else f"({label})"] = id
        return entries

    async def click(self, item: str, label: str) -> None:
        await self.call(
            item,
            "/MenuBar",
            "com.canonical.dbusmenu",
            "Event",
            "isvu",
            [(await self.menu(item))[label], "clicked", Variant("i", 0), 0],
        )

    async def activate(self, item: str, token: str | None = None) -> None:
        interface, path = "org.kde.StatusNotifierItem", "/StatusNotifierItem"
        if token:
            await self.call(
                item, path, interface, "ProvideXdgActivationToken", "s", [token]
            )
        await self.call(item, path, interface, "Activate", "ii", [0, 0])


async def until(condition, seconds: float = 5) -> None:
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.01)
