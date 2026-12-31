"""Local command-line transport for external agents. Keep protocol output on stdout."""

import json
import os
import sys
from collections.abc import Callable, Iterable
from contextlib import suppress
from typing import Any

import httpx2

# Longer than the slowest `test_demo`: load, probe and screenshot.
MCP_TIMEOUT_SECONDS = 180


def post_local(path: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    from verstehen.local.client import connect_backend

    cwd: dict[bytes, bytes] = {}
    if path == "mcp":
        # Raw bytes: a project path need not be ASCII. A deleted folder sends none.
        with suppress(OSError):
            cwd[b"X-Verstehen-Cwd"] = os.fsencode(os.getcwd())
    for attempt in range(2):
        connection = connect_backend()
        try:
            response = httpx2.post(
                f"{connection.base_url}/api/code/external/{path}",
                headers={
                    b"Authorization": f"Bearer {connection.token}".encode(),
                    b"Accept": b"application/json, text/event-stream",
                    **cwd,
                },
                json=payload,
                timeout=MCP_TIMEOUT_SECONDS if path == "mcp" else 60,
                trust_env=False,
            )
        except httpx2.ConnectError:
            if attempt:
                raise
            continue
        if response.status_code in {401, 403} and not attempt:
            continue
        if response.status_code == 202:
            return None
        if response.is_error:
            raise RuntimeError(f"Local agent request failed ({response.status_code})")
        return response.json()
    raise RuntimeError("The local backend could not be reached.")


def serve_stdio(
    lines: Iterable[str],
    send: Callable[[dict[str, Any]], None],
    *,
    native: bool,
) -> None:
    embedded = bool(os.environ.get("VERSTEHEN_CODE_TOKEN"))
    hidden = {"submit_conversation", "get_teaching_instructions"} if native else set()
    for line in lines:
        try:
            message = json.loads(line)
        except ValueError:
            send(rpc_error(None, -32700, "Invalid JSON"))
            continue
        if not isinstance(message, dict):
            send(rpc_error(None, -32600, "Invalid request"))
            continue
        method = message.get("method")
        params = message.get("params")
        if (
            method == "tools/call"
            and isinstance(params, dict)
            and (embedded or str(params.get("name")) in hidden)
        ):
            send(
                rpc_error(message.get("id"), -32602, "Tool unavailable in this client")
            )
            continue
        try:
            response = post_local("mcp", message)
        except OSError, RuntimeError, ValueError, httpx2.HTTPError:
            if "id" in message:
                send(rpc_error(message["id"], -32603, "Local Verstehen request failed"))
            continue
        if response is not None:
            if method == "tools/list" and "result" in response:
                result = response["result"]
                result["tools"] = [
                    tool
                    for tool in result["tools"]
                    if not embedded and tool["name"] not in hidden
                ]
            send(response)


def rpc_error(request_id: object, code: int, message: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def emit(message: dict[str, Any]) -> None:
    print(json.dumps(message), flush=True)


def run_hook(agent: str, action: str) -> None:
    if os.environ.get("VERSTEHEN_CODE_TOKEN"):
        return
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict):
        raise ValueError("Expected an agent hook object.")
    response = post_local("hook", {**payload, "agent": agent, "action": action})
    if response is not None:
        emit(response)
