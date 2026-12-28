import asyncio
import contextlib
import json
import tempfile
from contextlib import AsyncExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from . import binary

if TYPE_CHECKING:
    import mcp_types as types
    from acp import RequestError
    from acp.connection import Connection, StreamEvent

START_SECONDS = 30.0
LINE_LIMIT = 16 * 1024 * 1024
AGENT_NAME = "verstehen"
SERVER_NAME = "verstehen"
TOOL_PREFIX = f"mcp_{SERVER_NAME}_"
ALWAYS_LOAD = {"antigravity/alwaysLoad": True}
SIGN_IN_HINTS = ("auth", "sign in", "sign-in", "log in", "login", "credential")
TURN_MARKER = "turn-ending"
INVOCATIONS = "invocations"
TURN_HOOK = (
    "cat >/dev/null; echo >>invocations; if [ -f turn-ending ]; then "
    "printf '%s\\n' '{\"terminationBehavior\":\"terminate\"}'; "
    "else printf '%s\\n' '{}'; fi"
)
AGENT_FILE = """---
name: {name}
description: Verstehen's assistant.
mainAgent: true
subagent: false
excludeDefaultComponents: true
inheritMcp: true
tools: []
---
{instructions}
"""


class AgyError(Exception):
    """A failure of the `agy` process or its ACP conversation, with a plain message."""


class AgySignInRequired(AgyError):
    pass


@dataclass
class AgyToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class AgyUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int = 0


@dataclass
class PromptResult:
    stop_reason: str
    usage: AgyUsage | None


@dataclass
class McpServer:
    url: str
    token: str


class McpTools(Protocol):
    """The tools one running Antigravity turn or model run offers and runs."""

    def mcp_tools(self) -> list[types.Tool]: ...

    async def mcp_call(
        self, name: str, arguments: dict[str, Any]
    ) -> types.CallToolResult: ...


class McpHost(Protocol):
    """Register temporary MCP tool handlers on the app's Antigravity MCP endpoint."""

    def register_mcp(self, tools: McpTools) -> McpServer: ...

    def unregister_mcp(self, token: str) -> None: ...


@dataclass
class AvailableModel:
    id: str
    name: str


class AgyListener:
    """What an `agy` process reports while it runs; subclasses override what they care about."""

    def text(self, chunk: str) -> None:
        pass

    def thought(self, chunk: str) -> None:
        pass

    def tool_started(self, call: AgyToolCall) -> None:
        pass

    def tool_update(self, tool_call_id: str, status: str) -> None:
        pass

    def context_used(self, tokens: int) -> None:
        pass

    async def permit(self, call: AgyToolCall) -> bool:
        return False


def token_count(value: object) -> int:
    return value if isinstance(value, int) else 0


def prompt_result(raw: dict[str, Any]) -> PromptResult:
    usage = raw.get("usage")
    return PromptResult(
        str(raw.get("stopReason", "end_turn")),
        None
        if not isinstance(usage, dict)
        else AgyUsage(
            token_count(usage.get("inputTokens")),
            token_count(usage.get("outputTokens")),
            token_count(usage.get("cachedReadTokens")),
            token_count(usage.get("cachedWriteTokens")),
            token_count(usage.get("thoughtTokens")),
        ),
    )


def tool_call_of(raw: dict[str, Any]) -> AgyToolCall:
    return AgyToolCall(
        str(raw.get("toolCallId")), str(raw.get("name")), raw.get("args") or {}
    )


def is_sign_in_error(error: RequestError) -> bool:
    message = str(error.message if hasattr(error, "message") else error).lower()
    return error.code == -32000 or any(hint in message for hint in SIGN_IN_HINTS)


def link_login(gemini: Path) -> None:
    """Let `agy` find its own login file, which it uses when the system has no keyring."""
    login = binary.login_file()
    if login.is_file():
        folder = gemini / binary.APP_DATA_DIR
        folder.mkdir()
        (folder / login.name).symlink_to(login)


