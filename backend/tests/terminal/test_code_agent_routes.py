import asyncio
import json
import os
import shutil
import subprocess
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.responses import JSONResponse

from verstehen.api.code import RestoreInput, restore_code_session
from verstehen.app import create_app
from verstehen.config import TOKEN_COOKIE, Settings
from verstehen.graph.code_transcripts import read_transcript
from verstehen.store.code_sessions import AgentConversation, CodeSessionsStore
from verstehen.store.database import Database
from verstehen.store.entries import UserEntry
from verstehen.store.external_conversations import (
    ConversationKey,
    ExternalConversationsStore,
)
from verstehen.store.graph import GraphNode, SourceFolder, SourcePlacement
from verstehen.store.session_files import AttachedPath
from verstehen.store.syllabi import FolderSyllabus, SyllabiStore
from verstehen.terminal.code_agent import CodeAgentLaunch

DESKTOP_TOKEN = "test-token-" * 8
VERIFY_TOKEN = "verify-token-" * 8
PANE_TOKEN = "pane-token"
BASE_URL = "http://127.0.0.1:8765"
MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}
MCP_TOOLS = {
    "test_demo",
    "show_demo",
    "list_graph_nodes",
    "read_graph_node",
    "list_sessions_and_folders",
    "read_session",
    "grep_sessions",
    "read_folder_syllabus",
    "get_current_session",
    "list_attached_files",
}


def pane_headers(token: str = PANE_TOKEN) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def rpc(method: str, params: dict[str, object] | None = None) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params})


def rpc_result(response) -> dict[str, Any]:
    """The JSON-RPC result of an event-stream answer with one message."""
    data = next(
        line for line in response.text.splitlines() if line.startswith("data: ")
    )
    return json.loads(data.removeprefix("data: "))["result"]


@dataclass
class Backend:
    """A running app, its HTTP client, and a way to run store and service calls on its loop."""

    app: FastAPI
    http: TestClient

    def run[T](self, call: Callable[..., Awaitable[T]], *args: Any) -> T:
        assert self.http.portal is not None
        return self.http.portal.call(call, *args)

    def post(self, path: str, **request: Any):
        return self.http.post(path, **request)

    def get(self, path: str, **request: Any):
        return self.http.get(path, **request)


@pytest.fixture
def client(tmp_path: Path) -> Iterator[Backend]:
    (tmp_path / "data").mkdir()
    app = create_app(Settings(tmp_path / "data", desktop=True, token=DESKTOP_TOKEN))
    with TestClient(app, base_url=BASE_URL) as http:
        yield Backend(app, http)


def open_pane(client: Backend, tmp_path: Path, kind: str = "claude"):
    """A session with one running agent pane that holds PANE_TOKEN."""
    project = tmp_path / "project"
    project.mkdir(exist_ok=True)
    created = client.post(
        "/api/code/sessions",
        json={"folder": str(project)},
        headers={"Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"},
    )
    session_id = created.json()["id"]
    terminals = client.app.state.terminal_service

    launch = CodeAgentLaunch(["/bin/cat"], PANE_TOKEN, tmp_path / "launch")
    layout = {
        "tabs": [
            {
                "id": "t1",
                "direction": None,
                "ratio": 0.5,
                "panes": [{"id": "p1", "kind": kind}],
            }
        ],
        "activeTabId": "t1",
    }
    client.run(client.app.state.code_sessions_store.save_layout, session_id, layout)

    async def open_terminal():
        return terminals.open(session_id, kind, project, pane_id="p1", launch=launch)

    terminal = client.run(open_terminal)
    return session_id, terminal


def test_the_mcp_endpoint_lists_the_read_only_and_demo_tools_for_a_pane_token(
    client: Backend, tmp_path: Path
):
    open_pane(client, tmp_path)
    response = client.post(
        "/api/code/mcp",
        content=rpc("tools/list"),
        headers={**MCP_HEADERS, **pane_headers()},
    )
    assert response.status_code == 200
    tools = rpc_result(response)["tools"]
    assert {tool["name"] for tool in tools} == MCP_TOOLS


