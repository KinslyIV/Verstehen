import asyncio
from collections.abc import Callable
from contextlib import nullcontext, suppress
from contextvars import Context
from typing import Literal

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from verstehen.api.access import extract_bearer_token
from verstehen.session.antigravity_mcp import McpTools, current_tools


class LazyMcpApp:
    """Build and enter a stateless MCP ASGI app on its first request, closing it on shutdown."""

    def __init__(self, factory: Callable[[], Starlette]) -> None:
        self._factory = factory
        self._lock = asyncio.Lock()
        self._stop: asyncio.Event | None = None
        self._lifespan_task: asyncio.Task[None] | None = None
        self._app: Starlette | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        app = self._app
        if app is None:
            async with self._lock:
                if self._app is None:
                    # The first build imports for about a second; keep the loop serving.
                    built = await asyncio.to_thread(self._factory)
                    ready = asyncio.Event()
                    stop = asyncio.Event()
                    error: list[BaseException] = []

                    async def run_lifespan() -> None:
                        try:
                            async with built.router.lifespan_context(built):
                                ready.set()
                                await stop.wait()
                        except BaseException as exc:
                            error.append(exc)
                            ready.set()

                    # An empty context, so this long-lived task keeps no request's tools.
                    task = asyncio.create_task(run_lifespan(), context=Context())
                    await ready.wait()
                    if error:
                        await task
                        raise error[0]
                    self._stop = stop
                    self._lifespan_task = task
                    self._app = built
                app = self._app
        await app(scope, receive, send)

    async def close(self) -> None:
        async with self._lock:
            stop, self._stop = self._stop, None
            task, self._lifespan_task = self._lifespan_task, None
            self._app = None
        if stop is not None:
            stop.set()
        if task is not None:
            with suppress(asyncio.CancelledError):
                await task


class StatelessMcpEndpoint:
    def __init__(self, server: Literal["code_mcp", "antigravity_mcp"]) -> None:
        self.server = server

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        state = scope["app"].state
        token = extract_bearer_token(Request(scope))
        tools: McpTools | None = None
        if self.server == "code_mcp":
            agent = "Code agent pane"
            authorized = (
                token is not None
                and state.terminal_service.pane_for_token(token) is not None
            )
        else:
            agent = "Antigravity turn"
            if token is not None:
                tools = state.antigravity_service.tools_for_token(token)
            authorized = tools is not None
        if not authorized:
            response = JSONResponse(
                {"error": f"A running {agent}'s token is required."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
            )
        elif scope["method"] != "POST":
            response = JSONResponse(
                {"error": "Only POST is supported."},
                status_code=405,
                headers={"Allow": "POST"},
            )
        else:
            with nullcontext() if tools is None else current_tools.set(tools):
                await getattr(state, self.server)(scope, receive, send)
            return
        await response(scope, receive, send)
