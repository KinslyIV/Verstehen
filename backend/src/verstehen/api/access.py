import hmac
import ipaddress
from urllib.parse import urlsplit

from starlette.requests import HTTPConnection, Request
from starlette.responses import JSONResponse
from starlette.websockets import WebSocket

from verstehen.config import TOKEN_COOKIE, Settings, code_token
from verstehen.session.antigravity_mcp import ANTIGRAVITY_MCP_PATH
from verstehen.session.files import FILES_UNAVAILABLE
from verstehen.store.devices import DevicesStore
from verstehen.terminal.code_agent import AGENT_TURN_PATH, CODE_MCP_PATH

SERVER_EXEMPT_PATHS = {"/api/health", "/api/auth/pair"}
CODE_PATH_PREFIXES = ("/api/code", "/api/terminal", "/api/terminals")
AGENT_PATHS = (CODE_MCP_PATH, AGENT_TURN_PATH, ANTIGRAVITY_MCP_PATH)
FILES_PATH_PREFIX = "/api/files"
# Routes for external agents, which hold the backend's client token and no window cookie.
EXTERNAL_PATH_PREFIX = "/api/code/external/"
CLIENT_PATHS = {"/api/health"}
CODE_UNAVAILABLE = "Code sessions are only available in the desktop app."


def is_code_path(path: str) -> bool:
    return any(
        path == prefix or path.startswith(f"{prefix}/") for prefix in CODE_PATH_PREFIXES
    )


def is_files_path(path: str) -> bool:
    return path == FILES_PATH_PREFIX or path.startswith(f"{FILES_PATH_PREFIX}/")


def is_agent_path(path: str) -> bool:
    """The routes a Code agent pane calls with its own token instead of the window's cookie."""
    return path in AGENT_PATHS


def cookie_token_matches(cookie: str, token: str | None) -> bool:
    return token is not None and hmac.compare_digest(cookie.encode(), token.encode())


def external_client_allowed(request: Request, settings: Settings) -> bool:
    """Whether this is an external client, with its token, on a route that is open to it."""
    path = request.url.path
    if settings.client_token is None or not (
        path.startswith(EXTERNAL_PATH_PREFIX) or path in CLIENT_PATHS
    ):
        return False
    token = extract_bearer_token(request)
    return token is not None and hmac.compare_digest(
        token.encode(), settings.client_token.encode()
    )


def extract_bearer_token(request: Request) -> str | None:
    """Extract a bearer token from Authorization or x-verstehen-token."""
    authorization = request.headers.get("authorization")
    if authorization is not None:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            return value.strip()
        return None
    token = request.headers.get("x-verstehen-token", "").strip()
    return token or None


async def authenticate_server_request(
    request: Request, devices_store: DevicesStore
) -> JSONResponse | None:
    """Verify a server-mode bearer token, recording the device on the request."""
    if request.url.path in SERVER_EXEMPT_PATHS:
        return None
    token = extract_bearer_token(request)
    device = await devices_store.verify(token) if token else None
    if device is None:
        return JSONResponse(
            {"error": "Server API access requires a valid device bearer token."},
            status_code=401,
            headers={
                "WWW-Authenticate": "Bearer",
                "Cache-Control": "no-store",
            },
        )
    request.state.device_id = device.id
    await devices_store.touch_last_seen(device.id)
    return None


def addressed_origin(connection: HTTPConnection) -> tuple[str, str] | None:
    """Return the normalized Host hostname and HTTP origin, or None for an invalid Host."""
    host = connection.headers.get("host")
    if not host:
        return None
    scheme = {"ws": "http", "wss": "https"}.get(
        connection.url.scheme, connection.url.scheme
    )
    try:
        url = urlsplit(f"{scheme}://{host}")
        hostname = url.hostname
        port = url.port
        if (
            not hostname
            or url.username is not None
            or url.password is not None
            or url.path not in ("", "/")
            or url.query
            or url.fragment
        ):
            return None
        hostname = hostname.lower()
        authority = f"[{hostname}]" if ":" in hostname else hostname
        if port is not None and port != (443 if scheme == "https" else 80):
            authority += f":{port}"
        return hostname, f"{scheme}://{authority}"
    except ValueError:
        return None


