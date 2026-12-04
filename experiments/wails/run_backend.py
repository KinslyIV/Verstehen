"""Minimal FastAPI runner for the Wails v3 WebKitGTK 6.0 experiment."""

import asyncio
import hmac
import logging
import os
import secrets
import socket
import sys

import httpx2
import uvicorn
from fastapi import Request
from pydantic import TypeAdapter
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
from verstehen.jobs.workers.headless import DemoRunResult


class PickerUnavailable(Exception):
    """The Wails native picker could not return a selection."""


_PATHS = TypeAdapter(list[str])


class WailsPickers:
    """Call the window's native dialogs over its private Unix socket."""

    def __init__(self, path: str) -> None:
        self.path = path

    async def files(self) -> list[str]:
        return await self._pick("files")

    async def folder(self) -> str | None:
        paths = await self._pick("folder")
        return paths[0] if paths else None

    async def _pick(self, kind: str) -> list[str]:
        try:
            async with httpx2.AsyncClient(
                transport=httpx2.AsyncHTTPTransport(uds=self.path),
                timeout=httpx2.Timeout(5.0, read=None),
                trust_env=False,
            ) as client:
                response = await client.post(f"http://localhost/{kind}")
                response.raise_for_status()
                return _PATHS.validate_json(response.content)
        except (httpx2.HTTPError, ValueError) as error:
            raise PickerUnavailable from error


class WailsDemoRunner:
    """Ask the Wails shell to check a draft in WebKitGTK."""

    def __init__(self, path: str | None) -> None:
        self.path = path

    async def __call__(self, html: str, probe: str | None = None) -> DemoRunResult:
        if not self.path:
            raise RuntimeError("The Wails demo checker connection is unavailable.")
        try:
            async with httpx2.AsyncClient(
                transport=httpx2.AsyncHTTPTransport(uds=self.path),
                timeout=httpx2.Timeout(5.0, read=35.0),
                trust_env=False,
            ) as client:
                response = await client.post(
                    "http://localhost/demo", json={"html": html, "probe": probe}
                )
                response.raise_for_status()
                return DemoRunResult.model_validate_json(response.content)
        except (httpx2.HTTPError, ValueError) as error:
            raise RuntimeError("The WebKitGTK demo checker could not run.") from error


async def picker_error(_request: Request, _error: Exception) -> JSONResponse:
    return JSONResponse({"error": "The native picker is unavailable."}, status_code=503)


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
        socket_path = os.environ.get("VERSTEHEN_WAILS_PICKER_SOCKET")
        pickers = WailsPickers(socket_path) if socket_path else None
        app = create_app(
            settings,
            demo_runner=WailsDemoRunner(socket_path),
            folder_picker=pickers.folder if pickers else None,
            file_picker=pickers.files if pickers else None,
        )
        app.add_exception_handler(PickerUnavailable, picker_error)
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
