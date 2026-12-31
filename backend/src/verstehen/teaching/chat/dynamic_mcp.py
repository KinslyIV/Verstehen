from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import mcp_types as types
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.context import Context


@dataclass(frozen=True)
class OfferedTool:
    """A tool an MCP server offers for one request only; `run` answers with the text the agent reads."""

    name: str
    description: str
    input_schema: dict[str, Any]
    run: Callable[[dict[str, Any]], Awaitable[str]]


# Lists the tools to offer now, given the names of the server's own tools.
OfferTools = Callable[[frozenset[str]], Awaitable[list[OfferedTool]]]


def offering_mcp_server(name: str, offer: OfferTools) -> MCPServer:
    """An MCP server that lists and calls `offer`'s tools beside its own, asking again on every request."""
    import mcp_types as types
    from mcp.server.mcpserver import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError

    class OfferingMcpServer(MCPServer):
        def own_names(self) -> frozenset[str]:
            return frozenset(tool.name for tool in self._tool_manager.list_tools())

        async def list_tools(self) -> list[types.Tool]:
            own = await super().list_tools()
            offered = await offer(frozenset(tool.name for tool in own))
            return [
                *own,
                *(
                    types.Tool(
                        name=tool.name,
                        description=tool.description,
                        input_schema=tool.input_schema,
                    )
                    for tool in offered
                ),
            ]

        async def call_tool(
            self,
            name: str,
            arguments: dict[str, Any],
            context: Context[Any, Any] | None = None,
        ) -> Any:
            if self._tool_manager.get_tool(name) is not None:
                return await super().call_tool(name, arguments, context)
            for tool in await offer(self.own_names()):
                if tool.name == name:
                    text = await tool.run(arguments)
                    return types.CallToolResult(
                        content=[types.TextContent(type="text", text=text)]
                    )
            raise ToolError(
                f"Tool {name} is not available: it is not a Verstehen tool, "
                "or its plugin is disabled in Settings → Plugins."
            )

    return OfferingMcpServer(name)
