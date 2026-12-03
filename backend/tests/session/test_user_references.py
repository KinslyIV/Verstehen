from pathlib import Path
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai.messages import UserPromptPart

from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.session.projection import user_message
from verstehen.session.runtime import SessionRuntime
from verstehen.session.turns import TurnInput, TurnService, TurnState
from verstehen.store.entries import FileReference, UserEntry
from verstehen.store.session_files import SessionFilesStore

REFERENCE = {"path": "/books/a.pdf", "name": "a.pdf", "page": 4, "quote": "Bayes"}
VERIFY_TOKEN = "verify-token"


def referenced_entry() -> UserEntry:
    return UserEntry(text="Why?", references=[FileReference(**REFERENCE)])


def test_the_model_sees_the_referenced_file_page_and_quote():
    part = user_message(referenced_entry()).parts[0]
    assert isinstance(part, UserPromptPart)
    assert part.content == '[Referenced file: /books/a.pdf, p. 4]\n"Bayes"\n\nWhy?'


def client_for(tmp_path: Path, **settings) -> TestClient:
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    return TestClient(
        create_app(Settings(tmp_path / "data", **settings)),
        base_url="http://localhost",
    )


def test_input_keeps_references_on_text_and_refuses_them_elsewhere(tmp_path: Path):
    with client_for(tmp_path) as client:
        session_id = client.post("/api/sessions", json={}).json()["id"]
        refused = client.post(
            f"/api/sessions/{session_id}/input",
            json={"type": "continue", "references": [REFERENCE]},
        )
        assert refused.status_code == 400
        assert "references" in refused.json()["error"]
        too_many = client.post(
            f"/api/sessions/{session_id}/input",
            json={"type": "text", "text": "x", "references": [REFERENCE] * 6},
        )
        assert too_many.status_code == 400
        bad_page = client.post(
            f"/api/sessions/{session_id}/input",
            json={
                "type": "text",
                "text": "x",
                "references": [{**REFERENCE, "page": 0}],
            },
        )
        assert bad_page.status_code == 400


def test_text_input_saves_the_references_on_the_user_entry():
    state = TurnState(
        "s1",
        TurnInput(type="text", text="Why?", references=[FileReference(**REFERENCE)]),
        cast(SessionRuntime, None),
        [],
    )
    appends = TurnService.input_appends(state)
    assert isinstance(appends[0], UserEntry)
    assert appends[0].references == [FileReference(**REFERENCE)]


def test_steer_validates_references(tmp_path: Path):
    with client_for(tmp_path) as client:
        session_id = client.post("/api/sessions", json={}).json()["id"]
        too_many = client.post(
            f"/api/sessions/{session_id}/steer",
            json={"id": "s1", "text": "x", "references": [REFERENCE] * 6},
        )
        assert too_many.status_code == 400
        no_turn = client.post(
            f"/api/sessions/{session_id}/steer",
            json={"id": "s1", "text": "x", "references": [REFERENCE]},
        )
        assert no_turn.status_code == 409


def test_create_saves_attached_paths_with_the_session_and_dedupes(tmp_path: Path):
    folder = tmp_path / "books"
    folder.mkdir()
    note = tmp_path / "note.md"
    note.write_text("hi")
    with client_for(tmp_path, verify_token=VERIFY_TOKEN) as client:
        created = client.post(
            "/api/sessions",
            json={
                "attached_paths": [str(folder), str(note), str(folder)],
                "client_request_id": "r1",
            },
        )
        assert created.status_code == 200
        session_id = created.json()["id"]
        assert client.portal is not None
        store: SessionFilesStore = cast(FastAPI, client.app).state.session_files_store
        record = client.portal.call(store.get, session_id)
        assert record is not None
        assert [(item.path, item.kind) for item in record.attachments] == [
            (str(folder.resolve()), "folder"),
            (str(note.resolve()), "file"),
        ]
        retried = client.post(
            "/api/sessions",
            json={"attached_paths": [str(folder)], "client_request_id": "r1"},
        )
        assert retried.json()["id"] == session_id


def test_create_refuses_missing_protected_relative_and_too_many_paths(tmp_path: Path):
    with client_for(tmp_path, verify_token=VERIFY_TOKEN) as client:
        protected = str(Path.home() / ".ssh" / "id_rsa")
        for paths in (
            [str(tmp_path / "missing")],
            [protected],
            ["relative/path"],
            [str(tmp_path / f"p{index}") for index in range(65)],
        ):
            response = client.post("/api/sessions", json={"attached_paths": paths})
            assert response.status_code == 400, paths
        assert client.get("/api/sessions").json() == {"sessions": []}


def test_create_refuses_attached_paths_when_files_are_unavailable(tmp_path: Path):
    note = tmp_path / "note.md"
    note.write_text("hi")
    for settings in ({}, {"server": True, "host": "127.0.0.1"}):
        with client_for(tmp_path / "x", **settings) as client:
            response = client.post(
                "/api/sessions", json={"attached_paths": [str(note)]}
            )
            assert response.status_code in (401, 404)
