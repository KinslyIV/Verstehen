#!/usr/bin/env python3
"""A stand-in for the claude and codex CLIs, run as `claude` or `codex` through a symlink.
It records its arguments, calls the end-of-turn hook it was given, and exits on `q`."""

import json
import os
import subprocess
import sys
import tomllib
import uuid
from pathlib import Path

name = Path(sys.argv[0]).name
args = sys.argv[1:]
cwd = Path.cwd()


def value_after(flag: str) -> str | None:
    return args[args.index(flag) + 1] if flag in args else None


def codex_overrides() -> dict[str, object]:
    pairs = (args[i + 1] for i, arg in enumerate(args[:-1]) if arg == "-c")
    return {
        key: tomllib.loads(f"v = {value}")["v"]
        for key, _, value in (pair.partition("=") for pair in pairs)
    }


resume = value_after("--resume") if name == "claude" else None
if name == "claude":
    conversation_id = resume or value_after("--session-id") or str(uuid.uuid4())
elif args[:1] == ["resume"]:
    conversation_id = args[-1]
else:
    conversation_id = str(uuid.uuid4())

transcript = cwd / ".fake-agent" / f"{conversation_id}.jsonl"
transcript.parent.mkdir(exist_ok=True)
transcript.write_text('{"type": "user"}\n')
(cwd / f".fake-agent-{name}.json").write_text(
    json.dumps(
        {
            "argv": args,
            "conversation_id": conversation_id,
            "token_in_environment": bool(os.environ.get("VERSTEHEN_CODE_TOKEN")),
            "mcp_overrides": {
                key: value
                for key, value in (codex_overrides() if name == "codex" else {}).items()
                if key.startswith("mcp_servers.")
            },
        }
    )
)
print(f"fake {name} started: {conversation_id}", flush=True)
for index, arg in enumerate(args):
    print(f"arg {index}: {arg[:100]!r}", flush=True)

if name == "claude":
    settings = json.loads(Path(value_after("--settings") or "/dev/null").read_text())
    command = settings["hooks"]["Stop"][0]["hooks"][0]["command"]
    payload = {
        "session_id": conversation_id,
        "transcript_path": str(transcript),
        "hook_event_name": "Stop",
    }
    subprocess.run(command, shell=True, input=json.dumps(payload).encode())
else:
    notify = codex_overrides()["notify"]
    assert isinstance(notify, list)
    payload = {"type": "agent-turn-complete", "thread-id": conversation_id}
    subprocess.run([*map(str, notify), json.dumps(payload)])

print("hook called; type q and Enter to exit", flush=True)
for line in sys.stdin:
    if line.strip() == "q":
        break
