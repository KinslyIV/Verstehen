"""The ASGI app: the private API and notebooks under a capability path on 127.0.0.2."""

import atexit
import os
import sys
import threading
from pathlib import Path

import marimo
import uvicorn
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

from . import virtual_files, widget_patches  # noqa: F401 (patches apply on import)
from .assets import page_assets
from .normalizer import normalize_source
from .perimeter import LocalPerimeter
from .private_api import HOST, TOKEN, health_endpoint, is_authorized, limited_json
from .sessions import SESSION_ID, Sessions
from .shutdown import serve_owned
from .validation import MAX_SOURCE_BYTES, validate
from .validators import Validators


def create_app(
    *, port, include_code, session_ttl, math_dir, capability, secret, validators
):
    """Writes into the working directory, where `notebooks/` must already exist."""
    data_dir = Path.cwd()
    admission = threading.BoundedSemaphore(2)

    def authorized(request):
        return is_authorized(request, secret)

    health = health_endpoint(secret, validators)
    sessions = Sessions()

    async def end_session(request):
        if not authorized(request):
            return JSONResponse({"ok": False}, status_code=403)
        session_id = request.path_params["session"]
        if not SESSION_ID.fullmatch(session_id):
            return JSONResponse({"error": "Not a session id"}, status_code=400)
        return JSONResponse({"closed": await sessions.end(session_id)})

    async def source_request(request):
        if not authorized(request):
            return JSONResponse({"ok": False}, status_code=403)
        if not admission.acquire(blocking=False):
            return JSONResponse(
                {"error": "Validation busy; retry shortly"},
                status_code=429,
                headers={"Retry-After": "1"},
            )
        try:
            data = await limited_json(request)
            if request.url.path.endswith("/normalize"):
                code, notices = normalize_source(data["code"])
                if len(code.encode()) > MAX_SOURCE_BYTES:
                    raise HTTPException(413, "Normalized notebook too large")
                return JSONResponse(dict(code=code, normalized=notices))
            return await validate(validators, request, data)
        except HTTPException as exc:
            return JSONResponse({"error": str(exc.detail)}, status_code=exc.status_code)
        except (ValueError, TypeError, SyntaxError, RecursionError) as exc:
            return JSONResponse({"error": str(exc)[:1500]}, status_code=400)
        finally:
            admission.release()

    assets = page_assets(math_dir, data_dir / "_lh_marimo_assets")
    asset_root, math_root = assets.asset_root, assets.math_root
    marimo_files, math_files = assets.marimo_files, assets.math_files

    bridge = Path(__file__).with_name("bridge.html").read_text(encoding="utf-8")
    notebooks = (
        marimo.create_asgi_app(
            quiet=True,
            include_code=include_code,
            session_ttl=session_ttl,
            show_tracebacks=True,
            html_head=bridge,
            asset_url=asset_root,
        )
        .with_dynamic_directory(
            path="/nb",
            directory=str(data_dir / "notebooks"),
            middleware=[sessions.keep],
        )
        .build()
    )
    private = Starlette(
        routes=[
            Route("/lh-api/health", health),
            Route("/lh-api/validate", source_request, methods=["POST"]),
            Route("/lh-api/normalize", source_request, methods=["POST"]),
            Route("/lh-api/end-session/{session}", end_session, methods=["POST"]),
            Mount(asset_root, app=marimo_files(immutable=False)),
            Mount(math_root, app=math_files(immutable=False)),
            Mount("/", app=notebooks),
        ]
    )
    # No bare-origin fallback: the capability guards every notebook HTTP/WS endpoint.
    app = Starlette(
        routes=[
            Mount(f"/r/{capability}", app=private),
            Mount(asset_root, app=marimo_files(immutable=True)),
            Mount(math_root, app=math_files(immutable=True)),
        ]
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST])
    return LocalPerimeter(app, origin=f"http://{HOST}:{port}")


def main(argv):
    port, include_code, session_ttl, math_dir, capability = argv
    from_environment = os.environ.pop("LH_MARIMO_CAPABILITY", "")
    if capability == "-":
        capability = from_environment
    secret = os.environ.pop("LH_MARIMO_SECRET", "")
    if not TOKEN.fullmatch(capability) or not TOKEN.fullmatch(secret):
        sys.exit("The capability and secret must be at least 32 hex characters")
    Path("notebooks").mkdir(exist_ok=True)
    validators = Validators()
    atexit.register(validators.shutdown)
    app = create_app(
        port=int(port),
        include_code=include_code == "true",
        session_ttl=int(session_ttl),
        math_dir=math_dir,
        capability=capability,
        secret=secret,
        validators=validators,
    )
    config = uvicorn.Config(
        app,
        host=HOST,
        port=int(port),
        log_level="warning",
        access_log=False,
        timeout_graceful_shutdown=2,
    )
    serve_owned(uvicorn.Server(config), validators, sys.stdin.buffer)
