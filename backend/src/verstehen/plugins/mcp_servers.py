"""The one place core knows the MCP Servers plugin, the only plugin the Chat agent may change.
It goes through the live plugin, so its cached `servers.json` never diverges from what core sees.
"""

import importlib

from pydantic import ValidationError

from verstehen.plugins.loader import module_name
from verstehen.plugins.service import PluginRefused, PluginService
from verstehen.teaching.chat import McpAccess, McpDraft, McpServer

MCP_SERVERS_PLUGIN_ID = "mcp-servers"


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
