"""Giving back memory once no window has needed the backend for a while."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

# A window reopened within this finds everything still warm.
RELEASE_GRACE_SECONDS = 60.0
logger = logging.getLogger(__name__)


class IdleRelease:
    """Runs `release` once, `grace` seconds after the last window, when `unused` allows it."""

    def __init__(
        self,
        unused: Callable[[], bool],
        release: Callable[[], Awaitable[None]],
        grace: float = RELEASE_GRACE_SECONDS,
    ) -> None:
        self._unused = unused
        self._release = release
        self._grace = grace
        self._timer: asyncio.TimerHandle | None = None
        self._task: asyncio.Task[None] | None = None

    def window_gone(self) -> None:
        self.cancel()
        self._timer = asyncio.get_running_loop().call_later(self._grace, self._due)

    def cancel(self) -> None:
        """Forget a release not yet begun; one under way finishes."""
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _due(self) -> None:
        self._timer = None
        if not self._unused():
            self.window_gone()
            return
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        try:
            await self._release()
            logger.info("Released idle memory")
        except Exception:
            logger.exception("Could not release idle memory")
