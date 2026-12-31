import asyncio
from collections.abc import Callable
from contextlib import nullcontext
from contextvars import Context
from typing import Literal

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from verstehen.api.access import extract_bearer_token
from verstehen.session.antigravity_mcp import McpTools, current_tools
from verstehen.teaching.chat.knowledge_tools import (
    McpRequestContext,
    current_mcp_context,
)


class LazyMcpApp:
    """A stateless MCP ASGI app, built on the first request and run by one task until close().
    That task has an empty context, so it keeps no request's tools or transcript alive."""

    def __init__(self, factory: Callable[[], Starlette]) -> None:
        self._factory = factory
        self._stop = asyncio.Event()
        self._ready: asyncio.Future[Starlette] | None = None
        self._owner: asyncio.Task[None] | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # Shielded: a cancelled request must not cancel the start that others share.
        app = await asyncio.shield(self._start())
        await app(scope, receive, send)

    async def close(self) -> None:
        self._stop.set()
        if self._owner is not None:
            await self._owner

    def _start(self) -> asyncio.Future[Starlette]:
        if self._ready is None:
            self._ready = asyncio.get_running_loop().create_future()
            self._owner = asyncio.create_task(self._run(self._ready), context=Context())
        return self._ready

    async def _run(self, ready: asyncio.Future[Starlette]) -> None:
        try:
            # The first build imports for about a second; keep the loop serving.
            app = await asyncio.to_thread(self._factory)
            async with app.router.lifespan_context(app):
                ready.set_result(app)
                await self._stop.wait()
        except BaseException as error:
            if ready.done():
                raise
            self._ready = None  # A failed start is retried by the next request.
            ready.set_exception(error)


class StatelessMcpEndpoint:
    def __init__(self, server: Literal["code_mcp", "antigravity_mcp"]) -> None:
        self.server = server

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        state = scope["app"].state
        token = extract_bearer_token(Request(scope))
        tools: McpTools | None = None
        context = McpRequestContext()
        if self.server == "code_mcp":
            agent = "Code agent pane"
            pane = None
            if token is not None:
                pane = state.terminal_service.pane_for_token(token)
            if pane is not None:
                context = McpRequestContext(session_id=pane.session_id)
            authorized = pane is not None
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
            with (
                current_mcp_context.set(context),
                nullcontext() if tools is None else current_tools.set(tools),
            ):
                await getattr(state, self.server)(scope, receive, send)
            return
        await response(scope, receive, send)
