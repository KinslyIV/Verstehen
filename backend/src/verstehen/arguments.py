"""The command line, defined and parsed without loading the application."""

import argparse
import os


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse `argv` (default sys.argv) for `verstehen`; `server` holds the mode from the flag or VERSTEHEN_SERVER=1."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-check", action="store_true")
    parser.add_argument("--server", action="store_true")
    parser.add_argument("--host")
    parser.add_argument("--port")
    commands = parser.add_subparsers(dest="command")
    minting = commands.add_parser(
        "mint-token",
        help="create a paired device and print its bearer token once",
    )
    minting.add_argument("device_name")
    authorizing = commands.add_parser(
        "authorize-laptop",
        help="allow an existing device pairing to manage mapped folders",
    )
    authorizing.add_argument("device_id")
    commands.add_parser("desktop", help="open the desktop window")
    quitting = commands.add_parser(
        "quit", help="stop the desktop's background backend, closing its windows"
    )
    quitting.add_argument(
        "--force", action="store_true", help="quit although work is unfinished"
    )
    quitting.add_argument(
        "--notify", action="store_true", help="say why it didn't in a notification"
    )
    agents = ("claude", "codex", "pi", "omp")
    mcp = commands.add_parser("mcp", help="serve local Verstehen tools over MCP stdio")
    mcp.add_argument(
        "--native", action="store_true", help="expose only native agent knowledge tools"
    )
    for action in ("install", "disable", "repair", "update", "status"):
        manage = commands.add_parser(
            action, help=f"{action} an external agent integration"
        )
        manage.add_argument("agent", choices=agents)
    hook = commands.add_parser("agent-hook", help="handle a local agent event")
    hook.add_argument("agent", choices=agents)
    hook.add_argument(
        "action", choices=("start", "prompt", "stop", "on", "off", "status")
    )
    native = commands.add_parser(
        "agent-native-hook", help="translate a native hook event"
    )
    native.add_argument("agent", choices=("claude", "codex"))
    arguments = parser.parse_args(argv)
    arguments.server = arguments.server or os.environ.get("VERSTEHEN_SERVER") == "1"
    if arguments.server and arguments.command in {
        "mcp",
        "install",
        "disable",
        "repair",
        "update",
        "status",
        "agent-hook",
        "agent-native-hook",
    }:
        parser.error("external integrations are local only")
    if arguments.server and arguments.command == "quit":
        parser.error("a server is stopped by its service, not by quit")
    if arguments.server and arguments.command == "desktop":
        parser.error("the desktop window cannot be combined with server mode")
    return arguments
