from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from verstehen.api.access import extract_bearer_token

CODE_MCP_PATH = "/api/code/mcp"


class CodeMcpEndpoint:
    """Serve `app.state.code_mcp` to a request carrying the token of a running agent pane.
    The server is stateless, so it has no standalone stream or session to delete: other methods are 405.
    """

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        app = scope["app"]
        token = extract_bearer_token(Request(scope))
        if token is None or app.state.terminal_service.pane_for_token(token) is None:
            denial = JSONResponse(
                {"error": "A running Code agent pane's token is required."},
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
        await app.state.code_mcp(scope, receive, send)
