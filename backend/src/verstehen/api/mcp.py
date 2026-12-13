from contextlib import nullcontext
from typing import Literal

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from verstehen.api.access import extract_bearer_token
from verstehen.session.antigravity_mcp import McpTools, current_tools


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
