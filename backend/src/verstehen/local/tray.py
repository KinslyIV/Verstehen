"""The tray icon: a StatusNotifierItem with its menu on the session bus. Imported only when on.
A desktop shows it through `org.kde.StatusNotifierWatcher`, which may come and go."""

import asyncio
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from dbus_fast import BusType, Message, MessageType, PropertyAccess, Variant
from dbus_fast.aio import MessageBus
from dbus_fast.annotations import (
    DBusBool,
    DBusInt32,
    DBusObjectPath,
    DBusSignature,
    DBusStr,
    DBusUInt32,
    DBusVariant,
)
from dbus_fast.service import ServiceInterface, dbus_method, dbus_property, dbus_signal
from PIL import Image

WATCHER = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"
BUS = "org.freedesktop.DBus"
ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"
TITLE = "Verstehen"
ICON_NAME = "verstehen"
PIXMAP_FILES = ("32x32.png", "128x128.png")
CONNECT_SECONDS = 5.0
logger = logging.getLogger(__name__)

Pixmaps = Annotated[list, DBusSignature("a(iiay)")]


@dataclass(frozen=True)
class MenuEntry:
    id: int
    label: str = ""
    enabled: bool = True
    separator: bool = False

    def properties(self) -> dict[str, Variant]:
        if self.separator:
            return {"type": Variant("s", "separator")}
        return {
            "label": Variant("s", self.label),
            "enabled": Variant("b", self.enabled),
        }


def load_pixmaps(directory: Path) -> list[list]:
    """The app icons as `[width, height, ARGB bytes]`, for hosts without the themed icon."""
    loaded = []
    for name in PIXMAP_FILES:
        try:
            with Image.open(directory / name) as image:
                red, green, blue, alpha = image.convert("RGBA").split()
        except OSError:
            continue
        argb = Image.merge("RGBA", (alpha, red, green, blue))
        loaded.append([argb.width, argb.height, argb.tobytes()])
    return loaded


class StatusItem(ServiceInterface):
    """What the tray host reads and calls; a click opens the window."""

    def __init__(
        self, pixmaps: list[list], activated: Callable[[str | None], None]
    ) -> None:
        super().__init__("org.kde.StatusNotifierItem")
        self._pixmaps = pixmaps
        self._activated = activated
        self._token: str | None = None

    def take_token(self) -> str | None:
        """The activation token the host sent ahead of this click, if any."""
        token, self._token = self._token, None
        return token

    @dbus_property(access=PropertyAccess.READ)
    def Category(self) -> DBusStr:
        return "ApplicationStatus"

    @dbus_property(access=PropertyAccess.READ)
    def Id(self) -> DBusStr:
        return ICON_NAME

    @dbus_property(access=PropertyAccess.READ)
    def Title(self) -> DBusStr:
        return TITLE

    @dbus_property(access=PropertyAccess.READ)
    def Status(self) -> DBusStr:
        return "Active"

    @dbus_property(access=PropertyAccess.READ)
    def WindowId(self) -> DBusInt32:
        return 0

    @dbus_property(access=PropertyAccess.READ)
    def IconName(self) -> DBusStr:
        return ICON_NAME

    @dbus_property(access=PropertyAccess.READ)
    def IconPixmap(self) -> Pixmaps:
        return self._pixmaps

    @dbus_property(access=PropertyAccess.READ)
    def ToolTip(self) -> Annotated[list, DBusSignature("(sa(iiay)ss)")]:
        return [ICON_NAME, [], TITLE, ""]

    @dbus_property(access=PropertyAccess.READ)
    def ItemIsMenu(self) -> DBusBool:
        return False

    @dbus_property(access=PropertyAccess.READ)
    def Menu(self) -> DBusObjectPath:
        return MENU_PATH

    @dbus_method()
    def Activate(self, x: DBusInt32, y: DBusInt32) -> None:
        self._activated(self.take_token())

    @dbus_method()
    def SecondaryActivate(self, x: DBusInt32, y: DBusInt32) -> None:
        self._activated(self.take_token())

    @dbus_method()
    def ContextMenu(self, x: DBusInt32, y: DBusInt32) -> None:
        """Hosts draw the menu from `Menu` themselves."""

    @dbus_method()
    def Scroll(self, delta: DBusInt32, orientation: DBusStr) -> None:
        """The icon has nothing to scroll."""

    @dbus_method()
    def ProvideXdgActivationToken(self, token: DBusStr) -> None:
        self._token = token


