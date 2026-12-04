"""Minimal FastAPI runner for the Wails v3 WebKitGTK 6.0 experiment."""

import asyncio
import hmac
import logging
import os
import secrets
import socket
import sys

import uvicorn
from fastapi import Request
from starlette.responses import JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from verstehen.app import create_app
from verstehen.cli import (
    GRACEFUL_SHUTDOWN_SECONDS,
    SidecarServer,
    bind_listener,
    configure_logging,
)
from verstehen.config import TOKEN_COOKIE, load_settings
from verstehen.desktop.server import PREFERRED_PORT, spa_directory


def _bind_loopback() -> socket.socket:
    """Bind the preferred port so localStorage stays stable, or any free port."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        try:
            bind_listener(listener, "127.0.0.1", PREFERRED_PORT)
        except OSError:
            bind_listener(listener, "127.0.0.1", 0)
    except OSError:
        listener.close()
        raise
    return listener


async def _run() -> None:
    token = os.environ.get("VERSTEHEN_WAILS_TOKEN") or secrets.token_hex(32)
    boot_token = os.environ.get("VERSTEHEN_WAILS_BOOT") or ""
    if not boot_token:
        raise ValueError("VERSTEHEN_WAILS_BOOT must be set.")
    spa_dir = spa_directory()
    if not (spa_dir / "index.html").is_file():
        raise FileNotFoundError(
            f"Built SPA not found at {spa_dir}. Run `npm run build --prefix app` first."
        )

    with _bind_loopback() as listener:
        port = listener.getsockname()[1]
        settings = load_settings(
            host="127.0.0.1",
            port=port,
            desktop_token=token,
            spa_dir=spa_dir,
        )
        configure_logging(settings)
        logging.getLogger(__name__).info(
            "Starting mode=wails-experiment data_dir=%s port=%s",
            settings.data_dir,
            port,
        )
        app = create_app(settings)
        consumed = False

        async def wails_boot(request: Request) -> Response:
            nonlocal consumed
            candidate = request.query_params.get("t", "")
            if consumed or not hmac.compare_digest(candidate, boot_token):
                return JSONResponse({"error": "Invalid boot token."}, status_code=403)
            consumed = True
            response = RedirectResponse(url="/", status_code=302)
            response.set_cookie(
                key=TOKEN_COOKIE,
                value=token,
                httponly=True,
                samesite="strict",
                path="/",
            )
            return response

        app.router.routes.insert(0, Route("/_wails/boot", endpoint=wails_boot))
        config = uvicorn.Config(
            app,
            host=settings.host,
            port=settings.port,
            log_config=None,
            proxy_headers=False,
            timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
        )
        server = SidecarServer(config)
        await server.serve(sockets=[listener])
        if not server.started:
            raise RuntimeError("The Wails experiment backend failed to start.")


def main() -> None:
    os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
    try:
        asyncio.run(_run())
    except Exception as error:
        print(str(error), file=sys.stderr, flush=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