def test_an_mcp_tool_call_reads_the_knowledge_graph(client: Backend, tmp_path: Path):
    open_pane(client, tmp_path)
    graph_store = client.app.state.session_service.graph_store

    async def add_node():
        async with graph_store.transaction() as ledger:
            ledger.nodes.append(
                GraphNode(
                    id="n1", name="Recursion", statement="A function can call itself."
                )
            )

    client.run(add_node)
    response = client.post(
        "/api/code/mcp",
        content=rpc(
            "tools/call", {"name": "list_graph_nodes", "arguments": {"query": "recur"}}
        ),
        headers={**MCP_HEADERS, **pane_headers()},
    )
    result = rpc_result(response)
    assert result["isError"] is False
    listing = json.loads(result["content"][0]["text"])
    assert [node["name"] for node in listing["nodes"]] == ["Recursion"]


def claude_line(uuid: str, role: str, text: str) -> str:
    message = {"content": text}
    return json.dumps({"uuid": uuid, "type": role, "message": message}) + "\n"


def finish_turn(client: Backend, transcript: Path) -> None:
    response = client.post(
        "/api/code/agent-turn",
        content=json.dumps(
            {"session_id": "conv-1", "transcript_path": str(transcript)}
        ),
        headers=pane_headers(),
    )
    assert response.status_code == 204


def retained(client: Backend, session_id: str) -> list[tuple[str, str, str]]:
    store = client.app.state.code_agent_conversations_store
    return [
        (message.id, message.role, message.text)
        for messages in client.run(store.retained_messages, session_id).values()
        for message in messages
    ]


def bind_external_conversation(
    client: Backend, tmp_path: Path, session_id: str
) -> ConversationKey:
    """An active external conversation with the id of the pane's conversation."""
    database = client.app.state.database
    key = ConversationKey(agent="claude", conversation_id="conv-1")

    async def bind():
        async with database.transaction() as connection:
            project_id = await CodeSessionsStore(database).bind_project(
                connection, "folder", str(tmp_path / "project"), session_id
            )
            await ExternalConversationsStore(database).activate(
                connection, key, project_id
            )

    client.run(bind)
    return key


async def pause_conversation(database: Database, key: ConversationKey) -> None:
    async with database.transaction() as connection:
        await ExternalConversationsStore(database).pause(connection, key)


def test_a_turn_retains_its_prose_locally_once(client: Backend, tmp_path: Path):
    session_id, _ = open_pane(client, tmp_path)
    transcript = tmp_path / "conv-1.jsonl"
    transcript.write_text(
        claude_line("q1", "user", "What is a stack?")
        + claude_line("a1", "assistant", "Last in, first out.")
    )
    synced: list[bool] = []
    client.app.state.database.on_sync_write = lambda: synced.append(True)

    finish_turn(client, transcript)
    with transcript.open("a") as file:
        file.write(claude_line("q2", "user", "And a queue?"))
    finish_turn(client, transcript)

    assert retained(client, session_id) == [
        ("q1", "learner", "What is a stack?"),
        ("a1", "agent", "Last in, first out."),
        ("q2", "learner", "And a queue?"),
    ]
    assert synced == []

    deleted = client.http.delete(
        f"/api/sessions/{session_id}",
        headers={"Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"},
    )
    assert deleted.status_code == 200
    assert retained_rows(client) == 0


def retained_rows(client: Backend) -> int:
    async def count():
        async with client.app.state.database.read() as connection:
            rows = await connection.execute_fetchall(
                "SELECT COUNT(*) FROM code_agent_messages"
            )
        return list(rows)[0][0]

    return client.run(count)


@pytest.mark.parametrize("content", [None, "not json\n"])
def test_an_unreadable_transcript_still_records_the_turn(
    client: Backend, tmp_path: Path, content: str | None
):
    session_id, _ = open_pane(client, tmp_path)
    transcript = tmp_path / "conv-1.jsonl"
    if content is not None:
        transcript.write_text(content)

    finish_turn(client, transcript)

    store = client.app.state.code_agent_conversations_store
    assert client.run(store.get, session_id, "p1") is not None
    assert retained(client, session_id) == []


