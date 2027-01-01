"""How long the backend stays: while a window, a request or background work needs it."""

import asyncio
import time
from collections.abc import Awaitable, Callable

from starlette.requests import HTTPConnection
from starlette.types import ASGIApp, Receive, Scope, Send

from verstehen.local import WINDOW_COOKIE
from verstehen.local.control import Control
from verstehen.local.window_link import requesting_window


class Activity:
    """When the backend was last needed, and how many requests are being served."""

    def __init__(self) -> None:
        self.in_flight = 0
        self.last = time.monotonic()

    def touch(self) -> None:
        self.last = time.monotonic()

    def idle_seconds(self) -> float:
        return time.monotonic() - self.last


class ActivityMiddleware:
    """Counts requests in flight and notes which window sent each one."""

    def __init__(self, app: ASGIApp, activity: Activity) -> None:
        self.app = app
        self.activity = activity

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        window = requesting_window.set(HTTPConnection(scope).cookies.get(WINDOW_COOKIE))
        self.activity.in_flight += 1
        try:
            await self.app(scope, receive, send)
        finally:
            self.activity.in_flight -= 1
            self.activity.touch()
            requesting_window.reset(window)


def is_needed(activity: Activity, busy: Callable[[], bool]) -> bool:
    """Whether a request is being served or background work is unfinished."""
    return activity.in_flight > 0 or busy()


async def wait_until_idle(
    control: Control,
    activity: Activity,
    busy: Callable[[], bool],
    timeout: float,
    wait_while_kept: Callable[[], Awaitable[bool]],
) -> None:
    """Return once nothing has needed the backend for `timeout` seconds; it then stops listening.
    `wait_while_kept` returns True after a time in which the learner wanted it kept."""
    interval = min(1.0, max(0.05, timeout / 10))
    while True:
        await asyncio.sleep(interval)
        if await wait_while_kept():
            activity.touch()
        elif control.windows.count or is_needed(activity, busy):
            activity.touch()
        elif activity.idle_seconds() >= timeout and control.stop_if_no_window():
            return
