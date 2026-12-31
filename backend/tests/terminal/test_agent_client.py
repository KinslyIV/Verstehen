import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from verstehen import agent_client
from verstehen.arguments import parse_arguments
from verstehen.terminal.agents import TOOL_CALL_SECONDS


def test_native_mcp_keeps_generic_import_out_of_automatic_capture(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("VERSTEHEN_CODE_TOKEN", raising=False)
    names = ["read_session", "submit_conversation", "get_teaching_instructions"]

    def post(path: str, message: dict):
        assert path == "mcp"
        assert message["method"] == "tools/list"
        return {"result": {"tools": [{"name": name} for name in names]}}

    monkeypatch.setattr(agent_client, "post_local", post)
    replies: list[dict[str, Any]] = []
    listing = json.dumps({"method": "tools/list", "id": 1})
    submit = json.dumps({"method": "tools/call", "params": {"name": names[1]}, "id": 2})
    agent_client.serve_stdio([listing, submit], replies.append, native=True)
    assert replies[0]["result"]["tools"] == [{"name": "read_session"}]
    assert replies[1]["error"]["code"] == -32602
    agent_client.serve_stdio([listing], replies.append, native=False)
    assert len(replies[2]["result"]["tools"]) == 3
    monkeypatch.setenv("VERSTEHEN_CODE_TOKEN", "embedded")
    agent_client.serve_stdio([listing], replies.append, native=True)
    assert replies[3]["result"]["tools"] == []


def test_stdio_recovers_from_bad_input_and_backend_errors_without_echoing_prose(
    monkeypatch: pytest.MonkeyPatch,
):
    def post(path: str, message: dict):
        if message.get("id") == 1:
            raise RuntimeError("private conversation")
        if "id" in message:
            return {"id": message["id"], "result": {}}
        return None

    monkeypatch.setattr(agent_client, "post_local", post)
    replies: list[dict[str, Any]] = []
    agent_client.serve_stdio(
        ["bad", "[]", '{"id":1}', '{"method":"notifications/initialized"}', '{"id":2}'],
        replies.append,
        native=False,
    )
    assert [reply["id"] for reply in replies] == [None, None, 1, 2]
    assert "private" not in json.dumps(replies)
    assert replies[-1]["result"] == {}


def test_integration_commands_are_local_only(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("VERSTEHEN_SERVER", raising=False)
    assert parse_arguments(["mcp", "--native"]).native
    for agent in ("claude", "codex", "pi", "omp"):
        assert parse_arguments(["install", agent]).agent == agent
        assert parse_arguments(["agent-hook", agent, "off"]).action == "off"
    with pytest.raises(SystemExit):
        parse_arguments(["--server", "mcp"])


NATIVE_TOOLS = {
    "test_demo",
    "show_demo",
    "list_sessions_and_folders",
    "list_graph_nodes",
    "read_graph_node",
    "read_session",
    "grep_sessions",
    "read_folder_syllabus",
    "get_current_session",
    "list_attached_files",
}
GENERIC_TOOLS = NATIVE_TOOLS | {"get_teaching_instructions", "submit_conversation"}


@pytest.mark.slow
@pytest.mark.parametrize(
    ("flags", "expected"), [([], GENERIC_TOOLS), (["--native"], NATIVE_TOOLS)]
)
def test_stdio_starts_private_backend_and_serves_mcp_from_a_project(
    tmp_path: Path, flags: list[str], expected: set[str]
):
    project = tmp_path / "project"
    project.mkdir()
    data = tmp_path / "data"
    script = (
        Path(__file__).resolve().parents[3] / "app/verify/scripts/chat-session.json"
    )
    environment = {
        "HOME": str(tmp_path),
        "PATH": os.defpath,
        "VERSTEHEN_DATA_DIR": str(data),
        "VERSTEHEN_SPA_DIR": str(tmp_path),
        "VERSTEHEN_FAKE_MODEL_SCRIPT": str(script),
        "VERSTEHEN_IDLE_MINUTES": "0.025",
    }
    initialize = {
        "protocolVersion": "2025-11-25",
        "clientInfo": {"name": "offline-test", "version": "1"},
        "capabilities": {},
    }
    requests = [
        {"id": 1, "method": "initialize", "params": initialize},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list", "params": {}},
        {
            "id": 3,
            "method": "tools/call",
            "params": {"name": "list_graph_nodes", "arguments": {}},
        },
        {
            "id": 4,
            "method": "tools/call",
            "params": {"name": "get_current_session", "arguments": {}},
        },
    ]
    completed = subprocess.run(
        [
            sys.executable,
            "-P",
            "-c",
            "from verstehen.cli import main; main()",
            "mcp",
            *flags,
        ],
        input="".join(
            json.dumps({"jsonrpc": "2.0", **request}) + "\n" for request in requests
        ),
        cwd=project,
        env=environment,
        timeout=60,
        capture_output=True,
        text=True,
        check=True,
    )
    replies = [json.loads(line) for line in completed.stdout.splitlines()]
    assert [reply["id"] for reply in replies] == [1, 2, 3, 4], replies
    assert "capabilities" in replies[0]["result"], replies
    assert {tool["name"] for tool in replies[1]["result"]["tools"]} == expected
    assert not replies[2]["result"]["isError"]
    current = json.loads(replies[3]["result"]["content"][0]["text"])
    assert current["linked"] is False
    assert current["project_path"] == str(project)


def test_only_mcp_requests_tell_the_backend_the_working_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    from verstehen.local import client

    connection = client.BackendConnection("http://127.0.0.1:8001", "token", 1)
    monkeypatch.setattr(client, "connect_backend", lambda: connection)
    sent: dict[str, bytes | None] = {}
    waits: dict[str, float] = {}

    def post(url: str, **kwargs):
        sent[url.rsplit("/", 1)[1]] = kwargs["headers"].get(b"X-Verstehen-Cwd")
        waits[url.rsplit("/", 1)[1]] = kwargs["timeout"]
        return agent_client.httpx2.Response(200, json={})

    monkeypatch.setattr(agent_client.httpx2, "post", post)
    project = tmp_path / "Übung"
    project.mkdir()
    monkeypatch.chdir(project)
    agent_client.post_local("mcp", {})
    agent_client.post_local("hook", {})
    assert sent == {"mcp": os.fsencode(os.getcwd()), "hook": None}
    assert waits == {"mcp": TOOL_CALL_SECONDS, "hook": 60}


@pytest.mark.parametrize("status", [401, 403])
def test_local_request_rediscovers_backend_after_token_rotation(
    monkeypatch: pytest.MonkeyPatch, status: int
):
    from verstehen.local import client

    connections = iter(
        [
            client.BackendConnection("http://127.0.0.1:8001", "stale", 1),
            client.BackendConnection("http://127.0.0.1:8002", "new", 2),
        ]
    )
    monkeypatch.setattr(client, "connect_backend", lambda: next(connections))
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs["headers"][b"Authorization"].decode()))
        assert not kwargs["trust_env"]
        return agent_client.httpx2.Response(
            status if len(calls) == 1 else 200, json={"active": True}
        )

    monkeypatch.setattr(agent_client.httpx2, "post", post)
    assert agent_client.post_local("hook", {}) == {"active": True}
    assert calls == [
        ("http://127.0.0.1:8001/api/code/external/hook", "Bearer stale"),
        ("http://127.0.0.1:8002/api/code/external/hook", "Bearer new"),
    ]
