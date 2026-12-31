"""The server for one project's notebooks: each notebook sits behind its own private path.
It runs in the project's environment, with the project on the import path and no offline guard."""

import asyncio
import contextlib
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
GROUPS = "validator-groups"


class NotebookActivity:
    """How many notebook pages hold a connection open, how many checks run, and when
    anything last happened."""

    def __init__(self):
        self.open = 0
        self.busy = 0
        self.last = time.monotonic()

    def touch(self):
        self.last = time.monotonic()

    def idle_seconds(self):
        return 0 if self.open or self.busy else round(time.monotonic() - self.last)


class Served:
    """One published revision: its app, its sessions and its open websocket tasks."""

    def __init__(self, path, app, sessions):
        self.path = path
        self.app = app
        self.sessions = sessions
        self.sockets = set()
        self.retired = False

    async def retire(self):
        """Close its connections and end its sessions, so pages reconnect to what replaces it."""
        self.retired = True
        sockets = list(self.sockets)
        for task in sockets:
            task.cancel()
        await asyncio.gather(*sockets, return_exceptions=True)
        with contextlib.suppress(Exception):
            await self.sessions.shutdown()


class Notebooks:
    """Serves each published notebook at `/n/<token>/`; an unknown token is a plain 404."""

    def __init__(self, build, activity):
        self.build = build
        self.activity = activity
        self.served = {}

    async def publish(self, token, path):
        """Serve `path` at the token; the same revision again changes nothing."""
        self.activity.touch()
        current = self.served.get(token)
        if current is not None and current.path == path:
            return
        self.served[token] = self.build(path, token)
        if current is not None:
            await current.retire()

    async def unpublish(self, token):
        current = self.served.pop(token, None)
        if current is not None:
            await current.retire()

    def find(self, candidate):
        found = None
        for token, served in self.served.items():
            if hmac.compare_digest(token.encode(), candidate.encode()):
                found = served
        return found

    async def __call__(self, scope, receive, send):
        served = self.find(scope["path"][len(NOTEBOOKS) :].split("/", 1)[0])
        if served is None:
            if scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            return await Response(status_code=404)(scope, receive, send)
        self.activity.touch()
        if scope["type"] != "websocket":
            return await served.app(scope, receive, send)
        self.activity.open += 1
        try:
            await self.serve_socket(served, scope, receive, send)
        finally:
            self.activity.open -= 1
            self.activity.touch()

    async def serve_socket(self, served, scope, receive, send):
        """Run the page's websocket; when its notebook is retired, end it with a restart code."""
        closed = False

        async def tracking(message):
            nonlocal closed
            closed = closed or message["type"] == "websocket.close"
            await send(message)

        task = asyncio.ensure_future(served.app(scope, receive, tracking))
        served.sockets.add(task)
        try:
            await task
        except asyncio.CancelledError:
            if not served.retired:
                raise
        finally:
            served.sockets.discard(task)
        if served.retired and not closed:
            with contextlib.suppress(Exception):
                await send({"type": "websocket.close", "code": 1012})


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

    def build(path, token):
        sessions = []

        def keep_sessions(app):
            sessions.append(app.state.session_manager)
            return app

        app = (
            marimo.create_asgi_app(
                quiet=True,
                include_code=include_code,
                session_ttl=session_ttl,
                show_tracebacks=True,
                asset_url=assets.asset_root,
            )
            .with_app(
                path=f"{NOTEBOOKS}{token}", root=str(path), middleware=[keep_sessions]
            )
            .build()
        )
        return Served(path, app, sessions[0])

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
        activity.busy += 1
        try:
            data = await limited_json(request)
            return await validate(validators, request, data, project=True)
        except HTTPException as exc:
            return JSONResponse({"error": str(exc.detail)}, status_code=exc.status_code)
        except (ValueError, TypeError, SyntaxError, RecursionError) as exc:
            return JSONResponse({"error": str(exc)[:1500]}, status_code=400)
        finally:
            activity.busy -= 1
            activity.touch()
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
        await notebooks.publish(token, path)
        return JSONResponse({"ok": True})

    async def unpublish(request):
        if not is_authorized(request, secret):
            return JSONResponse({"ok": False}, status_code=403)
        await notebooks.unpublish(str((await request.json()).get("token")))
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
    validators = Validators(Path(project), scratch_directory / GROUPS)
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
