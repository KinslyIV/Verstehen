import asyncio
import logging
import re
import shutil
from collections.abc import Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass, field, replace
from hashlib import sha256
from os.path import expanduser
from typing import TYPE_CHECKING, Any, Self

from pydantic_ai import RunContext
from pydantic_ai.exceptions import ModelRetry, ToolFailed
from pydantic_ai.toolsets import AbstractToolset, CombinedToolset, WrapperToolset
from pydantic_ai.toolsets.abstract import ToolsetTool

from .settings import AgentName, Command, Server, ServerSettings, ToolInfo

if TYPE_CHECKING:
    from pydantic_ai.mcp import MCPToolset

logger = logging.getLogger(__name__)
CONNECT_TIMEOUT = 10
IDLE_TIMEOUT = 15 * 60


def command_key(command: Command) -> tuple[str, tuple[str, ...], tuple[tuple[str, str], ...]]:
    return (
        command.command.strip(),
        tuple(command.args),
        tuple(sorted(command.env.items())),
    )


async def make_toolset(command: Command) -> MCPToolset[None]:
    executable = expanduser(command.command.strip())
    if not (path := shutil.which(executable, path=command.env.get("PATH"))):
        raise ValueError(
            "Executable not found. Check the command or enter its full path."
        )
    return await asyncio.to_thread(build_toolset, path, command)


def build_toolset(path: str, command: Command) -> MCPToolset[None]:
    """The first call imports the MCP client for about 2 s: run it off the event loop."""
    from fastmcp.client.transports import StdioTransport
    from pydantic_ai.mcp import MCPToolset

    transport = StdioTransport(
        command=path, args=command.args, env=command.env, keep_alive=False
    )
    return MCPToolset(transport, init_timeout=CONNECT_TIMEOUT)


async def discover_tools(command: Command) -> list[ToolInfo]:
    toolset = await make_toolset(command)
    try:
        async with asyncio.timeout(CONNECT_TIMEOUT):
            tools = await toolset.list_tools()
    except Exception as error:
        raise ValueError(
            "Could not list MCP tools. Check the arguments, environment, and whether the server uses stdio."
        ) from error
    return sorted(
        (
            ToolInfo(name=tool.name, description=tool.description or "")
            for tool in tools
        ),
        key=lambda tool: tool.name,
    )


def exposed_name(server_id: str, name: str) -> str:
    prefix = f"mcp_{server_id}_"
    limit = 64 - len(prefix)
    if len(name) <= limit and re.fullmatch(r"[A-Za-z0-9_-]+", name):
        return prefix + name
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", name)
    digest = sha256(name.encode()).hexdigest()[:12]
    return f"{prefix}{safe[: limit - len(digest) - 1]}_{digest}"


@dataclass
class PooledServer:
    """One live MCP server connection kept warm across turns until idle or invalidated."""

    server_id: str
    key: tuple[str, tuple[str, ...], tuple[tuple[str, str], ...]]
    toolset: MCPToolset[None]
    stack: AsyncExitStack
    tools: dict[str, ToolsetTool[None]] | None = None
    active_uses: int = 0
    retired: bool = False
    idle_timer: asyncio.TimerHandle | None = field(default=None, repr=False)

    def cancel_idle(self) -> None:
        if self.idle_timer is not None:
            self.idle_timer.cancel()
            self.idle_timer = None

    async def close(self) -> None:
        self.cancel_idle()
        try:
            await self.stack.aclose()
        except Exception:
            logger.debug("Ignoring close error for MCP server %s", self.server_id)


class ServerPool:
    """Own warm stdio MCP connections across turns, reaping them after an idle timeout."""

    def __init__(self, *, idle_timeout: float = IDLE_TIMEOUT):
        self.idle_timeout = idle_timeout
        self._entries: dict[str, PooledServer] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._closing_tasks: set[asyncio.Task[None]] = set()
        self._closed = False

    def _lock_for(self, server_id: str) -> asyncio.Lock:
        if (lock := self._locks.get(server_id)) is None:
            lock = asyncio.Lock()
            self._locks[server_id] = lock
        return lock

    def _schedule_close(self, entry: PooledServer) -> None:
        task = asyncio.create_task(entry.close())
        self._closing_tasks.add(task)
        task.add_done_callback(self._closing_tasks.discard)

    def _arm_idle(self, entry: PooledServer) -> None:
        entry.cancel_idle()
        if self._closed or entry.retired or entry.active_uses > 0:
            return
        loop = asyncio.get_running_loop()
        entry.idle_timer = loop.call_later(
            self.idle_timeout, self._expire, entry.server_id, entry
        )

    def _expire(self, server_id: str, entry: PooledServer) -> None:
        entry.idle_timer = None
        if entry.active_uses > 0 or self._entries.get(server_id) is not entry:
            return
        self._entries.pop(server_id, None)
        entry.retired = True
        self._schedule_close(entry)

    async def acquire(self, server: Server) -> PooledServer | None:
        """Return a live connection for `server`, starting one if needed, and mark it in use."""
        if self._closed:
            return None
        key = command_key(server)
        async with self._lock_for(server.id):
            if self._closed:
                return None
            existing = self._entries.get(server.id)
            if existing is not None and not existing.retired and existing.key == key:
                existing.cancel_idle()
                existing.active_uses += 1
                return existing
            if existing is not None:
                self._entries.pop(server.id, None)
                existing.retired = True
                if existing.active_uses == 0:
                    await existing.close()
            stack = AsyncExitStack()
            try:
                toolset = await make_toolset(server)
                async with asyncio.timeout(CONNECT_TIMEOUT):
                    await stack.enter_async_context(toolset)
            except Exception:
                await stack.aclose()
                logger.warning("Could not start MCP server %s", server.id)
                return None
            entry = PooledServer(
                server_id=server.id,
                key=key,
                toolset=toolset,
                stack=stack,
                active_uses=1,
            )
            self._entries[server.id] = entry
            return entry

    async def release(self, entry: PooledServer) -> None:
        entry.active_uses = max(0, entry.active_uses - 1)
        if entry.active_uses > 0:
            return
        if entry.retired or self._closed or self._entries.get(entry.server_id) is not entry:
            await entry.close()
            return
        self._arm_idle(entry)

    async def evict(self, server_id: str, entry: PooledServer | None = None) -> None:
        """Drop a server from the pool; close it now if idle, or when its active turn finishes."""
        async with self._lock_for(server_id):
            current = self._entries.get(server_id)
            if current is None or (entry is not None and current is not entry):
                return
            self._entries.pop(server_id, None)
            current.retired = True
            current.cancel_idle()
            if current.active_uses == 0:
                await current.close()

    async def close(self) -> None:
        self._closed = True
        entries = list(self._entries.values())
        self._entries.clear()
        for entry in entries:
            entry.retired = True
            entry.cancel_idle()
        await asyncio.gather(*(entry.close() for entry in entries), return_exceptions=True)
        if self._closing_tasks:
            await asyncio.gather(*list(self._closing_tasks), return_exceptions=True)


