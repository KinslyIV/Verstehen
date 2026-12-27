"""The ASGI app: the private API and notebooks under a capability path on 127.0.0.2."""

import asyncio
import atexit
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
from importlib.metadata import distributions
from pathlib import Path

import marimo
import uvicorn
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

from . import virtual_files, widget_patches  # noqa: F401 (patches apply on import)
from .assets import SharedStatic, localized_scripts
from .normalizer import normalize_source
from .perimeter import LocalPerimeter
from .shutdown import serve_owned
from .validation import MAX_SOURCE_BYTES, validate
from .validators import Validators

# A loopback address apart from the desktop's, whose cookie must not reach notebooks.
HOST = "127.0.0.2"
TOKEN = re.compile(r"[0-9a-f]{32,}")


def installed_packages():
    return sorted({name.lower() for d in distributions() if (name := d.name)})


async def limited_json(request):
    limit = MAX_SOURCE_BYTES * 6 + 4096

    async def read():
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > limit:
                raise HTTPException(413, "Validation body too large")
            body.extend(chunk)
        data = json.loads(body)
        code = data.get("code") if isinstance(data, dict) else None
        if not isinstance(code, str):
            raise ValueError("Expected notebook source")
        if len(code.encode()) > MAX_SOURCE_BYTES:
            raise HTTPException(413, "Notebook too large")
        return data

    try:
        return await asyncio.wait_for(read(), timeout=10)
    except asyncio.TimeoutError:
        raise HTTPException(408, "Validation body timed out")


def create_app(
    *, port, include_code, session_ttl, math_dir, capability, secret, validators
):
    """Writes into the working directory, where `notebooks/` must already exist."""
    data_dir = Path.cwd()
    packages = installed_packages()
    admission = threading.BoundedSemaphore(2)

    def authorized(request):
        sent = request.headers.get("x-lh-secret", "").encode()
        return hmac.compare_digest(sent, secret.encode())

    def health(request):
        nonlocal packages
        if request.query_params.get("refresh") == "1":
            packages = installed_packages()
        state = dict(
            ok=True,
            marimoVersion=marimo.__version__,
            packages=packages,
            pid=os.getpid(),
        )
        if authorized(request):
            state.update(
                validatorCount=len(validators.active),
                standbyPid=validators.standby_pid(),
            )
        instance = hashlib.sha256(secret.encode()).hexdigest()
        return JSONResponse(state, headers={"X-LH-Instance": instance})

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

    # A tag per run, so a browser never mixes cached files of two installations.
    tag = f"{marimo.__version__}-{secrets.token_hex(6)}"
    asset_root, math_root = f"/lh-assets/marimo-{tag}", f"/lh-assets/math-{tag}"
    static_dir = Path(marimo.__file__).parent / "_static"
    replaced = localized_scripts(static_dir, data_dir / "_lh_marimo_assets", math_root)

    def marimo_files(immutable):
        return SharedStatic(static_dir, immutable=immutable, replaced=replaced)

    def math_files(immutable):
        return SharedStatic(math_dir, immutable=immutable, check_dir=False)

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
        .with_dynamic_directory(path="/nb", directory=str(data_dir / "notebooks"))
        .build()
    )
    private = Starlette(
        routes=[
            Route("/lh-api/health", health),
            Route("/lh-api/validate", source_request, methods=["POST"]),
            Route("/lh-api/normalize", source_request, methods=["POST"]),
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