def test_a_turn_of_an_externally_paused_conversation_retains_nothing(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path)
    transcript = tmp_path / "conv-1.jsonl"
    transcript.write_text(claude_line("q1", "user", "Private"))
    key = bind_external_conversation(client, tmp_path, session_id)
    client.run(pause_conversation, client.app.state.database, key)

    finish_turn(client, transcript)

    assert retained(client, session_id) == []


def test_a_pause_made_while_the_transcript_is_read_retains_nothing(
    client: Backend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    session_id, _ = open_pane(client, tmp_path)
    transcript = tmp_path / "conv-1.jsonl"
    transcript.write_text(claude_line("q1", "user", "Private"))
    key = bind_external_conversation(client, tmp_path, session_id)

    def pause_then_read(*args):
        client.run(pause_conversation, client.app.state.database, key)
        return read_transcript(*args)

    monkeypatch.setattr("verstehen.api.code_agent.read_transcript", pause_then_read)

    finish_turn(client, transcript)

    assert retained(client, session_id) == []


def test_the_mcp_endpoint_also_answers_a_client_that_initializes_first(
    client: Backend, tmp_path: Path
):
    open_pane(client, tmp_path)
    initialize = client.post(
        "/api/code/mcp",
        content=rpc(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "codex-mcp-client", "version": "0"},
            },
        ),
        headers={**MCP_HEADERS, **pane_headers()},
    )
    assert initialize.status_code == 200
    assert rpc_result(initialize)["serverInfo"] == {"name": "verstehen", "version": ""}


def test_mcp_calls_without_a_running_panes_token_are_unauthorized(
    client: Backend, tmp_path: Path
):
    open_pane(client, tmp_path)
    for headers in ({}, pane_headers("another-token")):
        response = client.post(
            "/api/code/mcp",
            content=rpc("tools/list"),
            headers={**MCP_HEADERS, **headers},
        )
        assert response.status_code == 401
        assert response.json() == {
            "error": "A running Code agent pane's token is required."
        }
        assert response.headers["WWW-Authenticate"] == "Bearer"
        assert response.headers["Cache-Control"] == "no-store"
    response = client.get("/api/code/mcp", headers=pane_headers())
    assert response.status_code == 405
    assert response.json() == {"error": "Only POST is supported."}
    assert response.headers["Allow"] == "POST"


def test_antigravity_mcp_does_not_accept_a_code_pane_token(
    client: Backend, tmp_path: Path
):
    open_pane(client, tmp_path)
    response = client.get("/api/antigravity/mcp", headers=pane_headers())
    assert response.status_code == 401
    assert response.json() == {
        "error": "A running Antigravity turn's token is required."
    }
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.headers["Cache-Control"] == "no-store"


def test_a_pane_token_stops_working_when_its_terminal_is_closed(
    client: Backend, tmp_path: Path
):
    _, terminal = open_pane(client, tmp_path)
    request = {
        "content": rpc("tools/list"),
        "headers": {**MCP_HEADERS, **pane_headers()},
    }
    assert client.post("/api/code/mcp", **request).status_code == 200
    client.run(client.app.state.terminal_service.close, terminal.id)
    assert client.post("/api/code/mcp", **request).status_code == 401


def test_the_agent_routes_do_not_exist_in_server_mode(tmp_path: Path):
    (tmp_path / "data").mkdir()
    app = create_app(Settings(tmp_path / "data", server=True))
    with TestClient(app, base_url=BASE_URL) as client:
        for path in ("/api/code/mcp", "/api/code/agent-turn"):
            response = client.post(path, headers=pane_headers())
            assert response.status_code == 404


def test_the_agent_routes_work_in_verification_mode_without_the_window_cookie(
    tmp_path: Path,
):
    (tmp_path / "data").mkdir()
    app = create_app(Settings(tmp_path / "data", verify_token=VERIFY_TOKEN))
    with TestClient(app, base_url=BASE_URL) as client:
        response = client.post(
            "/api/code/mcp", content=rpc("tools/list"), headers=MCP_HEADERS
        )
        assert response.status_code == 401
        assert (
            client.post("/api/code/agent-turn", headers=pane_headers()).status_code
            == 401
        )


