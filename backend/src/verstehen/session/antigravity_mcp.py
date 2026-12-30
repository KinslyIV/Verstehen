from __future__ import annotations

from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

from verstehen.providers.antigravity.client import ALWAYS_LOAD, McpTools

if TYPE_CHECKING:
    import mcp_types as types
    from starlette.applications import Starlette

ANTIGRAVITY_MCP_PATH = "/api/antigravity/mcp"
__all__ = [
    "ALWAYS_LOAD",
    "ANTIGRAVITY_MCP_PATH",
    "McpTools",
    "antigravity_mcp_app",
    "current_tools",
]


current_tools: ContextVar[McpTools] = ContextVar("antigravity_mcp_tools")


async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
    import mcp_types as types

    return types.ListToolsResult(tools=current_tools.get().mcp_tools())


async def call_tool(
    ctx: Any, params: types.CallToolRequestParams
) -> types.CallToolResult:
    return await current_tools.get().mcp_call(params.name, params.arguments or {})


def antigravity_mcp_app() -> Starlette:
    """A stateless streamable-HTTP MCP app serving whichever turn's tools `current_tools` holds."""
    from mcp.server.lowlevel import Server

    server = Server("verstehen", on_list_tools=list_tools, on_call_tool=call_tool)
    return server.streamable_http_app(
        streamable_http_path=ANTIGRAVITY_MCP_PATH,
        stateless_http=True,
        json_response=True,
    )
