import argparse
import asyncio
import json
import logging
import os
import socket
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn

from verstehen.arguments import parse_arguments
from verstehen.config import Settings, load_settings, resolve_data_dir
from verstehen.jobs.workers.headless import DemoRunner
from verstehen.store.database import DATABASE_FILE, open_database
from verstehen.store.devices import DevicesStore
from verstehen.store.migrate import migrate
from verstehen.terminal.folder_picker import FilePicker, FolderPicker, NotePicker


def configure_logging(settings: Settings) -> None:
    """Send application and server logs to a rotating file in the data directory."""
    directory = settings.data_dir / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        directory / "verstehen.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True


class VerstehenServer(uvicorn.Server):
    """Close long-lived streams and terminals before uvicorn waits for connections to drain.
    Once listening, it tells terminals and Antigravity the port their agents call back on.
    """

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        terminal_service = getattr(
            getattr(self.config.app, "state", None), "terminal_service", None
        )
        antigravity_service = getattr(
            getattr(self.config.app, "state", None), "antigravity_service", None
        )
        if self.started and sockets:
            port = sockets[0].getsockname()[1]
            if terminal_service is not None:
                terminal_service.set_api_port(port)
            if antigravity_service is not None:
                antigravity_service.set_api_port(port, self.config.host)

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        app = self.config.app
        state = getattr(app, "state", None)
        notifications = getattr(state, "notifications", None)
        if notifications is not None:
            notifications.close()
        terminal_service = getattr(state, "terminal_service", None)
        if terminal_service is not None:
            await terminal_service.close_all()
        await super().shutdown(sockets=sockets)


class SidecarServer(VerstehenServer):
    """An API server that announces its listening port on stdout."""

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        """Start listening, then emit the one-line JSON port handshake."""
        await super().startup(sockets=sockets)
        if self.started and sockets:
            port = sockets[0].getsockname()[1]
            logging.getLogger(__name__).info(
                "Listening on %s:%s", self.config.host, port
            )
            print(json.dumps({"port": port}), flush=True)


GRACEFUL_SHUTDOWN_SECONDS = 5


def bind_listener(listener: socket.socket, host: str, port: int) -> None:
    """Bind so a restart is not blocked by TIME_WAIT sockets left on the port."""
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((host, port))


def uvicorn_config(
    settings: Settings,
    demo_runner: DemoRunner | None = None,
    folder_picker: FolderPicker | None = None,
    file_picker: FilePicker | None = None,
    note_picker: NotePicker | None = None,
) -> uvicorn.Config:
    """Configure uvicorn for the application; the caller supplies the listening socket."""
    from verstehen.app import create_app

    return uvicorn.Config(
        create_app(settings, demo_runner, folder_picker, file_picker, note_picker),
        host=settings.host,
        port=settings.port,
        log_config=None,
        proxy_headers=False,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
    )


async def serve(settings: Settings) -> None:
    """Run the API server until it is told to exit."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        bind_listener(listener, settings.host, settings.port)
        server = SidecarServer(uvicorn_config(settings))
        await server.serve(sockets=[listener])
        if not server.started:
            raise RuntimeError("The sidecar failed to start; see verstehen.log.")


async def mint_device_token(device_name: str, data_dir: Path) -> dict[str, str]:
    """Migrate the database, create a device record, and return its id and token."""
    cleaned = device_name.strip()
    if not cleaned:
        raise ValueError("Device name must not be empty.")
    data_dir.mkdir(parents=True, exist_ok=True)
    async with open_database(data_dir / DATABASE_FILE) as database:
        await migrate(database)
        device, token = await DevicesStore(database).create(cleaned, manages_files=True)
    return {"device_id": device.id, "token": token}


async def authorize_laptop(device_id: str, data_dir: Path) -> None:
    async with open_database(data_dir / DATABASE_FILE) as database:
        await migrate(database)
        if not await DevicesStore(database).authorize_laptop(device_id):
            raise ValueError("No active pairing has that device ID.")


def main(arguments: argparse.Namespace | None = None) -> None:
    """Load launch settings and run the sidecar or CLI subcommand, parsing sys.argv unless given."""
    arguments = arguments or parse_arguments()
    os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
    if arguments.self_check:
        from verstehen.self_check import run_self_check

        raise SystemExit(0 if run_self_check() else 1)
    if arguments.command == "import-learnharness":
        from verstehen.lh_import.run import import_learnharness

        try:
            settings = load_settings(create_data_dir=False)
        except (ValueError, OSError) as error:
            print(str(error), file=sys.stderr)
            raise SystemExit(1) from None
        raise SystemExit(
            import_learnharness(arguments.folder, settings, dry_run=arguments.dry_run)
        )
    if arguments.command == "desktop":
        from verstehen.desktop.shell import run_desktop

        raise SystemExit(run_desktop())
    if arguments.command == "authorize-laptop":
        try:
            asyncio.run(authorize_laptop(arguments.device_id, resolve_data_dir()))
        except (ValueError, OSError) as error:
            print(str(error), file=sys.stderr)
            raise SystemExit(1) from None
        raise SystemExit(0)
    if arguments.command == "mint-token":
        try:
            if not arguments.device_name.strip():
                raise ValueError("Device name must not be empty.")
            payload = asyncio.run(
                mint_device_token(arguments.device_name, resolve_data_dir())
            )
            print(json.dumps(payload), flush=True)
        except (ValueError, OSError) as error:
            print(str(error), file=sys.stderr)
            raise SystemExit(1) from None
        raise SystemExit(0)
    try:
        settings = load_settings(
            server=arguments.server,
            host=arguments.host,
            port=arguments.port,
        )
        configure_logging(settings)
        mode = "server" if settings.server else "browser-only"
        logging.getLogger(__name__).info(
            "Starting mode=%s data_dir=%s host=%s port=%s",
            mode,
            settings.data_dir,
            settings.host,
            settings.port,
        )
        asyncio.run(serve(settings))
    except (ValueError, OSError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from None
    finally:
        logging.shutdown()