class SelectedTools(WrapperToolset[None]):
    def __init__(
        self,
        pool: ServerPool,
        entry: PooledServer,
        server: Server,
        selection: list[str],
    ):
        super().__init__(entry.toolset)
        self.pool = pool
        self.entry = entry
        self.names = {exposed_name(server.id, name): name for name in selection}

    async def get_tools(self, ctx: RunContext[None]) -> dict[str, ToolsetTool[None]]:
        if self.entry.tools is None:
            try:
                async with asyncio.timeout(CONNECT_TIMEOUT):
                    self.entry.tools = await self.wrapped.get_tools(ctx)
            except Exception:
                logger.warning(
                    "Could not list tools for MCP server %s", self.wrapped.label
                )
                await self.pool.evict(self.entry.server_id, self.entry)
                return {}
        tools = self.entry.tools
        return {
            alias: replace(
                tools[name],
                toolset=self,
                tool_def=replace(tools[name].tool_def, name=alias),
            )
            for alias, name in self.names.items()
            if name in tools
        }

    async def call_tool(
        self,
        name: str,
        tool_args: dict[str, Any],
        ctx: RunContext[None],
        tool: ToolsetTool[None],
    ) -> Any:
        original = self.names[name]
        try:
            return await self.wrapped.call_tool(
                original,
                tool_args,
                replace(ctx, tool_name=original),
                replace(tool, tool_def=replace(tool.tool_def, name=original)),
            )
        except ModelRetry, ToolFailed:
            raise
        except Exception:
            await self.pool.evict(self.entry.server_id, self.entry)
            raise ToolFailed(f"MCP tool {name} failed.") from None


class AgentServers(AbstractToolset[None]):
    id = None

    def __init__(
        self,
        settings: ServerSettings,
        agent: AgentName,
        pool: ServerPool | None = None,
    ):
        self.settings = settings
        self.agent = agent
        self.pool = pool or ServerPool()

    async def for_run(self, ctx: RunContext[None]) -> AbstractToolset[None]:
        return TurnServers(
            self.pool,
            [
                (server, selection)
                for server in self.settings.current.servers.values()
                if (selection := server.selections.get(self.agent))
            ],
        )

    async def get_tools(self, ctx: RunContext[None]) -> dict[str, ToolsetTool[None]]:
        return {}

    async def call_tool(
        self,
        name: str,
        tool_args: dict[str, Any],
        ctx: RunContext[None],
        tool: ToolsetTool[None],
    ) -> Any:
        raise ToolFailed(f"No MCP server offers {name}.")


class TurnServers(AbstractToolset[None]):
    id = None

    def __init__(
        self, pool: ServerPool, servers: Sequence[tuple[Server, list[str]]]
    ):
        self.pool = pool
        self.servers = servers
        self.borrowed: list[PooledServer] = []
        self.toolsets: CombinedToolset[None] = CombinedToolset([])

    async def __aenter__(self) -> Self:
        acquired = await asyncio.gather(
            *(self.pool.acquire(server) for server, _ in self.servers)
        )
        selected: list[SelectedTools] = []
        for (server, selection), entry in zip(self.servers, acquired, strict=True):
            if entry is not None:
                self.borrowed.append(entry)
                selected.append(SelectedTools(self.pool, entry, server, selection))
        self.toolsets = CombinedToolset(selected)
        return self

    async def __aexit__(self, *args: Any) -> None:
        borrowed, self.borrowed = self.borrowed, []
        await asyncio.gather(
            *(self.pool.release(entry) for entry in borrowed),
            return_exceptions=True,
        )

    async def get_tools(self, ctx: RunContext[None]) -> dict[str, ToolsetTool[None]]:
        return await self.toolsets.get_tools(ctx)

    async def call_tool(
        self,
        name: str,
        tool_args: dict[str, Any],
        ctx: RunContext[None],
        tool: ToolsetTool[None],
    ) -> Any:
        return await self.toolsets.call_tool(name, tool_args, ctx, tool)
