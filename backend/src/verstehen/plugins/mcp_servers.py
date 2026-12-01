"""The one place core knows the MCP Servers plugin, the only plugin the Chat agent may change.
It goes through the live plugin, so its cached `servers.json` never diverges from what core sees.
"""

import importlib
from typing import Any

from pydantic import JsonValue, ValidationError

from verstehen.plugins.loader import module_name
from verstehen.plugins.service import PluginRefused, PluginService
from verstehen.teaching.chat import (
    MCP_UNAVAILABLE,
    McpAccess,
    McpDraft,
    McpServer,
    McpTool,
)

MCP_SERVERS_PLUGIN_ID = "mcp-servers"


class McpWriteFailed(ValueError):
    """The plugin is not running, or it refused the call."""


async def read_mcp_access(plugin_service: PluginService) -> McpAccess | None:
    """The saved servers, or None unless the MCP Servers plugin is running on this backend."""
    saved = await plugin_service.call(MCP_SERVERS_PLUGIN_ID, "get_servers", None)
    if isinstance(saved, PluginRefused):
        return None
    models = importlib.import_module(f"{module_name(MCP_SERVERS_PLUGIN_ID)}.settings")
    settings = models.Settings.model_validate({"servers": saved})

    def check_draft(draft: McpDraft) -> None:
        try:
            models.ServerDraft.model_validate(draft.model_dump())
        except ValidationError as error:
            message = error.errors(include_input=False)[0]["msg"]
            raise ValueError(message.removeprefix("Value error, ")) from None

    return McpAccess(
        servers={
            server_id: McpServer.model_validate(server.model_dump())
            for server_id, server in settings.servers.items()
        },
        check_draft=check_draft,
    )


async def discover_mcp_tools(
    plugin_service: PluginService, draft: McpDraft
) -> list[McpTool]:
    """Run the plugin's Test connection, which starts the draft's program."""
    reply = await call_plugin(
        plugin_service,
        "test_connection",
        draft.model_dump(mode="json", include={"command", "args", "env"}),
    )
    return [McpTool.model_validate(tool) for tool in reply["tools"]]


async def save_mcp_server(
    plugin_service: PluginService, draft: McpDraft, server_id: str | None
) -> None:
    await call_plugin(
        plugin_service,
        "save_server",
        {"id": server_id, "server": draft.model_dump(mode="json")},
    )


async def call_plugin(
    plugin_service: PluginService, name: str, value: JsonValue
) -> dict[str, Any]:
    reply = await plugin_service.call(MCP_SERVERS_PLUGIN_ID, name, value)
    if isinstance(reply, PluginRefused):
        raise McpWriteFailed(
            MCP_UNAVAILABLE if reply.status in (404, 409) else reply.error
        )
    assert isinstance(reply, dict)
    if "error" in reply:
        raise McpWriteFailed(str(reply["error"]))
    return reply