class AgyProcess:
    """One `agy acp` process with its single ACP session, running in a private workspace.
    The listener hears its updates; the caller owns `close`.
    """

    def __init__(self, listener: AgyListener):
        self.listener = listener
        self.session_id = ""
        self.models: list[AvailableModel] = []
        self.process: asyncio.subprocess.Process | None = None
        self.stack = AsyncExitStack()
        self.connection: Connection | None = None
        self.directory: Path | None = None
        self.prompt_writes: dict[asyncio.Task[Any], asyncio.Event] = {}

    @classmethod
    async def start(
        cls,
        command: Path,
        instructions: str,
        listener: AgyListener,
        mcp: McpServer | None = None,
        *,
        model_id: str | None = None,
    ) -> AgyProcess:
        agy = cls(listener)
        try:
            async with asyncio.timeout(START_SECONDS):
                await agy.launch(command, instructions, mcp)
                if model_id is not None:
                    await agy.set_model(model_id)
        except BaseException:
            await agy.close()
            raise
        return agy

    async def launch(
        self, command: Path, instructions: str, mcp: McpServer | None
    ) -> None:
        from acp import RequestError
        from acp.stdio import spawn_stdio_connection

        self.directory = Path(
            self.stack.enter_context(
                tempfile.TemporaryDirectory(
                    prefix="verstehen-agy-", ignore_cleanup_errors=True
                )
            )
        )
        workspace = self.directory / "workspace"
        agents = workspace / ".agents" / "agents"
        agents.mkdir(parents=True)
        (agents.parent / "hooks.json").write_text(
            json.dumps(
                {
                    AGENT_NAME: {
                        "PreInvocation": [{"type": "command", "command": TURN_HOOK}]
                    }
                }
            )
        )
        gemini = self.directory / "gemini"
        gemini.mkdir()
        link_login(gemini)
        (agents / f"{AGENT_NAME}.md").write_text(
            AGENT_FILE.format(name=AGENT_NAME, instructions=instructions)
        )
        try:
            self.connection, self.process = await self.stack.enter_async_context(
                spawn_stdio_connection(
                    self.handle,
                    str(command),
                    "acp",
                    "--agent",
                    AGENT_NAME,
                    "--gemini-dir",
                    str(gemini),
                    "--app-data-dir",
                    binary.APP_DATA_DIR,
                    cwd=workspace,
                    env={"AGY_CLI_DISABLE_AUTO_UPDATE": "true", "BROWSER": "true"},
                    stderr=asyncio.subprocess.DEVNULL,
                    limit=LINE_LIMIT,
                    observers=[self.observe_write],
                )
            )
        except OSError as error:
            raise AgyError(f"Cannot start Antigravity: {error}") from error
        try:
            await self.request(
                "initialize", {"protocolVersion": 1, "clientCapabilities": {}}
            )
        except RequestError as error:
            raise AgyError(f"Antigravity refused initialization: {error}") from error
        servers = (
            []
            if mcp is None
            else [
                {
                    "type": "http",
                    "name": SERVER_NAME,
                    "url": mcp.url,
                    "headers": [
                        {"name": "Authorization", "value": f"Bearer {mcp.token}"}
                    ],
                }
            ]
        )
        try:
            created = await self.request(
                "session/new", {"cwd": str(workspace), "mcpServers": servers}
            )
        except RequestError as error:
            if is_sign_in_error(error):
                raise AgySignInRequired(
                    "Sign in to Google Antigravity by running agy in a terminal."
                ) from error
            raise AgyError(f"Antigravity refused the session: {error}") from error
        self.session_id = str(created["sessionId"])
        available = (created.get("models") or {}).get("availableModels") or []
        self.models = [
            AvailableModel(
                str(model["modelId"]), str(model.get("name", model["modelId"]))
            )
            for model in available
            if isinstance(model, dict) and "modelId" in model
        ]

    async def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        assert self.connection is not None
        try:
            result = await self.connection.send_request(method, params)
        except ConnectionError as error:
            raise AgyError("Antigravity stopped unexpectedly.") from error
        return result if isinstance(result, dict) else {}

    async def handle(
        self, method: str, params: dict[str, Any] | None, is_notification: bool
    ) -> dict[str, Any] | None:
        from acp import RequestError

        params = params or {}
        if method == "session/update":
            self.update(params.get("update") or {})
            return None
        if method == "session/request_permission":
            return await self.permission(params)
        raise RequestError.method_not_found(method)

    def update(self, update: dict[str, Any]) -> None:
        kind = update.get("sessionUpdate")
        content = update.get("content")
        chunk = content.get("text") if isinstance(content, dict) else None
        if kind == "agent_message_chunk" and isinstance(chunk, str):
            self.listener.text(chunk)
        elif kind == "agent_thought_chunk" and isinstance(chunk, str):
            self.listener.thought(chunk)
        elif kind == "tool_call":
            self.listener.tool_started(tool_call_of(update))
        elif kind == "tool_call_update":
            self.listener.tool_update(
                str(update.get("toolCallId")), str(update.get("status"))
            )
        elif kind == "usage_update":
            self.listener.context_used(token_count(update.get("used")))

    async def permission(self, params: dict[str, Any]) -> dict[str, Any]:
        options = params.get("options") or []
        option = next(
            (item for item in options if item.get("kind") == "allow_once"), None
        )
        if option is None or not await self.listener.permit(
            tool_call_of(params.get("toolCall") or {})
        ):
            option = next(
                (item for item in options if item.get("kind") == "reject_once"), None
            )
        if option is None:
            return {"outcome": {"outcome": "cancelled"}}
        return {"outcome": {"outcome": "selected", "optionId": option["optionId"]}}

    async def set_model(self, model_id: str) -> None:
        from acp import RequestError

        try:
            await self.request(
                "session/set_model",
                {"sessionId": self.session_id, "modelId": model_id},
            )
        except RequestError as error:
            raise AgyError(
                f"Antigravity refused the model {model_id}: {error}"
            ) from error

    def observe_write(self, event: StreamEvent) -> None:
        if (
            event.direction.value == "outgoing"
            and event.message.get("method") == "session/prompt"
        ):
            task = asyncio.current_task()
            if (
                task is not None
                and (written := self.prompt_writes.get(task)) is not None
            ):
                written.set()

    def mark_ending(self, ending: bool) -> None:
        assert self.directory is not None
        marker = self.directory / "workspace" / ".agents" / TURN_MARKER
        if ending:
            marker.touch()
        else:
            marker.unlink(missing_ok=True)

    def invocations(self) -> int:
        """How many model invocations the hook has counted."""
        if self.directory is None:
            return 0
        counter = self.directory / "workspace" / ".agents" / INVOCATIONS
        return counter.stat().st_size if counter.exists() else 0

    async def prompt(
        self, blocks: list[dict[str, Any]], written: asyncio.Event | None = None
    ) -> PromptResult:
        from acp import RequestError

        self.mark_ending(False)
        task = asyncio.current_task()
        if written is not None and task is not None:
            self.prompt_writes[task] = written
        try:
            raw = await self.request(
                "session/prompt", {"sessionId": self.session_id, "prompt": blocks}
            )
        except RequestError as error:
            raise AgyError(f"Antigravity failed: {error}") from error
        finally:
            if task is not None:
                self.prompt_writes.pop(task, None)
        return prompt_result(raw)

    async def cancel(self) -> None:
        """Ask the prompt to stop, then kill the process if it hasn't ended after a short wait."""
        if self.connection is None:
            return
        with contextlib.suppress(ConnectionError):
            await self.connection.send_notification(
                "session/cancel", {"sessionId": self.session_id}
            )

    def kill(self) -> None:
        if self.process is not None and self.process.returncode is None:
            self.process.kill()

    async def close(self) -> None:
        self.kill()
        try:
            await self.stack.aclose()
        finally:
            self.directory = None
