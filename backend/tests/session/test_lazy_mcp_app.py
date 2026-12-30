import asyncio
import gc
import threading
import weakref
from contextlib import asynccontextmanager

import httpx2 as httpx
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from verstehen.api.mcp import LazyMcpApp
from verstehen.session.antigravity_mcp import (
    ANTIGRAVITY_MCP_PATH,
    antigravity_mcp_app,
    current_tools,
)


@asynccontextmanager
async def client_for(app: LazyMcpApp):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://127.0.0.1:8765"
    ) as client:
        yield client


class TurnTools:
    def mcp_tools(self):
        return []

    async def mcp_call(self, name, arguments):
        raise AssertionError("No tool is called")


def pong_app(lifespan=None) -> Starlette:
    async def ping(request):
        return PlainTextResponse("pong")

    return Starlette(routes=[Route("/", ping)], lifespan=lifespan)


def test_concurrent_first_requests_share_one_build_off_the_event_loop():
    async def scenario():
        release = threading.Event()
        released_in_time: list[bool] = []

        def factory() -> Starlette:
            released_in_time.append(release.wait(5))
            return pong_app()

        app = LazyMcpApp(factory)
        async with client_for(app) as client:
            requests = [asyncio.create_task(client.get("/")) for _ in range(2)]
            asyncio.get_running_loop().call_soon(release.set)
            responses = await asyncio.gather(*requests)
        await app.close()
        assert [response.text for response in responses] == ["pong", "pong"]
        assert released_in_time == [True], "the loop was blocked or built twice"

    asyncio.run(scenario())


def test_the_first_requests_tools_are_released_while_the_mcp_app_stays_open():
    async def scenario():
        app = LazyMcpApp(antigravity_mcp_app)
        tools = TurnTools()
        released = weakref.ref(tools)
        async with client_for(app) as client:
            with current_tools.set(tools):
                response = await client.post(
                    ANTIGRAVITY_MCP_PATH,
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                    headers={"Accept": "application/json, text/event-stream"},
                )
            assert response.status_code == 200, response.text
        del tools
        try:
            for _ in range(50):
                await asyncio.sleep(0.01)
                gc.collect()
                if released() is None:
                    break
            assert released() is None
        finally:
            await app.close()

    asyncio.run(scenario())
