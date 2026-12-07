import asyncio
import json
import logging
import os
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from pydantic import JsonValue, TypeAdapter

logger = logging.getLogger(__name__)
OBJECT = TypeAdapter(dict[str, JsonValue])


@asynccontextmanager
async def _control_process(
    path: Path, model: str | None = None
) -> AsyncIterator[asyncio.subprocess.Process]:
    with tempfile.TemporaryDirectory(prefix="verstehen-claude-context-") as directory:
        args = [
            str(path),
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            *(("--model", model) if model is not None else ()),
            "--tools",
            "",
            "--max-turns",
            "1",
            "--system-prompt",
            "",
            "--setting-sources",
            "",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers":{}}',
            "--disable-slash-commands",
            "--no-session-persistence",
            "--permission-prompts",
            "none",
        ]
        process = await asyncio.create_subprocess_exec(
            *args,
            cwd=directory,
            env={
                **os.environ,
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
            },
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            yield process
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()


async def control_response(
    process: asyncio.subprocess.Process, request_id: str, request: dict[str, str]
) -> dict[str, JsonValue]:
    assert process.stdin is not None and process.stdout is not None
    process.stdin.write(
        (
            json.dumps(
                {
                    "type": "control_request",
                    "request_id": request_id,
                    "request": request,
                }
            )
            + "\n"
        ).encode()
    )
    await process.stdin.drain()
    while line := await process.stdout.readline():
        message = OBJECT.validate_json(line)
        if message.get("type") != "control_response":
            continue
        response = OBJECT.validate_python(message.get("response"))
        if response.get("request_id") != request_id:
            continue
        if response.get("subtype") != "success":
            raise ValueError("Claude Code context control request failed.")
        return OBJECT.validate_python(response.get("response", {}))
    return {}


async def initialize_metadata(
    path: Path, *, timeout: float = 5.0
) -> dict[str, JsonValue]:
    """Read local CLI initialization metadata without submitting a model prompt."""
    try:
        async with _control_process(path) as process:
            async with asyncio.timeout(timeout):
                return await control_response(
                    process, "initialize", {"subtype": "initialize"}
                )
    except OSError, ValueError, TimeoutError:
        logger.debug("Claude Code initialization metadata unavailable", exc_info=True)
    return {}


async def context_window(path: Path, model: str) -> int | None:
    """Ask the CLI for local summary metadata, without submitting a model prompt."""
    try:
        async with _control_process(path, model) as process:
            async with asyncio.timeout(5):
                await control_response(process, "initialize", {"subtype": "initialize"})
                summary = await control_response(
                    process,
                    "context",
                    {
                        "subtype": "get_context_usage",
                        "detail": "summary",
                    },
                )
                tokens = summary.get("maxTokens")
                return tokens if type(tokens) is int and tokens > 0 else None
    except OSError, ValueError, TimeoutError:
        logger.debug("Claude Code context summary unavailable", exc_info=True)
    return None