class TrayMenu(ServiceInterface):
    """`com.canonical.dbusmenu`, built from `entries` each time the host asks."""

    def __init__(
        self,
        entries: Callable[[], list[MenuEntry]],
        chosen: Callable[[int], None],
    ) -> None:
        super().__init__("com.canonical.dbusmenu")
        self._entries = entries
        self._chosen = chosen
        self._shown: list[MenuEntry] = []
        self._revision = 1

    def _current(self) -> bool:
        """Take the menu as it is now; True if it differs from the last one given out."""
        entries = self._entries()
        if entries == self._shown:
            return False
        self._shown = entries
        self._revision += 1
        return True

    def refresh(self) -> None:
        if self._current():
            self.LayoutUpdated()

    @dbus_property(access=PropertyAccess.READ)
    def Version(self) -> DBusUInt32:
        return 3

    @dbus_property(access=PropertyAccess.READ)
    def TextDirection(self) -> DBusStr:
        return "ltr"

    @dbus_property(access=PropertyAccess.READ)
    def Status(self) -> DBusStr:
        return "normal"

    @dbus_property(access=PropertyAccess.READ)
    def IconThemePath(self) -> Annotated[list, DBusSignature("as")]:
        return []

    def _properties(self, id: int) -> dict[str, Variant] | None:
        if id == 0:
            return {"children-display": Variant("s", "submenu")}
        return next(
            (entry.properties() for entry in self._shown if entry.id == id), None
        )

    @dbus_method()
    def GetLayout(
        self,
        parent: DBusInt32,
        depth: DBusInt32,
        names: Annotated[list, DBusSignature("as")],
    ) -> Annotated[list, DBusSignature("u(ia{sv}av)")]:
        self._current()
        children = (
            [
                Variant("(ia{sv}av)", [entry.id, entry.properties(), []])
                for entry in self._shown
            ]
            if parent == 0 and depth != 0
            else []
        )
        return [self._revision, [parent, self._properties(parent) or {}, children]]

    @dbus_method()
    def GetGroupProperties(
        self,
        ids: Annotated[list, DBusSignature("ai")],
        names: Annotated[list, DBusSignature("as")],
    ) -> Annotated[list, DBusSignature("a(ia{sv})")]:
        self._current()
        wanted = ids or [entry.id for entry in self._shown]
        return [
            [id, properties]
            for id in wanted
            if (properties := self._properties(id)) is not None
        ]

    @dbus_method()
    def GetProperty(self, id: DBusInt32, name: DBusStr) -> DBusVariant:
        return (self._properties(id) or {}).get(name, Variant("s", ""))

    @dbus_method()
    def Event(
        self,
        id: DBusInt32,
        event: DBusStr,
        data: DBusVariant,
        timestamp: DBusUInt32,
    ) -> None:
        if event == "clicked":
            self._chosen(id)

    @dbus_method()
    def EventGroup(
        self, events: Annotated[list, DBusSignature("a(isvu)")]
    ) -> Annotated[list, DBusSignature("ai")]:
        for id, event, _data, _timestamp in events:
            if event == "clicked":
                self._chosen(id)
        return []

    @dbus_method()
    def AboutToShow(self, id: DBusInt32) -> DBusBool:
        changed = self._current()
        if changed:
            self.LayoutUpdated()
        return changed

    @dbus_method()
    def AboutToShowGroup(
        self, ids: Annotated[list, DBusSignature("ai")]
    ) -> Annotated[list, DBusSignature("aiai")]:
        changed = self._current()
        if changed:
            self.LayoutUpdated()
        return [list(ids) if changed else [], []]

    @dbus_signal()
    def LayoutUpdated(self) -> Annotated[list, DBusSignature("ui")]:
        return [self._revision, 0]


class Tray:
    """The icon on one bus connection: it registers with each watcher that appears."""

    def __init__(
        self,
        icons: Path,
        entries: Callable[[], list[MenuEntry]],
        chosen: Callable[[int], None],
        activated: Callable[[str | None], None],
        changed: Callable[[], None],
    ) -> None:
        self.item = StatusItem(load_pixmaps(icons), activated)
        self.menu = TrayMenu(entries, chosen)
        self.registered = False
        self.connected = False
        self._changed = changed
        self._name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self._bus: MessageBus | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(self) -> None:
        """Connect and register; raises if there is no session bus."""
        try:
            async with asyncio.timeout(CONNECT_SECONDS):
                bus = self._bus = await MessageBus(bus_type=BusType.SESSION).connect()
                self.connected = True
                bus.export(ITEM_PATH, self.item)
                bus.export(MENU_PATH, self.menu)
                await bus.request_name(self._name)
                bus.add_message_handler(self._received)
                await self._call_bus(
                    "AddMatch",
                    f"type='signal',sender='{BUS}',interface='{BUS}',"
                    f"member='NameOwnerChanged',arg0='{WATCHER}'",
                )
                if (await self._call_bus("NameHasOwner", WATCHER)) == [True]:
                    await self._register()
        except BaseException:
            await self.stop()
            raise
        self._spawn(self._watch_disconnect(bus))

    async def _call_bus(self, member: str, argument: str) -> list:
        assert self._bus is not None
        reply = await self._bus.call(
            Message(
                destination=BUS,
                path="/org/freedesktop/DBus",
                interface=BUS,
                member=member,
                signature="s",
                body=[argument],
            )
        )
        return reply.body if reply else []

    async def _register(self) -> None:
        assert self._bus is not None
        reply = await self._bus.call(
            Message(
                destination=WATCHER,
                path=WATCHER_PATH,
                interface=WATCHER,
                member="RegisterStatusNotifierItem",
                signature="s",
                body=[self._name],
            )
        )
        self.registered = bool(reply) and reply.message_type != MessageType.ERROR
        if not self.registered:
            logger.warning("The tray refused the icon: %s", reply and reply.body)
        self._changed()

    def _received(self, message: Message) -> None:
        if (
            message.message_type != MessageType.SIGNAL
            or message.member != "NameOwnerChanged"
            or message.sender != BUS
            or message.body[0] != WATCHER
        ):
            return
        if message.body[2]:
            self._spawn(self._register())
        elif self.registered:
            self.registered = False
            self._changed()

    def _spawn(self, work) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _watch_disconnect(self, bus: MessageBus) -> None:
        try:
            await bus.wait_for_disconnect()
        except Exception as error:
            logger.warning("The session bus connection was lost: %s", error)
        if self.connected:
            self.connected = self.registered = False
            self._changed()

    def refresh(self) -> None:
        """Tell the host if the menu changed."""
        if self.connected:
            self.menu.refresh()

    async def stop(self) -> None:
        """Remove the icon; dropping the connection also drops its name."""
        self.connected = self.registered = False
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = None
