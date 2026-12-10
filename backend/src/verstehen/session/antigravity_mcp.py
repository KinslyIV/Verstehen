from contextvars import ContextVar
from typing import Any, Protocol

import mcp_types as types
from mcp.server.lowlevel import Server
from starlette.applications import Starlette

ANTIGRAVITY_MCP_PATH = "/api/antigravity/mcp"
ALWAYS_LOAD = {"antigravity/alwaysLoad": True}


class McpTools(Protocol):
    """The tools one running Antigravity turn offers and runs."""

    def mcp_tools(self) -> list[types.Tool]: ...

    async def mcp_call(
        self, name: str, arguments: dict[str, Any]
    ) -> types.CallToolResult: ...


current_tools: ContextVar[McpTools] = ContextVar("antigravity_mcp_tools")


async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
    return types.ListToolsResult(tools=current_tools.get().mcp_tools())


async def call_tool(
    ctx: Any, params: types.CallToolRequestParams
) -> types.CallToolResult:
    return await current_tools.get().mcp_call(params.name, params.arguments or {})


def antigravity_mcp_app() -> Starlette:
    """A stateless streamable-HTTP MCP app serving whichever turn's tools `current_tools` holds."""
    server = Server("verstehen", on_list_tools=list_tools, on_call_tool=call_tool)
    return server.streamable_http_app(
        streamable_http_path=ANTIGRAVITY_MCP_PATH,
        stateless_http=True,
        json_response=True,
    )
