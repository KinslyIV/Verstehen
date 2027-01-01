"""The shared backend's life beyond its windows: the switch, its tray icon, and quitting."""

import asyncio
import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI

from verstehen.api.background import BackgroundStatus, QuitMode, TrayState
from verstehen.local import icons_directory
from verstehen.local.control import Control
from verstehen.local.lifetime import Activity, is_needed
from verstehen.local.quitting import Quitting, still_working
from verstehen.local.release import IdleRelease
from verstehen.local.window_launcher import WindowLauncher

if TYPE_CHECKING:
    from verstehen.local.tray import MenuEntry, Tray

OPEN, SEPARATOR, STATUS, QUIT, QUIT_WHEN_FINISHED, QUIT_NOW, KEEP_OPEN = range(1, 8)
logger = logging.getLogger(__name__)


class Background:
    """Holds the backend while the learner wants it kept, and shows the tray meanwhile.
    Its methods run on the server's event loop."""

    def __init__(
        self,
        control: Control,
        activity: Activity,
        app: FastAPI,
        data_dir: Path,
        stop: Callable[[], None],
    ) -> None:
        self.available = sys.platform == "linux"
        self.keep_running = False
        self.tray: Tray | None = None
        self._app = app
        self._control = control
        self._released = asyncio.Event()
        self._released.set()
        self._switching = asyncio.Lock()
        self._tray_lock = asyncio.Lock()
        self._tasks: set[asyncio.Task[None]] = set()
        self.launcher = WindowLauncher(control, data_dir)
        self.quitting = Quitting(control, self._unfinished, stop, self._changed)
        self.release = IdleRelease(
            lambda: (
                not control.windows.count and not is_needed(activity, app.state.busy)
            ),
            lambda: app.state.release_idle_memory(),
        )

    async def load(self) -> None:
        """Take the saved switch once the app has started; the tray follows on its own."""
        if self.available and await self._store().read_keep_running():
            self._hold(True)
            self._spawn(self._show_tray())

    def _store(self):
        return self._app.state.settings_store

    def _unfinished(self) -> list[str]:
        return self._app.state.unfinished()

    def _hold(self, on: bool) -> None:
        self.keep_running = on
        if on:
            self._released.clear()
        else:
            self._released.set()

    async def wait_while_kept(self) -> bool:
        """True after waiting out a time in which the backend was to be kept."""
        if not self.keep_running:
            return False
        await self._released.wait()
        return True

    def status(self) -> BackgroundStatus:
        return BackgroundStatus(
            available=self.available,
            keep_running=self.keep_running,
            tray=self._tray_state(),
            unfinished=self._unfinished(),
            quit_pending=self.quitting.waiting,
        )

    def _tray_state(self) -> TrayState:
        if not self.keep_running:
            return "off"
        return "shown" if self.tray and self.tray.registered else "missing"

    async def set_keep_running(self, on: bool) -> None:
        async with self._switching:
            await self._store().set_keep_running(on)
            self._hold(on)
            if on:
                await self._show_tray()
            else:
                self.quitting.cancel()
                await self._cancel_tray_tasks()
                await self._hide_tray()
        self._changed()

    async def _show_tray(self) -> None:
        async with self._tray_lock:
            if not self.keep_running:
                return
            if self.tray is not None and self.tray.connected:
                return
            if self.tray is not None:
                await self.tray.stop()
                self.tray = None
            if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
                logger.info("No tray: there is no session bus")
                return
            try:
                from verstehen.local.tray import Tray

                tray = Tray(
                    icons_directory(),
                    self._menu,
                    self._chosen,
                    self._open_window,
                    self._changed,
                )
                await tray.start()
            except Exception:
                logger.warning("No tray: the session bus did not answer", exc_info=True)
                return
            # The switch may have gone off while connecting.
            if not self.keep_running:
                await tray.stop()
                return
            self.tray = tray
        self._changed()

    async def _hide_tray(self) -> None:
        async with self._tray_lock:
            tray, self.tray = self.tray, None
            if tray is not None:
                await tray.stop()

    async def _cancel_tray_tasks(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    def _open_window(self, token: str | None = None) -> None:
        self.quitting.cancel()
        self.launcher.open(token)

    def _menu(self) -> list[MenuEntry]:
        from verstehen.local.tray import MenuEntry

        work = self._unfinished()
        entries = [
            MenuEntry(OPEN, "Open Verstehen"),
            MenuEntry(SEPARATOR, separator=True),
        ]
        if self.quitting.waiting:
            status = "Quitting when finished: " + ", ".join(work)
            return entries + [
                MenuEntry(STATUS, status, enabled=False),
                MenuEntry(QUIT_NOW, "Quit now"),
                MenuEntry(KEEP_OPEN, "Don't quit"),
            ]
        if work:
            return entries + [
                MenuEntry(STATUS, still_working(work), enabled=False),
                MenuEntry(QUIT_WHEN_FINISHED, "Quit when finished"),
                MenuEntry(QUIT_NOW, "Quit now"),
            ]
        return [*entries, MenuEntry(QUIT, "Quit Verstehen")]

    def _chosen(self, entry: int) -> None:
        if entry == OPEN:
            token = self.tray.item.take_token() if self.tray else None
            self._open_window(token)
        elif entry == QUIT:
            # A menu drawn before work began must not end it: show the choices instead.
            if not self._unfinished():
                self.start_quit("if-finished")
        elif entry == QUIT_WHEN_FINISHED:
            self.start_quit("when-finished")
        elif entry == QUIT_NOW:
            self.start_quit("now")
        elif entry == KEEP_OPEN:
            self.cancel_quit()
        if self.tray:
            self.tray.refresh()

    def start_quit(self, mode: QuitMode) -> asyncio.Task[str | None]:
        return self.quitting.start(mode)

    def cancel_quit(self) -> None:
        self.quitting.cancel()

    def _changed(self) -> None:
        """Redraw the menu and tell open windows."""
        if self.tray:
            self.tray.refresh()
        notifications = getattr(self._app.state, "notifications", None)
        if notifications is not None:
            from verstehen.session.events import Notification

            notifications.publish(Notification(type="background-changed"))

    def window_attached(self) -> None:
        self.quitting.cancel()
        self.release.cancel()
        self.launcher.attached()
        # A window can bring a session bus that the backend's starter did not have.
        if self.keep_running:
            self._spawn(self._show_tray())

    def last_window_gone(self) -> None:
        self.release.window_gone()

    def _spawn(self, work) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        """Remove the icon as the server begins to stop."""
        self.release.cancel()
        self._hold(False)
        await self._cancel_tray_tasks()
        await self._hide_tray()
