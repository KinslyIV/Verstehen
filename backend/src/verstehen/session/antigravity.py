import asyncio
import hmac
import ipaddress
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from verstehen.providers.antigravity.client import (
    AgyError,
    AgyListener,
    AgyProcess,
    AgyToolCall,
    McpServer,
)
from verstehen.session.antigravity_mcp import ANTIGRAVITY_MCP_PATH, McpTools

IDLE_SECONDS = 300.0


@dataclass(frozen=True)
class ConversationKey:
    """What a live `agy` conversation was started with; any change means starting another."""

    model_id: str
    instructions: str
    tools: str


class TurnListener(AgyListener):
    """Pass a process's updates to the turn running on it, and refuse them between turns."""

    def __init__(self) -> None:
        self.turn: AgyListener | None = None

    def text(self, chunk: str) -> None:
        if self.turn:
            self.turn.text(chunk)

    def thought(self, chunk: str) -> None:
        if self.turn:
            self.turn.thought(chunk)

    def tool_started(self, call: AgyToolCall) -> None:
        if self.turn:
            self.turn.tool_started(call)

    def tool_update(self, tool_call_id: str, status: str) -> None:
        if self.turn:
            self.turn.tool_update(tool_call_id, status)

    def context_used(self, tokens: int) -> None:
        if self.turn:
            self.turn.context_used(tokens)

    async def permit(self, call: AgyToolCall) -> bool:
        return await self.turn.permit(call) if self.turn else False


@dataclass
class Conversation:
    """One session's live `agy` process: what it was started with, the messages it has seen,
    the MCP token it holds, and the turn running on it, if any.
    """

    key: ConversationKey
    token: str
    agy: AgyProcess
    listener: TurnListener
    seen: list[str] = field(default_factory=list)
    clean: bool = False
    tools: McpTools | None = None
    idle: asyncio.TimerHandle | None = None


class AntigravityService:
    """Own each session's live `agy` conversation and find a running turn by its MCP token.
    A conversation is closed when it idles, its session is deleted, or the app shuts down.
    """

    def __init__(self, idle_seconds: float = IDLE_SECONDS):
        self.idle_seconds = idle_seconds
        self.base_url: str | None = None
        self.conversations: dict[str, Conversation] = {}
        self.starting: dict[str, McpTools] = {}
        self.closing_tasks: set[asyncio.Task[None]] = set()

    def set_api_port(self, port: int, host: str = "127.0.0.1") -> None:
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            callback_host = host
        else:
            callback_host = (
                "127.0.0.1" if address.is_loopback or address.is_unspecified else host
            )
        if ":" in callback_host:
            callback_host = f"[{callback_host}]"
        self.base_url = f"http://{callback_host}:{port}"

    def tools_for_token(self, token: str) -> McpTools | None:
        for candidate, tools in self.starting.items():
            if hmac.compare_digest(candidate.encode(), token.encode()):
                return tools
        for conversation in self.conversations.values():
            if conversation.tools is not None and hmac.compare_digest(
                conversation.token.encode(), token.encode()
            ):
                return conversation.tools
        return None

    def reusable(
        self,
        session_id: str,
        key: ConversationKey,
        message_keys: list[str],
        dropped: set[str],
    ) -> Conversation | None:
        """The session's conversation when it can carry on: same setup, ended normally, nothing
        dropped, and the history starts with exactly what it has seen, followed by something new.
        """
        conversation = self.conversations.get(session_id)
        if (
            conversation is None
            or conversation.key != key
            or not conversation.clean
            or dropped
            or conversation.agy.process is None
            or conversation.agy.process.returncode is not None
            or len(message_keys) <= len(conversation.seen)
            or message_keys[: len(conversation.seen)] != conversation.seen
        ):
            return None
        return conversation

    async def start(
        self, session_id: str, command: Path, key: ConversationKey, tools: McpTools
    ) -> Conversation:
        await self.close_session(session_id)
        if self.base_url is None:
            raise AgyError("The app's local address isn't known yet.")
        token = secrets.token_urlsafe(32)
        listener = TurnListener()
        self.starting[token] = tools
        try:
            agy = await AgyProcess.start(
                command,
                key.instructions,
                listener,
                McpServer(f"{self.base_url}{ANTIGRAVITY_MCP_PATH}", token),
                model_id=key.model_id,
            )
            conversation = Conversation(key, token, agy, listener, tools=tools)
        finally:
            self.starting.pop(token, None)
        self.conversations[session_id] = conversation
        return conversation

    def begin(self, conversation: Conversation) -> None:
        if conversation.idle is not None:
            conversation.idle.cancel()
            conversation.idle = None
        conversation.clean = False

    def keep(self, session_id: str, conversation: Conversation) -> None:
        """Leave the conversation running for the next turn, closing it after the idle time."""
        conversation.clean = True
        conversation.idle = asyncio.get_running_loop().call_later(
            self.idle_seconds, self.close_later, session_id, conversation
        )

    def close_later(self, session_id: str, conversation: Conversation) -> None:
        task = asyncio.create_task(self.discard_idle(session_id, conversation))
        self.closing_tasks.add(task)
        task.add_done_callback(self.closing_tasks.discard)

    async def discard_idle(self, session_id: str, conversation: Conversation) -> None:
        if conversation.clean and conversation.idle is not None:
            await self.discard(session_id, conversation)

    async def discard(self, session_id: str, conversation: Conversation) -> None:
        conversation.tools = None
        if self.conversations.get(session_id) is conversation:
            del self.conversations[session_id]
        if conversation.idle is not None:
            conversation.idle.cancel()
            conversation.idle = None
        conversation.agy.kill()
        await conversation.agy.close()

    async def close_session(self, session_id: str) -> None:
        conversation = self.conversations.get(session_id)
        if conversation is not None:
            await self.discard(session_id, conversation)

    async def close(self) -> None:
        for session_id in list(self.conversations):
            await self.close_session(session_id)
        if self.closing_tasks:
            await asyncio.gather(*self.closing_tasks)
