"""The server for one project's notebooks: each notebook sits behind its own private path.
It runs in the project's environment, with the project on the import path and no offline guard."""

import hmac
import os
import sys
import threading
import time
from pathlib import Path

import marimo
import uvicorn
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route

from .assets import page_assets
from .perimeter import LocalPerimeter
from .private_api import HOST, TOKEN, health_endpoint, is_authorized, limited_json
from .shutdown import serve_owned
from .validation import validate
from .validators import Validators

NOTEBOOKS = "/n/"


class NotebookActivity:
    """How many notebook pages hold a connection open, and when one last did anything."""

    def __init__(self):
        self.open = 0
        self.last = time.monotonic()

    def touch(self):
        self.last = time.monotonic()

    def idle_seconds(self):
        return 0 if self.open else round(time.monotonic() - self.last)


class Notebooks:
    """Serves each published notebook at `/n/<token>/`; an unknown token is a plain 404."""

    def __init__(self, build, activity):
        self.build = build
        self.activity = activity
        self.apps = {}

    def publish(self, token, path):
        self.apps[token] = self.build(token, path)
        self.activity.touch()

    def unpublish(self, token):
        self.apps.pop(token, None)

    def find(self, candidate):
        found = None
        for token, app in self.apps.items():
            if hmac.compare_digest(token.encode(), candidate.encode()):
                found = app
        return found

    async def __call__(self, scope, receive, send):
        app = self.find(scope["path"][len(NOTEBOOKS) :].split("/", 1)[0])
        if app is None:
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            return await Response(status_code=404)(scope, receive, send)
        self.activity.touch()
        if scope["type"] != "websocket":
            return await app(scope, receive, send)
        self.activity.open += 1
        try:
            await app(scope, receive, send)
        finally:
            self.activity.open -= 1
            self.activity.touch()


class WithNotebooks:
    """Sends `/n/...` to the notebooks and everything else to the private API and assets."""

    def __init__(self, app, notebooks):
        self.app, self.notebooks = app, notebooks

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and scope["path"].startswith(
            NOTEBOOKS
        ):
            return await self.notebooks(scope, receive, send)
        return await self.app(scope, receive, send)


def create_app(
    *,
    port,
    include_code,
    session_ttl,
    math_dir,
    capability,
    secret,
    validators,
    scratch,
    copies,
):
    """`copies` is the only folder a notebook may be published from."""
    assets = page_assets(math_dir, scratch)
    activity = NotebookActivity()
    admission = threading.BoundedSemaphore(2)

    def build(token, path):
        return (
            marimo.create_asgi_app(
                quiet=True,
                include_code=include_code,
                session_ttl=session_ttl,
                show_tracebacks=True,
                asset_url=assets.asset_root,
            )
            .with_app(path=f"{NOTEBOOKS}{token}", root=str(path))
            .build()
        )

    notebooks = Notebooks(build, activity)

    async def check(request):
        if not is_authorized(request, secret):
            return JSONResponse({"ok": False}, status_code=403)
        if not admission.acquire(blocking=False):
            return JSONResponse(
                {"error": "Validation busy; retry shortly"},
                status_code=429,
                headers={"Retry-After": "1"},
            )
        try:
            data = await limited_json(request)
            return await validate(validators, request, data, project=True)
        except HTTPException as exc:
            return JSONResponse({"error": str(exc.detail)}, status_code=exc.status_code)
        except (ValueError, TypeError, SyntaxError, RecursionError) as exc:
            return JSONResponse({"error": str(exc)[:1500]}, status_code=400)
        finally:
            admission.release()

    async def publish(request):
        if not is_authorized(request, secret):
            return JSONResponse({"ok": False}, status_code=403)
        data = await request.json()
        token, path = data.get("token"), Path(str(data.get("path"))).resolve()
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            return JSONResponse({"error": "Invalid token"}, status_code=400)
        if not path.is_file() or path.parent != copies:
            return JSONResponse({"error": "Unknown notebook copy"}, status_code=400)
        notebooks.publish(token, path)
        return JSONResponse({"ok": True})

    async def unpublish(request):
        if not is_authorized(request, secret):
            return JSONResponse({"ok": False}, status_code=403)
        notebooks.unpublish(str((await request.json()).get("token")))
        return JSONResponse({"ok": True})

    def status(request):
        if not is_authorized(request, secret):
            return JSONResponse({"ok": False}, status_code=403)
        return JSONResponse(
            {"open": activity.open, "idleSeconds": activity.idle_seconds()}
        )

    private = Starlette(
        routes=[
            Route("/lh-api/health", health_endpoint(secret, validators)),
            Route("/lh-api/status", status),
            Route("/lh-api/validate", check, methods=["POST"]),
            Route("/lh-api/publish", publish, methods=["POST"]),
            Route("/lh-api/unpublish", unpublish, methods=["POST"]),
        ]
    )
    app = Starlette(
        routes=[
            Mount(f"/r/{capability}", app=private),
            Mount(assets.asset_root, app=assets.marimo_files(immutable=True)),
            Mount(assets.math_root, app=assets.math_files(immutable=True)),
        ]
    )
    guarded = TrustedHostMiddleware(WithNotebooks(app, notebooks), allowed_hosts=[HOST])
    return LocalPerimeter(guarded, origin=f"http://{HOST}:{port}")


def main(argv):
    """`PORT INCLUDE_CODE TTL MATH_DIR PROJECT SCRATCH COPIES`; the secrets come by environment."""
    port, include_code, session_ttl, math_dir, project, scratch, copies = argv
    capability = os.environ.pop("LH_MARIMO_CAPABILITY", "")
    secret = os.environ.pop("LH_MARIMO_SECRET", "")
    if not TOKEN.fullmatch(capability) or not TOKEN.fullmatch(secret):
        sys.exit("The capability and secret must be at least 32 hex characters")
    sys.path.insert(0, project)
    scratch_directory = Path(scratch)
    scratch_directory.mkdir(parents=True, exist_ok=True)
    validators = Validators(Path(project))
    app = create_app(
        port=int(port),
        include_code=include_code == "true",
        session_ttl=int(session_ttl),
        math_dir=math_dir,
        capability=capability,
        secret=secret,
        validators=validators,
        scratch=scratch_directory,
        copies=Path(copies).resolve(),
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
