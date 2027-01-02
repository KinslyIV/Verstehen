"""Additional tools available to local stdio clients outside embedded terminals."""

import os
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

from pydantic import Field
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.types import Receive, Scope, Send

from verstehen.session.external_conversations import SubmittedMessage
from verstehen.teaching.chat.knowledge_tools import (
    McpRequestContext,
    current_mcp_context,
)

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

EXTERNAL_MCP_PATH = "/api/code/external/mcp"


class ExternalMcpEndpoint:
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        header = Request(scope).headers.get("x-verstehen-cwd")
        # The client sends the path's own bytes; Starlette decodes headers as latin-1.
        cwd = os.fsdecode(header.encode("latin-1")) if header else None
        with current_mcp_context.set(McpRequestContext(cwd=cwd)):
            await scope["app"].state.external_mcp(scope, receive, send)


def external_mcp_app(
    server: MCPServer,
    instructions: Callable[[], Awaitable[str]],
    submit: Callable[[str, Path, list[SubmittedMessage]], Awaitable[str]],
) -> Starlette:
    @server.tool()
    async def get_teaching_instructions() -> str:
        """Get the learner's current additive Code instructions when they ask to learn with Verstehen."""
        return await instructions()

    @server.tool()
    async def submit_conversation(
        conversation_id: Annotated[str, Field(min_length=1, max_length=512)],
        cwd: Path,
        messages: Annotated[list[SubmittedMessage], Field(min_length=1)],
    ) -> str:
        """On explicit request, save a generic client's full prose transcript for extraction.
        Supply a globally unique, stable conversation ID, absolute project directory and stable message IDs.
        Exclude reasoning, tool calls and results. Native integrations already save activated chats."""
        if not cwd.is_absolute() or not cwd.is_dir():
            raise ValueError("Provide an absolute path to the local project directory.")
        if not all(message.text.strip() for message in messages):
            raise ValueError("Each message must contain prose.")
        if len({message.id for message in messages}) != len(messages):
            raise ValueError("Use a unique, stable ID for each message.")
        return await submit(conversation_id, cwd, messages)

    return server.streamable_http_app(
        streamable_http_path=EXTERNAL_MCP_PATH,
        stateless_http=True,
        json_response=True,
    )
