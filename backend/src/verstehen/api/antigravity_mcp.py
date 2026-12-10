from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from verstehen.api.access import extract_bearer_token
from verstehen.session.antigravity_mcp import current_tools


class AntigravityMcpEndpoint:
    """Serve `app.state.antigravity_mcp` to the `agy` process of a running Chat turn, by its token.
    The server is stateless, so only POST is served.
    """

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        app = scope["app"]
        token = extract_bearer_token(Request(scope))
        tools = (
            None
            if token is None
            else app.state.antigravity_service.tools_for_token(token)
        )
        if tools is None:
            denial = JSONResponse(
                {"error": "A running Antigravity turn's token is required."},
                status_code=401,
                headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
            )
            await denial(scope, receive, send)
            return
        if scope["method"] != "POST":
            refusal = JSONResponse(
                {"error": "Only POST is supported."},
                status_code=405,
                headers={"Allow": "POST"},
            )
            await refusal(scope, receive, send)
            return
        current_tools.set(tools)
        await app.state.antigravity_mcp(scope, receive, send)
