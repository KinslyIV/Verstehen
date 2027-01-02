"""The console entry. Its imports stay light: the desktop window process runs through here."""

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path

from verstehen.arguments import parse_arguments
from verstehen.config import load_settings, resolve_data_dir
from verstehen.logs import configure_logging


async def mint_device_token(device_name: str, data_dir: Path) -> dict[str, str]:
    """Migrate the database, create a device record, and return its id and token."""
    from verstehen.store.database import DATABASE_FILE, open_database
    from verstehen.store.devices import DevicesStore
    from verstehen.store.migrate import migrate

    cleaned = device_name.strip()
    if not cleaned:
        raise ValueError("Device name must not be empty.")
    data_dir.mkdir(parents=True, exist_ok=True)
    async with open_database(data_dir / DATABASE_FILE) as database:
        await migrate(database)
        device, token = await DevicesStore(database).create(cleaned, manages_files=True)
    return {"device_id": device.id, "token": token}


async def authorize_laptop(device_id: str, data_dir: Path) -> None:
    from verstehen.store.database import DATABASE_FILE, open_database
    from verstehen.store.devices import DevicesStore
    from verstehen.store.migrate import migrate

    async with open_database(data_dir / DATABASE_FILE) as database:
        await migrate(database)
        if not await DevicesStore(database).authorize_laptop(device_id):
            raise ValueError("No active pairing has that device ID.")


def quit_desktop(force: bool, notify: bool) -> int:
    """Stop the data directory's backend if one runs; the exit code is 1 if it stays."""
    from verstehen.local.client import quit_backend

    refusal = quit_backend(force)
    if refusal is None:
        return 0
    print(refusal, file=sys.stderr)
    if notify:
        from verstehen.local.notify import send_notification

        asyncio.run(send_notification(refusal))
    return 1


def main(arguments: argparse.Namespace | None = None) -> None:
    """Load launch settings and run the sidecar or CLI subcommand, parsing sys.argv unless given."""
    arguments = arguments or parse_arguments()
    os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
    if arguments.self_check:
        from verstehen.self_check import run_self_check

        raise SystemExit(0 if run_self_check() else 1)
    if arguments.command == "desktop":
        from verstehen.desktop.launch import launch_desktop

        raise SystemExit(launch_desktop())
    if arguments.command == "quit":
        raise SystemExit(quit_desktop(arguments.force, arguments.notify))
    if arguments.command == "mcp":
        from verstehen.agent_client import emit, serve_stdio

        serve_stdio(sys.stdin, emit, native=arguments.native)
        return
    if arguments.command == "agent-native-hook":
        from verstehen.terminal.integrations import integration_executable
        from verstehen.terminal.integrations.native import run_native_hook

        run_native_hook(arguments.agent, executable=integration_executable())
        return
    if arguments.command == "agent-hook":
        from verstehen.agent_client import run_hook

        run_hook(arguments.agent, arguments.action)
        return
    if arguments.command in {"install", "disable", "repair", "update", "status"}:
        from verstehen.terminal.integrations import IntegrationManager

        manager = IntegrationManager(resolve_data_dir())
        result = getattr(manager, arguments.command)(arguments.agent)
        print(f"{result.agent}: {result.state}")
        if result.detail:
            print(result.detail)
        if result.hint:
            print(result.hint)
        if result.state in {"conflict", "repair_needed"}:
            raise SystemExit(1)
        return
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
    from verstehen.serving import serve

    try:
        settings = load_settings(
            server=arguments.server,
            host=arguments.host,
            port=arguments.port,
        )
        configure_logging(settings.data_dir)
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
