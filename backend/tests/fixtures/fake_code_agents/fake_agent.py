#!/usr/bin/env python3
"""A stand-in for the claude, codex, and pi CLIs, run through a symlink of that name. It saves a
transcript, calls the end-of-turn hook, runs `demo <file>` as `show_demo` and `tool <name> <file>`
as that tool, and exits on `q` or `crash` (code 3)."""

import json
import os
import subprocess
import sys
import tomllib
import urllib.request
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
pi_session = value_after("--session") if name == "pi" else None
if name == "claude":
    conversation_id = resume or value_after("--session-id") or str(uuid.uuid4())
elif pi_session is not None:
    conversation_id = json.loads(Path(pi_session).read_text().splitlines()[0])["id"]
elif name == "pi":
    conversation_id = value_after("--session-id") or str(uuid.uuid4())
elif args[:1] == ["resume"]:
    conversation_id = args[-1]
else:
    conversation_id = str(uuid.uuid4())

QUESTION = "Why does calling a generator function not run its body?"
ANSWER = "Calling a generator function only builds the generator object; the body runs when something asks for the next value."


def claude_lines() -> list[dict[str, object]]:
    def prose(role: str, uuid: str, content: object) -> dict[str, object]:
        return {
            "type": role,
            "uuid": uuid,
            "isSidechain": False,
            "message": {"role": role, "content": content},
        }

    return [
        prose("user", "fake-learner", QUESTION),
        prose("assistant", "fake-agent", [{"type": "text", "text": ANSWER}]),
        prose("assistant", "fake-tool", [{"type": "tool_use", "name": "Bash"}]),
        {
            **prose("user", "fake-result", "FAKE_TOOL_OUTPUT"),
            "toolUseResult": "FAKE_TOOL_OUTPUT",
        },
    ]


def codex_lines() -> list[dict[str, object]]:
    def message(id: str, role: str, text: str, provenance: str) -> dict[str, object]:
        kind = "input_text" if role == "user" else "output_text"
        payload: dict[str, object] = {
            "type": "message",
            "id": id,
            "role": role,
            "content": [{"type": kind, "text": text}],
        }
        if role == "user":
            payload["internal_chat_message_metadata_passthrough"] = {
                "content_item_metadata": [{"provenance": {"type": provenance}}]
            }
        return {"type": "response_item", "payload": payload}

    return [
        {"type": "session_meta", "payload": {"id": conversation_id}},
        message("fake-context", "user", "<environment_context>FAKE_CONTEXT", "harness"),
        message("fake-learner", "user", QUESTION, "user"),
        message("fake-agent", "assistant", ANSWER, "model"),
    ]


def pi_lines() -> list[dict[str, object]]:
    def message(
        id: str, parent: str | None, message: dict[str, object]
    ) -> dict[str, object]:
        return {"type": "message", "id": id, "parentId": parent, "message": message}

    return [
        {"type": "session", "version": 3, "id": conversation_id, "cwd": str(cwd)},
        message("a0000001", None, {"role": "user", "content": QUESTION}),
        message(
            "a0000002",
            "a0000001",
            {"role": "assistant", "content": [{"type": "text", "text": ANSWER}]},
        ),
        message(
            "a0000003",
            "a0000002",
            {
                "role": "toolResult",
                "toolName": "bash",
                "content": [{"type": "text", "text": "FAKE_TOOL_OUTPUT"}],
            },
        ),
    ]


def run_pi_extension() -> tuple[dict[str, object] | None, int | None]:
    """Load the generated extension in Node and fire `agent_settled`, as pi would."""
    host = Path(__file__).resolve().parent / "pi_extension_host.mjs"
    extension = value_after("-e") or ""
    result = subprocess.run(
        ["node", str(host), extension, conversation_id, str(transcript)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print(f"extension host failed: {result.stderr[-300:]}", flush=True)
        return None, None
    outcome = json.loads(result.stdout.strip().splitlines()[-1])
    return outcome["mcp"], outcome["status"]


def write_jsonl(path: Path, lines: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))


transcript = (
    Path(pi_session) if pi_session else cwd / ".fake-agent" / f"{conversation_id}.jsonl"
)
pi_mcp, pi_status = None, None
if name == "claude":
    write_jsonl(transcript, claude_lines())
elif name == "pi":
    write_jsonl(transcript, pi_lines())
    pi_mcp, pi_status = run_pi_extension()
else:
    rollout = (
        Path(os.environ["CODEX_HOME"])
        / "sessions/2026/12/02"
        / f"rollout-2026-12-02T10-00-00-{conversation_id}.jsonl"
    )
    write_jsonl(rollout, codex_lines())
(cwd / f".fake-agent-{name}.json").write_text(
    json.dumps(
        {
            "argv": args,
            "conversation_id": conversation_id,
            "token_in_environment": bool(os.environ.get("VERSTEHEN_CODE_TOKEN")),
            "no_proxy": os.environ.get("NO_PROXY"),
            "mcp_overrides": {
                key: value
                for key, value in (codex_overrides() if name == "codex" else {}).items()
                if key.startswith("mcp_servers.")
            },
            "pi_mcp": pi_mcp,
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
    hook = subprocess.run(
        f"{command} -w '%{{http_code}}'",
        shell=True,
        input=json.dumps(payload).encode(),
        capture_output=True,
    )
elif name == "pi":
    hook = subprocess.CompletedProcess(args, 0, str(pi_status).encode())
else:
    notify = codex_overrides()["notify"]
    assert isinstance(notify, list)
    payload = {"type": "agent-turn-complete", "thread-id": conversation_id}
    hook = subprocess.run(
        [*map(str, notify), json.dumps(payload), "-w", "%{http_code}"],
        capture_output=True,
    )

if hook.returncode == 0 and hook.stdout == b"204":
    print("hook called; type q and Enter to exit", flush=True)
else:
    print(f"hook failed: {hook.returncode} {hook.stdout!r}; type q to exit", flush=True)


def call_tool(name: str, arguments_file: str) -> None:
    server = json.loads(Path(value_after("--mcp-config") or "").read_text())
    url = server["mcpServers"]["verstehen"]["url"]
    request = urllib.request.Request(
        url,
        data=json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": name,
                    "arguments": json.loads(Path(arguments_file).read_text()),
                },
            }
        ).encode(),
        headers={
            "Authorization": f"Bearer {os.environ['VERSTEHEN_CODE_TOKEN']}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
    )
    with urllib.request.urlopen(request) as response:
        body = response.read().decode()
    data = next(line for line in body.splitlines() if line.startswith("data: "))
    result = json.loads(data.removeprefix("data: "))["result"]
    (cwd / ".fake-demo-answer.json").write_text(json.dumps(result))
    print(f"{name} {'error' if result['isError'] else 'answered'}", flush=True)


for line in sys.stdin:
    if line.strip() == "q":
        break
    if line.startswith("demo "):
        call_tool("show_demo", line.split(maxsplit=1)[1].strip())
    if line.startswith("tool "):
        _, name, file = line.split(maxsplit=2)
        call_tool(name, file.strip())
    if line.strip() == "crash":
        sys.exit(3)