def test_a_claude_stop_hook_records_the_conversation_and_transcript(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path)
    transcript = tmp_path / "claude" / "conv-1.jsonl"
    response = client.post(
        "/api/code/agent-turn",
        content=json.dumps(
            {
                "session_id": "conv-1",
                "transcript_path": str(transcript),
                "hook_event_name": "Stop",
            }
        ),
        headers=pane_headers(),
    )
    assert response.status_code == 204
    saved = client.run(
        client.app.state.code_agent_conversations_store.get, session_id, "p1"
    )
    assert saved == AgentConversation(
        session_id=session_id,
        pane_id="p1",
        agent="claude",
        conversation_id="conv-1",
        transcript_path=str(transcript),
    )


def test_the_hook_keeps_every_conversation_in_the_history_and_offers_the_turn_to_extraction(
    client: Backend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    session_id, _ = open_pane(client, tmp_path)
    triggered: list[str] = []

    async def trigger(session: str) -> None:
        triggered.append(session)

    monkeypatch.setattr(client.app.state.extraction_service, "trigger", trigger)
    published: list[tuple[str, str]] = []
    monkeypatch.setattr(
        client.app.state.notifications,
        "publish",
        lambda event: published.append((event.type, event.session_id)),
    )
    for conversation_id in ("conv-1", "conv-2"):
        response = client.post(
            "/api/code/agent-turn",
            content=json.dumps(
                {
                    "session_id": conversation_id,
                    "transcript_path": str(tmp_path / f"{conversation_id}.jsonl"),
                }
            ),
            headers=pane_headers(),
        )
        assert response.status_code == 204

    store = client.app.state.code_agent_conversations_store
    resume = client.run(store.get, session_id, "p1")
    history = client.run(store.history, session_id)
    assert resume.conversation_id == "conv-2"
    assert [item.conversation_id for item in history] == ["conv-1", "conv-2"]
    assert triggered == [session_id, session_id]
    assert published == [("chats-changed", session_id)] * 2


def test_code_sessions_report_coverage_and_may_start_extraction(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path)
    cookie = {"Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"}
    transcript = tmp_path / "conv-1.jsonl"
    shutil.copy(
        Path(__file__).parents[1] / "fixtures/code_transcripts/claude.jsonl",
        transcript,
    )
    hook = client.post(
        "/api/code/agent-turn",
        content=json.dumps(
            {"session_id": "conv-1", "transcript_path": str(transcript)}
        ),
        headers=pane_headers(),
    )
    assert hook.status_code == 204

    coverage = client.get(f"/api/sessions/{session_id}/coverage", headers=cookie).json()
    assert (coverage["total_messages"], coverage["uncovered_count"]) == (4, 4)
    extract = client.post(
        "/api/graph/coverage/extract", json={"session_id": session_id}, headers=cookie
    )
    assert extract.status_code == 503
    assert extract.json()["code"] == "models_not_configured"


def test_a_codex_notification_records_the_thread_and_finds_its_rollout_file(
    client: Backend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    rollout = (
        tmp_path
        / "home/.codex/sessions/2026/12/02/rollout-2026-12-02T10-00-00-thread-9.jsonl"
    )
    rollout.parent.mkdir(parents=True)
    rollout.write_text("{}\n")
    session_id, _ = open_pane(client, tmp_path, kind="codex")
    response = client.post(
        "/api/code/agent-turn",
        content=json.dumps(
            {"type": "agent-turn-complete", "thread-id": "thread-9", "cwd": "/x"}
        ),
        headers=pane_headers(),
    )
    assert response.status_code == 204
    saved = client.run(
        client.app.state.code_agent_conversations_store.get, session_id, "p1"
    )
    assert saved is not None
    assert (saved.conversation_id, saved.transcript_path) == ("thread-9", str(rollout))


def test_a_pi_turn_records_the_session_and_its_session_file(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path, kind="pi")
    session_file = tmp_path / "pi" / "2026-12-03T10-00-00-000Z_pi-1.jsonl"
    response = client.post(
        "/api/code/agent-turn",
        content=json.dumps({"session_id": "pi-1", "session_file": str(session_file)}),
        headers=pane_headers(),
    )
    assert response.status_code == 204
    saved = client.run(
        client.app.state.code_agent_conversations_store.get, session_id, "p1"
    )
    assert saved == AgentConversation(
        session_id=session_id,
        pane_id="p1",
        agent="pi",
        conversation_id="pi-1",
        transcript_path=str(session_file),
    )


def test_a_pi_turn_with_a_relative_session_file_records_nothing(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path, kind="pi")
    for body in (
        {"session_id": "pi-1", "session_file": "relative.jsonl"},
        {"session_file": "/x/y.jsonl"},
    ):
        response = client.post(
            "/api/code/agent-turn", content=json.dumps(body), headers=pane_headers()
        )
        assert response.status_code == 400
    saved = client.run(
        client.app.state.code_agent_conversations_store.get, session_id, "p1"
    )
    assert saved is None


def test_a_hook_with_an_unknown_token_or_a_bad_payload_records_nothing(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path)
    assert (
        client.post(
            "/api/code/agent-turn",
            content=json.dumps({"session_id": "c"}),
            headers=pane_headers("another-token"),
        ).status_code
        == 401
    )
    for body in ("not json", json.dumps({"transcript_path": "/x/y.jsonl"})):
        bad = client.post("/api/code/agent-turn", content=body, headers=pane_headers())
        assert bad.status_code == 400
    relative = client.post(
        "/api/code/agent-turn",
        content=json.dumps({"session_id": "c", "transcript_path": "relative.txt"}),
        headers=pane_headers(),
    )
    assert relative.status_code == 400
    assert (
        client.run(
            client.app.state.code_agent_conversations_store.get, session_id, "p1"
        )
        is None
    )


def test_a_codex_notification_finds_its_rollout_in_codex_home(
    client: Backend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    rollout = (
        tmp_path / "codex-home/sessions/rollout-2026-12-02T10-00-00-thread-9.jsonl"
    )
    rollout.parent.mkdir(parents=True)
    rollout.write_text("{}\n")
    session_id, _ = open_pane(client, tmp_path, kind="codex")
    response = client.post(
        "/api/code/agent-turn",
        content=json.dumps({"type": "agent-turn-complete", "thread-id": "thread-9"}),
        headers=pane_headers(),
    )
    assert response.status_code == 204
    saved = client.run(
        client.app.state.code_agent_conversations_store.get, session_id, "p1"
    )
    assert saved is not None and saved.transcript_path == str(rollout)


def test_a_hook_whose_pane_is_removed_while_it_is_pending_writes_nothing(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path)
    original = client.app.state.code_sessions_store.get

    async def remove_pane_before_reading(session: str):
        await client.app.state.code_sessions_store.save_layout(
            session, {"tabs": [], "activeTabId": None}
        )
        return await original(session)

    client.app.state.code_sessions_store.get = remove_pane_before_reading
    response = client.post(
        "/api/code/agent-turn",
        content=json.dumps({"session_id": "late", "transcript_path": "/x/y.jsonl"}),
        headers=pane_headers(),
    )
    assert response.status_code == 204
    saved = client.run(
        client.app.state.code_agent_conversations_store.get, session_id, "p1"
    )
    assert saved is None


def test_a_non_ascii_bearer_is_unauthorized_while_a_pane_runs(
    client: Backend, tmp_path: Path
):
    open_pane(client, tmp_path)
    for path in ("/api/code/agent-turn", "/api/code/mcp"):
        response = client.http.post(
            path,
            content=b"{}",
            headers={b"Authorization": "Bearer t\u00f6k\u00e9n".encode("latin-1")},
        )
        assert response.status_code == 401


def test_a_code_session_with_no_local_row_answers_a_distinct_code_and_a_missing_one_a_plain_404(
    client: Backend,
):
    cookie = {"Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"}
    stub = client.run(
        client.app.state.session_service.sessions_store.create, "app", None, "code"
    )

    answers = [
        client.get(f"/api/code/sessions/{stub.id}", headers=cookie),
        client.post(
            f"/api/code/sessions/{stub.id}/restore",
            json={"cols": 80, "rows": 24},
            headers=cookie,
        ),
    ]
    for response in answers:
        assert response.status_code == 409
        assert response.json()["code"] == "code_session_not_local"

    missing = client.get("/api/code/sessions/nope", headers=cookie)
    assert missing.status_code == 404
    assert "code" not in missing.json()


def test_external_mcp_requires_local_window_authentication(client: Backend):
    path = "/api/code/external/mcp"
    request = rpc("tools/list", {})
    for headers in ({}, pane_headers()):
        assert (
            client.post(
                path, headers={**MCP_HEADERS, **headers}, content=request
            ).status_code
            == 403
        )
    headers = {**MCP_HEADERS, "Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"}
    response = client.post(path, headers=headers, content=request)
    tools = response.json()["result"]["tools"]
    assert {tool["name"] for tool in tools} == MCP_TOOLS | {
        "get_teaching_instructions",
        "submit_conversation",
    }
    instructions = client.post(
        path,
        headers=headers,
        content=rpc(
            "tools/call", {"name": "get_teaching_instructions", "arguments": {}}
        ),
    ).json()["result"]
    assert instructions["content"][0]["text"] == client.run(
        client.app.state.external_agents.instructions
    )


def test_external_activation_backfills_paused_messages_and_reuses_the_session(
    client: Backend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    triggered = []

    async def record(session_id: str):
        triggered.append(session_id)

    monkeypatch.setattr(client.app.state.extraction_service, "trigger", record)
    transcript = tmp_path / "conversation.jsonl"

    def hook(action: str):
        return client.post(
            "/api/code/external/hook",
            headers={"Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"},
            json={
                "agent": "claude",
                "action": action,
                "session_id": "external-session",
                "cwd": str(tmp_path),
                "transcript_path": str(transcript),
            },
        )

    assert hook("stop").json()["active"] is False
    assert not triggered
    assert "when the transcript is available" in hook("on").json()["notice"]
    assert len(triggered) == 1
    first = {
        "type": "user",
        "uuid": "first",
        "message": {"content": "Explain a stack."},
    }
    transcript.write_text(json.dumps(first) + "\n")
    assert hook("stop").json()["active"]
    assert hook("start").json()["active"]
    assert hook("prompt").json()["instructions"]
    assert not hook("prompt").json()["instructions"]

    async def updated_prompt():
        return "Updated Code instructions"

    monkeypatch.setattr(
        client.app.state.external_agents, "instructions", updated_prompt
    )
    assert hook("prompt").json()["instructions"] == "Updated Code instructions"
    assert hook("off").json()["active"] is False
    second = {
        "type": "assistant",
        "uuid": "second",
        "message": {"content": "Last in, first out."},
    }
    with transcript.open("a") as out:
        print(json.dumps(second), file=out)
    assert hook("stop").json()["active"] is False
    assert len(triggered) == 2
    assert hook("on").json()["active"]
    assert hook("stop").json()["active"]
    assert triggered == [triggered[0]] * 4
    transcript.unlink()
    store = client.app.state.external_agents.conversations.conversations_store
    history = client.run(store.history, triggered[0])
    assert [m.text for m in next(iter(history.values()))] == [
        "Explain a stack.",
        "Last in, first out.",
    ]


def test_generic_mcp_submission_is_prose_only_and_repeated_snapshots_do_not_duplicate(
    client: Backend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def skip_extraction(session_id: str):
        pass

    monkeypatch.setattr(client.app.state.extraction_service, "trigger", skip_extraction)

    def submit(role: str):
        args = {
            "conversation_id": "generic-test",
            "cwd": str(tmp_path),
            "messages": [{"id": "m1", "role": role, "text": "Question"}],
        }
        return client.post(
            "/api/code/external/mcp",
            headers={**MCP_HEADERS, "Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"},
            content=rpc(
                "tools/call", {"name": "submit_conversation", "arguments": args}
            ),
        ).json()["result"]

    assert submit("tool")["isError"]
    saved = submit("user")
    assert not saved["isError"], saved
    assert saved == submit("user")
    session_id = saved["content"][0]["text"]
    store = client.app.state.external_agents.conversations.conversations_store
    history = client.run(store.history, session_id)
    assert [(key.agent, len(messages)) for key, messages in history.items()] == [
        ("generic", 1)
    ]


def test_restore_waiting_for_the_session_lock_cannot_reopen_a_closed_window(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path, "shell")
    state = client.app.state

    async def restore_during_close():
        async with state.session_service.runtimes.get(session_id).lock:
            pending = asyncio.create_task(
                restore_code_session(
                    session_id,
                    RestoreInput(),
                    state.session_service,
                    state.code_sessions_store,
                    state.terminal_service,
                )
            )
            await asyncio.sleep(0)
            assert not pending.done()
            await state.terminal_service.close_open()
        response = await pending
        assert isinstance(response, JSONResponse)
        assert response.status_code == 409
        assert not state.terminal_service.list_session(session_id)

    client.run(restore_during_close)


def pane_tool(client: Backend, name: str, **arguments: object) -> dict[str, Any]:
    """A tool call of the embedded pane's agent."""
    response = client.post(
        "/api/code/mcp",
        content=rpc("tools/call", {"name": name, "arguments": arguments}),
        headers={**MCP_HEADERS, **pane_headers()},
    )
    return rpc_result(response)


def local_tool(
    client: Backend, name: str, started_in: Path | None = None, **arguments: object
) -> dict[str, Any]:
    """A tool call of an external local client, started in the folder `started_in`."""
    plain = {**MCP_HEADERS, "Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"}
    headers = {key.encode(): value.encode() for key, value in plain.items()}
    if started_in is not None:
        headers[b"X-Verstehen-Cwd"] = os.fsencode(started_in)
    response = client.http.post(
        "/api/code/external/mcp",
        content=rpc("tools/call", {"name": name, "arguments": arguments}),
        headers=headers,
    )
    return response.json()["result"]


def answer(result: dict[str, Any]) -> Any:
    assert not result["isError"], result
    return json.loads(result["content"][0]["text"])


def table_rows(client: Backend, table: str) -> int:
    async def count():
        async with client.app.state.database.read() as connection:
            rows = await connection.execute_fetchall(f"SELECT COUNT(*) FROM {table}")
        return list(rows)[0][0]

    return client.run(count)


def place_in_folders(client: Backend, session_id: str) -> None:
    """Put the session in Math/Calculus, where only Math has instructions."""
    graph_store = client.app.state.session_service.graph_store
    now = "2026-12-31T00:00:00+00:00"

    async def place():
        async with graph_store.transaction() as ledger:
            math = SourceFolder(
                id="math",
                name="Math",
                parent_id=None,
                created_at=now,
                instructions="Use examples.",
            )
            calculus = SourceFolder(
                id="calculus", name="Calculus", parent_id="math", created_at=now
            )
            ledger.organization.folders.extend([math, calculus])
            ledger.organization.placements[session_id] = SourcePlacement(
                folder_id="calculus"
            )

    client.run(place)
    client.run(
        SyllabiStore(client.app.state.database).save,
        "calculus",
        FolderSyllabus(title="Analysis"),
    )


def test_an_embedded_pane_reads_its_own_session_files_and_syllabus(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path)
    place_in_folders(client, session_id)
    notes = tmp_path / "notes"
    notes.mkdir()
    client.run(
        client.app.state.session_files_store.save_attachments,
        session_id,
        [AttachedPath(path=str(notes), kind="folder")],
    )
    files = [{"path": str(notes), "kind": "folder", "source": "session"}]

    assert answer(pane_tool(client, "get_current_session")) == {
        "linked": True,
        "session_id": session_id,
        "title": "project",
        "project_folder": str(tmp_path / "project"),
        "folder_id": "calculus",
        "folder_path": "Math/Calculus",
        "folder_instructions": "Use examples.",
        "has_syllabus": True,
        "attached_files": files,
    }
    assert answer(pane_tool(client, "list_attached_files")) == {
        "session_id": session_id,
        "files": files,
    }
    named = answer(local_tool(client, "list_attached_files", session_id=session_id))
    assert named["files"] == files
    unknown = local_tool(client, "list_attached_files", session_id="nope")
    assert unknown["isError"]
    assert "Unknown session_id" in unknown["content"][0]["text"]
    read = answer(pane_tool(client, "read_folder_syllabus", folder_id="calculus"))
    assert read["syllabus"]["title"] == "Analysis"


def test_a_local_client_finds_the_session_of_its_project_without_creating_one(
    client: Backend, tmp_path: Path
):
    project = tmp_path / "Übung"
    project.mkdir()
    git = ["git", "-C", str(project), "-c", "user.name=t", "-c", "user.email=t@t"]
    for command in (["init", "-q"], ["commit", "-qm", "start", "--allow-empty"]):
        subprocess.run([*git, *command], check=True)
    worktree = tmp_path / "worktree"
    subprocess.run([*git, "worktree", "add", "-q", str(worktree)], check=True)

    assert answer(local_tool(client, "get_current_session", project)) == {
        "linked": False,
        "cwd": str(project),
        "project_kind": "git",
        "project_path": str(project / ".git"),
    }
    assert answer(local_tool(client, "list_attached_files", project)) == {
        "session_id": None,
        "files": [],
        "note": "No Verstehen Code session is linked to this directory yet.",
    }
    assert table_rows(client, "sessions") == 0

    created = client.post(
        "/api/code/sessions",
        json={"folder": str(project)},
        headers={"Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"},
    )
    session_id = created.json()["id"]
    for folder in (project, worktree):
        linked = answer(local_tool(client, "get_current_session", folder))
        assert (linked["linked"], linked["session_id"]) == (True, session_id)
        assert linked["folder_id"] is None and linked["has_syllabus"] is False
    explicit = answer(local_tool(client, "get_current_session", cwd=str(worktree)))
    assert explicit["session_id"] == session_id
    assert answer(local_tool(client, "list_attached_files", worktree)) == {
        "session_id": session_id,
        "files": [],
    }

    for invalid in ("", "relative/folder", str(tmp_path / "missing")):
        refused = local_tool(client, "get_current_session", project, cwd=invalid)
        assert refused["isError"], invalid
        assert "absolute path" in refused["content"][0]["text"]
    stale = answer(local_tool(client, "get_current_session", tmp_path / "gone"))
    assert stale["linked"] is False and "absolute path" in stale["reason"]
    nowhere = answer(local_tool(client, "get_current_session"))
    assert nowhere["linked"] is False and "No current project" in nowhere["reason"]
    assert table_rows(client, "sessions") == 1
    assert table_rows(client, "code_projects") == 0


def test_code_prose_is_read_and_searched_with_every_other_kind(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path)
    transcript = tmp_path / "conv-1.jsonl"
    transcript.write_text(
        claude_line("q1", "user", "What is a monad?")
        + claude_line("a1", "assistant", "A monoid of endofunctors.")
    )
    finish_turn(client, transcript)
    transcript.unlink()
    sessions_store = client.app.state.session_service.sessions_store
    entries_store = client.app.state.session_service.entries_store
    ids = {session_id}
    for kind in ("teach", "practice", "chat"):
        created = client.run(sessions_store.create, kind, None, kind)
        client.run(
            entries_store.append, created.id, [UserEntry(text=f"monad in {kind}")]
        )
        ids.add(created.id)

    page = answer(pane_tool(client, "read_session", session_id=session_id))
    assert [item["text"] for item in page["items"]] == [
        "[USER] What is a monad?",
        "[ASSISTANT] A monoid of endofunctors.",
    ]
    assert (page["kind"], page["total"], page["next_offset"]) == ("code", 2, None)
    second = answer(
        local_tool(client, "read_session", session_id=session_id, offset=1, limit=1)
    )
    assert [item["index"] for item in second["items"]] == [1]

    for found in (
        answer(pane_tool(client, "grep_sessions", pattern="monad")),
        answer(local_tool(client, "grep_sessions", pattern="monad")),
    ):
        assert {hit["session_id"] for hit in found["hits"]} == ids
        assert found["coverage"]["complete"]

    key = bind_external_conversation(client, tmp_path, session_id)
    client.run(pause_conversation, client.app.state.database, key)
    paused = answer(pane_tool(client, "grep_sessions", pattern="monad", kind="code"))
    assert paused["hits"] == []