def host_allowed(hostname: str, settings: Settings) -> bool:
    """Allow localhost names, any IP address, and explicitly configured hostnames."""
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return True
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        return hostname in settings.allowed_hosts


def loopback_host(hostname: str) -> bool:
    if hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def demo_link_allowed(request: Request, settings: Settings) -> bool:
    """Whether a demo's browser link may be served: where Code sessions exist, to a loopback Host.
    The link's token is the only credential; the window cookie plays no part.
    """
    addressed = addressed_origin(request)
    return (
        code_token(settings) is not None
        and addressed is not None
        and loopback_host(addressed[0])
    )


def code_request_refusal(
    request: Request, settings: Settings
) -> tuple[int, str] | None:
    """Return (status, reason) for a Code or terminal request the launch mode does not allow."""
    return trusted_window_refusal(
        request,
        settings,
        CODE_UNAVAILABLE,
        "Code sessions require the trusted Verstehen window.",
    )


def files_request_refusal(
    request: Request, settings: Settings
) -> tuple[int, str] | None:
    """Return (status, reason) for a session-files request the launch mode does not allow."""
    return trusted_window_refusal(
        request,
        settings,
        FILES_UNAVAILABLE,
        "Session files require the trusted Verstehen window.",
    )


def trusted_window_refusal(
    request: Request, settings: Settings, unavailable: str, forbidden: str
) -> tuple[int, str] | None:
    token = code_token(settings)
    if token is None:
        return 404, unavailable
    if not cookie_token_matches(request.cookies.get(TOKEN_COOKIE, ""), token):
        return 403, forbidden
    return None


def request_refusal(request: Request, settings: Settings) -> str | None:
    """Return an access-denial reason, or None when the launch mode permits the request."""
    if settings.desktop:
        supplied = (
            request.cookies.get(TOKEN_COOKIE, ""),
            request.headers.get("x-verstehen-token", ""),
        )
        if not settings.token or not any(
            hmac.compare_digest(value.encode(), settings.token.encode())
            for value in supplied
        ):
            return "Desktop API access requires the trusted Verstehen window."
        return None
    addressed = addressed_origin(request)
    if addressed is None or not host_allowed(addressed[0], settings):
        return (
            "This host name is not allowed. Use localhost or an IP address, "
            "or add the name to VERSTEHEN_ALLOWED_HOSTS."
        )
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return None
    site = request.headers.get("sec-fetch-site")
    origin = request.headers.get("origin")
    if (site is not None and site != "same-origin") or (
        origin is not None and origin != addressed[1]
    ):
        return "Cross-site requests to the Verstehen API are not allowed."
    return None


def websocket_refusal(
    websocket: WebSocket, settings: Settings
) -> tuple[int, str] | None:
    """Return (status, reason) for a rejected WebSocket upgrade, or None when allowed."""
    token = code_token(settings)
    if token is None:
        return 404, CODE_UNAVAILABLE
    if not cookie_token_matches(websocket.cookies.get(TOKEN_COOKIE, ""), token):
        return 403, "Code sessions require the trusted Verstehen window."
    addressed = addressed_origin(websocket)
    if addressed is None or (
        not settings.desktop and not host_allowed(addressed[0], settings)
    ):
        return (
            403,
            "This host name is not allowed. Use localhost or an IP address, "
            "or add the name to VERSTEHEN_ALLOWED_HOSTS.",
        )
    origin = websocket.headers.get("origin")
    if not origin or origin != addressed[1]:
        return 403, "Cross-site requests to the Verstehen API are not allowed."
    return None


async def deny_websocket(websocket: WebSocket, status_code: int, message: str) -> None:
    """Refuse a WebSocket before accept() via HTTP denial response or close fallback."""
    response = JSONResponse(
        {"error": message},
        status_code=status_code,
        headers={"Cache-Control": "no-store"},
    )
    if "websocket.http.response" in (websocket.scope.get("extensions") or {}):
        await websocket.send_denial_response(response)
    else:
        await websocket.close(code=1008)
