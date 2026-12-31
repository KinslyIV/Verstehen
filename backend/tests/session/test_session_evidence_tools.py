import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.providers.accounts import Account
from verstehen.providers.resolve import ResolvedModel
from verstehen.session.turns import TurnInput
from verstehen.store.entries import (
    AssistantEntry,
    EntriesStore,
    Entry,
    MarkerEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import ModelPick
from verstehen.teaching.prompts import PROMPTS_DIR

EVIDENCE_PROMPT = (
    (PROMPTS_DIR / "shared/18-saved-session-evidence.md").read_text().strip()
)
PROBE_DONE = [
    AssistantEntry(
        parts=[ToolCallPart(tool_call_id="p", tool_name="probe_done", arguments={})]
    ),
    ToolResultEntry(tool_call_id="p", tool_name="probe_done", text="ok"),
    MarkerEntry(marker_type="probe-handoff", content="handoff"),
    AssistantEntry(parts=[TextPart(text="Ready to teach.")]),
]


def run_turn(app, client: TestClient, session_id: str, model: FunctionModel) -> None:
    async def resolve(role, session=None):
        return ResolvedModel(
            model,
            Account(id="fake", kind="fake", label="Fake"),
            ModelPick(account="fake", model="fake"),
            False,
            None,
        )

    app.state.turn_service.resolver_service.resolve = resolve

    async def turn():
        service = app.state.turn_service
        await service.start(session_id, TurnInput(type="text", text="Go on"))
        await service.runtimes.get(session_id).run.task

    assert client.portal is not None
    client.portal.call(turn)


@pytest.mark.parametrize(
    ("kind", "history", "role"),
    [
        ("teach", [], "prober"),
        ("teach", PROBE_DONE, "teacher"),
        ("practice", [], "practice"),
        ("chat", [], "chat"),
    ],
)
@pytest.mark.parametrize("enabled", [True, False])
def test_session_tools_and_their_prompt_follow_the_setting_on_learning_agents(
    tmp_path: Path, kind: str, history: list, role: str, enabled: bool
):
    seen: dict[str, object] = {}

    async def stream(messages, info: AgentInfo):
        seen["tools"] = {tool.name for tool in info.function_tools}
        seen["instructions"] = info.instructions or ""
        yield "Reply"

    app = create_app(Settings(tmp_path))
    with TestClient(app, headers={"host": "localhost"}) as client:
        client.put("/api/settings", json={"agent": {"session_tools": enabled}})
        session_id = client.post("/api/sessions", json={"kind": kind}).json()["id"]
        if history:
            assert client.portal is not None
            client.portal.call(
                EntriesStore(app.state.database).append, session_id, history
            )
        run_turn(app, client, session_id, FunctionModel(stream_function=stream))
    learning = role != "chat"
    tools = seen["tools"]
    assert isinstance(tools, set)
    if learning:
        assert ({"query_sessions", "grep_sessions"} <= tools) == enabled
        assert not ({"query_sessions", "grep_sessions"} & tools) or enabled
    else:
        assert "query_sessions" not in tools
        assert "grep_sessions" in tools
    assert (EVIDENCE_PROMPT in str(seen["instructions"])) == (enabled and learning)


def test_query_sessions_reads_saved_teaching_and_practice_sessions_only(
    tmp_path: Path,
):
    results: list[str] = []

    async def stream(messages, info: AgentInfo):
        returns = [
            part
            for message in messages
            for part in getattr(message, "parts", [])
            if isinstance(part, ToolReturnPart)
        ]
        if returns:
            results.extend(str(part.content) for part in returns)
            yield "Done"
            return
        sql = "SELECT s.kind, e.text FROM events e JOIN sessions s USING (session_id) WHERE e.kind = 'learner_text' ORDER BY s.kind, e.text"
        yield {
            0: DeltaToolCall(name="query_sessions", json_args=json.dumps({"sql": sql}))
        }

    app = create_app(Settings(tmp_path))
    with TestClient(app, headers={"host": "localhost"}) as client:
        assert client.portal is not None
        sessions_store = SessionsStore(app.state.database)
        entries_store = EntriesStore(app.state.database)
        for kind in ("practice", "chat", "code"):
            other = client.portal.call(sessions_store.create, kind, None, kind)
            words: list[Entry] = [UserEntry(text=f"{kind} words")]
            client.portal.call(entries_store.append, other.id, words)
        session_id = client.post("/api/sessions", json={"kind": "teach"}).json()["id"]
        compacted: list[Entry] = [
            UserEntry(text="before compaction"),
            MarkerEntry(marker_type="compaction", content="Summary"),
        ]
        client.portal.call(entries_store.append, session_id, compacted)
        run_turn(app, client, session_id, FunctionModel(stream_function=stream))
    (result,) = results
    body = json.loads(result)
    assert body["rows"] == [
        ["practice", "practice words"],
        ["teach", "Go on"],
        ["teach", "before compaction"],
    ]
    assert body["coverage"] == {"sessions": 2, "skipped": 0, "complete": True}
