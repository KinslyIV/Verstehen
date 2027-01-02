"""Quitting the shared backend: its windows close their normal way, then the server stops."""

import asyncio
import logging
from collections.abc import Callable

from verstehen.api.background import QuitMode
from verstehen.local.control import Control
from verstehen.local.messages import CloseWindow
from verstehen.local.window_link import WindowClosed, WindowError, WindowLink

# The window itself gives up on a silent page after 15 s, but waits for a long save.
CLOSE_SECONDS = 60.0
POLL_SECONDS = 0.5
NOTE_KEPT = "A window stayed open because a note could not be saved."
WINDOW_TIMED_OUT = "A window did not answer in time."
QUIT_CANCELLED = "Quitting was cancelled."
logger = logging.getLogger(__name__)


def still_working(unfinished: list[str]) -> str:
    return "Still working: " + ", ".join(unfinished) + "."


async def _refuse(reason: str) -> str | None:
    return reason


class Quitting:
    """One quit at a time. `waiting` is true while it waits for work to finish."""

    def __init__(
        self,
        control: Control,
        unfinished: Callable[[], list[str]],
        stop: Callable[[], None],
        changed: Callable[[], None],
    ) -> None:
        self.waiting = False
        self._control = control
        self._unfinished = unfinished
        self._stop = stop
        self._changed = changed
        self._task: asyncio.Task[str | None] | None = None
        self._mode: QuitMode = "if-finished"

    def start(self, mode: QuitMode) -> asyncio.Task[str | None]:
        """Begin quitting; the task answers why it didn't, or None once the server is stopping."""
        if mode == "if-finished" and (work := self._unfinished()):
            return asyncio.create_task(_refuse(still_working(work)))
        if self._task and not self._task.done():
            # A forced quit replaces one that still waits; anything else joins it.
            if not (mode == "now" and self._mode != "now"):
                return self._task
            self._task.cancel()
        self._mode = mode
        # Set at once, so the answer to whoever asked already says that it waits.
        self._set_waiting(mode == "when-finished" and bool(self._unfinished()))
        self._task = asyncio.create_task(self._run(mode))
        return self._task

    def cancel(self) -> None:
        """Give up a quit that has not stopped the server yet."""
        if self._task and not self._task.done():
            self._task.cancel()
        self._set_waiting(False)

    def _set_waiting(self, waiting: bool) -> None:
        if self.waiting != waiting:
            self.waiting = waiting
            self._changed()

    async def _run(self, mode: QuitMode) -> str | None:
        force = mode == "now"
        if mode == "if-finished" and (work := self._unfinished()):
            return still_working(work)
        await self._finished(force)
        closed = await self._close_windows()
        if closed is False:
            logger.info("Not quitting: a window stayed open")
            return NOTE_KEPT
        if closed is None and not force:
            logger.info("Not quitting: a window did not answer in time")
            return WINDOW_TIMED_OUT
        # Closing a window can leave new work, such as a last save.
        await self._finished(force)
        if self._control.windows.count and force:
            self._control.stop_listening()
        elif not self._control.stop_if_no_window():
            return "A window was opened again."
        logger.info("Quitting")
        self._stop()
        return None

    async def _finished(self, force: bool) -> None:
        while not force and self._unfinished():
            self._set_waiting(True)
            await asyncio.sleep(POLL_SECONDS)
        self._set_waiting(False)

    async def _close_windows(self) -> bool | None:
        """True once every window is gone, False if one refused, None if one never answered."""
        tasks: list[asyncio.Task[bool]] = [
            asyncio.create_task(self._close(link))
            for link in self._control.windows.links()
        ]
        try:
            async with asyncio.timeout(CLOSE_SECONDS):
                for completed in asyncio.as_completed(tasks):
                    if not await completed:
                        return False
                while self._control.windows.count:
                    await asyncio.sleep(0.05)
        except TimeoutError:
            if any(
                task.done()
                and not task.cancelled()
                and task.exception() is None
                and not task.result()
                for task in tasks
            ):
                return False
            return None
        finally:
            pending = [task for task in tasks if not task.done()]
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
        return True

    async def _close(self, link: WindowLink) -> bool:
        try:
            return await link.call(CloseWindow()) is not False
        except WindowClosed:
            return True
        except WindowError as error:
            logger.warning("A window could not close: %s", error)
            return False
