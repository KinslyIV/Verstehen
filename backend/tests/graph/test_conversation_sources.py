import json
from pathlib import Path

from fastapi.testclient import TestClient

from verstehen.app import create_app
from verstehen.config import TOKEN_COOKIE, Settings
from verstehen.graph.code_transcripts import external_message_id
from verstehen.graph.conversation_sources import conversation_source
from verstehen.store.code_sessions import AgentConversation, CodeSessionsStore
from verstehen.store.external_conversations import (
    ConversationKey,
    ExternalConversationsStore,
    TranscriptMessage,
)
from verstehen.store.graph import GraphNode, ProvenancePoint


def test_source_uses_embedded_prose_and_declines_an_ambiguous_message_id(
    tmp_path: Path,
):
    transcript = tmp_path / "embedded.jsonl"
    transcript.write_text(
        "\n".join(
            json.dumps(row)
            for row in [
                {"uuid": "earlier", "type": "user", "message": {"content": "Earlier"}},
                {
                    "uuid": "question",
                    "type": "user",
                    "message": {"content": "Question"},
                },
                {
                    "uuid": "answer",
                    "type": "assistant",
                    "message": {"content": "Answer"},
                },
                {
                    "uuid": "tool",
                    "type": "user",
                    "toolUseResult": {},
                    "message": {"content": "Excluded tool output"},
                },
            ]
        )
    )
    embedded = [
        AgentConversation(
            session_id="session",
            pane_id="pane",
            agent="claude",
            conversation_id="embedded",
            transcript_path=str(transcript),
        )
    ]
    source = conversation_source({"answer", "tool"}, embedded, {})
    assert source.missing_count == 1
    assert [[(m.text, m.matched) for m in group] for group in source.excerpts] == [
        [("Question", False), ("Answer", True)]
    ]
    retained = {
        ConversationKey(agent="claude", conversation_id="other"): [
            TranscriptMessage("answer", "agent", "Different answer")
        ]
    }
    assert conversation_source({"answer"}, embedded, retained).excerpts == []


def test_graph_reopens_a_retained_source_in_the_trusted_window(tmp_path: Path):
    token = "test-token"
    app = create_app(Settings(tmp_path, desktop=True, token=token))
    with TestClient(app, base_url="http://localhost") as client:
        cookie = {"cookie": f"{TOKEN_COOKIE}={token}"}
        project = tmp_path / "project"
        project.mkdir()
        created = client.post(
            "/api/code/sessions", json={"folder": str(project)}, headers=cookie
        )
        assert created.status_code == 200
        session_id = created.json()["id"]

        async def seed():
            database = app.state.database
            store = ExternalConversationsStore(database)
            key = ConversationKey(agent="generic", conversation_id="one")
            async with database.transaction() as connection:
                project_id = await CodeSessionsStore(database).bind_project(
                    connection, "folder", str(project), session_id
                )
                conversation = await store.activate(connection, key, project_id)
                messages = [
                    TranscriptMessage("q", "learner", "What is a stack?"),
                    TranscriptMessage("a", "agent", "Last in, first out."),
                ]
                await store.save_messages(connection, conversation, messages)
                await store.save_messages(connection, conversation, messages)
                await store.pause(connection, key)
            async with app.state.graph_service.graph_store.transaction() as ledger:
                ledger.nodes = [
                    GraphNode(
                        id="n_stack",
                        name="Stack",
                        statement="Stacks are LIFO.",
                        provenance=[
                            ProvenancePoint(
                                session_id=session_id,
                                message_id=external_message_id(key, "a"),
                            ),
                            ProvenancePoint(
                                session_id=session_id, message_id="missing"
                            ),
                        ],
                    ),
                    GraphNode(
                        id="n_unrelated", name="Queue", statement="Queues are FIFO."
                    ),
                ]

        assert client.portal is not None
        client.portal.call(seed)
        route = f"/api/graph/nodes/n_stack/code-source?session_id={session_id}"
        assert (
            client.get(route, headers={"x-verstehen-token": token}).status_code == 403
        )
        response = client.get(route, headers=cookie)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {
            "excerpts": [
                [
                    {"role": "learner", "text": "What is a stack?", "matched": False},
                    {"role": "agent", "text": "Last in, first out.", "matched": True},
                ]
            ],
            "missing_count": 1,
        }
        unrelated = route.replace("n_stack", "n_unrelated")
        assert client.get(unrelated, headers=cookie).status_code == 404


def test_server_mode_cannot_open_local_code_prose(tmp_path: Path):
    app = create_app(Settings(tmp_path, server=True))
    with TestClient(app, base_url="http://localhost") as client:
        assert client.portal is not None
        _, token = client.portal.call(app.state.devices_store.create, "Paired device")
        response = client.get(
            "/api/graph/nodes/n_stack/code-source?session_id=session",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 404
        assert (
            response.json()["error"]
            == "Code sessions are only available in the desktop app."
        )
