from functools import partial
from typing import Any

from .contract import AGENTS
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
    ctx.register_instructions(list(AGENTS), service.instructions)
    ctx.register_tools(list(AGENTS), VisualizerTools(service).create)
    ctx.expose(service.request)
