from functools import partial
from typing import Any

from .code_notebooks import CodeNotebookService
from .code_store import CodeNotebooks
from .contract import AGENTS, CODE_AGENTS
from .project_servers import ProjectServers
from .runtime import Runtime
from .service import MarimoService
from .store import Store
from .tools import VisualizerTools


async def activate(ctx: Any) -> None:
    """Wire the visualizer library, the marimo runtime, the agent tools and the frontend calls."""
    # Takes ownership of the data, so it comes before anything reads or changes it.
    runtime = Runtime(ctx.data_directory, partial(ctx.emit, "runtime-status"))
    ctx.cleanup(runtime.close)
    store = Store(ctx.data_directory)
    service = MarimoService(store, runtime, ctx.emit)
    servers = ProjectServers(
        ctx.data_directory,
        runtime,
        service.values,
        ctx.keep_alive,
        lambda: ctx.emit("servers-changed"),
    )
    # Cleanups run newest first, so the project servers stop before the runtime releases the data.
    ctx.cleanup(servers.close)
    notebooks = CodeNotebooks(store, ctx.data_directory)
    code = CodeNotebookService(ctx, service, notebooks, servers)
    service.projects, service.code = servers, code
    ctx.register_instructions(list(AGENTS), service.instructions)
    ctx.register_tools(list(AGENTS), VisualizerTools(service).create)
    ctx.register_instructions(list(CODE_AGENTS), service.code_instructions)
    ctx.register_tools(list(CODE_AGENTS), code.tools)
    ctx.on("session-deleted", code.delete_session)
    ctx.expose(service.request)
    await code.forget_deleted_sessions()
