import asyncio
import base64
import json
import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from verstehen.app import create_app
from verstehen.config import TOKEN_COOKIE, Settings, load_settings
from verstehen.session.notes import MAX_OPEN_NOTES, note_version
from verstehen.session.notes_collection import NOT_REMOVED
from verstehen.store.session_notes import SessionNotesStore

VERIFY_TOKEN = "verify-token-" * 8
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "home"
    (path / "notes").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(path))
    return path


def notes_client(tmp_path: Path, **settings: object) -> TestClient:
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    return TestClient(
        create_app(
            Settings(data_dir, verify_token=VERIFY_TOKEN, **settings)  # type: ignore[arg-type]
        ),
        base_url="http://localhost",
        cookies={TOKEN_COOKIE: VERIFY_TOKEN},
    )


@pytest.fixture
def client(tmp_path: Path, home: Path):
    with notes_client(tmp_path) as client:
        yield client


@pytest.fixture
def note(home: Path) -> Path:
    path = home / "notes" / "algebra.md"
    path.write_text("# Algebra\n\nGroups have inverses.\n")
    return path


def new_session(client: TestClient) -> str:
    return client.post("/api/sessions", json={}).json()["id"]


def open_notes(client: TestClient, session_id: str, *paths: Path, active=None):
    return client.put(
        f"/api/files/notes/sessions/{session_id}",
        json={
            "paths": [str(path) for path in paths],
            "active_path": str(active) if active else None,
        },
    )


def read(client: TestClient, path: Path):
    return client.get("/api/files/notes/content", params={"path": str(path)})


def write(client: TestClient, path: Path, text: str, base: str | None):
    return client.put(
        "/api/files/notes/content",
        json={"path": str(path), "text": text, "base_version": base},
    )


def test_notes_routes_exist_only_in_desktop_or_verify_windows(
    tmp_path: Path, home: Path
):
    routes = (
        ("POST", "/api/files/notes/pick-open"),
        ("GET", "/api/files/notes/sessions/s1"),
        ("GET", "/api/files/notes/content?path=/x.md"),
        ("POST", "/api/files/notes/extract"),
    )
    settings = Settings(tmp_path / "server", server=True, host="127.0.0.1")
    settings.data_dir.mkdir()
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        for method, path in routes:
            assert client.request(method, path).status_code in (401, 404)


def test_each_session_keeps_its_own_open_notes_and_deleting_it_keeps_the_file(
    client: TestClient, note: Path, home: Path
):
    other_note = home / "notes" / "other.md"
    other_note.write_text("Other")
    first, second = new_session(client), new_session(client)
    saved = open_notes(client, first, note, other_note, active=other_note).json()
    assert [item["name"] for item in saved["notes"]] == ["algebra.md", "other.md"]
    assert saved["active_path"] == str(other_note)
    assert open_notes(client, second, note, active=note).status_code == 200

    assert client.get(f"/api/files/notes/sessions/{first}").json() == saved
    assert [
        item["path"]
        for item in client.get(f"/api/files/notes/sessions/{second}").json()["notes"]
    ] == [str(note)]
    assert client.delete(f"/api/sessions/{first}").status_code == 200
    assert note.read_text().startswith("# Algebra") and other_note.exists()
    assert client.get(f"/api/files/notes/sessions/{first}").status_code == 404
    assert client.get(f"/api/files/notes/sessions/{second}").json()["notes"][0][
        "exists"
    ]


def test_open_notes_are_canonical_and_a_closed_or_missing_note_is_not_an_error(
    client: TestClient, note: Path, home: Path
):
    session_id = new_session(client)
    link = home / "link.md"
    link.symlink_to(note)
    saved = open_notes(client, session_id, link, note, active=link).json()
    assert saved["notes"] == [{"path": str(note), "name": "algebra.md", "exists": True}]
    assert saved["active_path"] == str(note)
    note.unlink()
    assert not client.get(f"/api/files/notes/sessions/{session_id}").json()["notes"][0][
        "exists"
    ]
    assert read(client, note).status_code == 404


def test_notes_refuse_other_files_protected_places_and_bad_state(
    client: TestClient, note: Path, home: Path, tmp_path: Path
):
    session_id = new_session(client)
    text_file = home / "notes" / "plain.txt"
    text_file.write_text("plain")
    (home / ".ssh").mkdir()
    secret = home / ".ssh" / "keys.md"
    secret.write_text("secret")
    env_note = home / "notes" / ".env.md"
    for path in (text_file, secret, env_note):
        assert open_notes(client, session_id, path).status_code in (400, 403)
        assert read(client, path).status_code in (400, 403)
        assert write(client, path, "x", None).status_code in (400, 403)
    assert secret.read_text() == "secret" and not env_note.exists()
    assert read(client, Path("relative.md")).status_code == 400
    many = [home / "notes" / f"n{index}.md" for index in range(MAX_OPEN_NOTES + 1)]
    assert open_notes(client, session_id, *many).status_code == 400
    response = client.put(
        f"/api/files/notes/sessions/{session_id}",
        json={"paths": [str(note)], "active_path": "/elsewhere.md"},
    )
    assert response.status_code == 400
    assert open_notes(client, "missing", note).status_code == 404


def test_saving_needs_the_loaded_version_so_outside_edits_are_never_clobbered(
    client: TestClient, note: Path
):
    loaded = read(client, note).json()
    assert loaded["text"] == "# Algebra\n\nGroups have inverses.\n"
    saved = write(client, note, "# Algebra\n\nMine\n", loaded["version"])
    assert saved.status_code == 200
    assert note.read_text() == "# Algebra\n\nMine\n"

    note.write_text("Edited in another editor\n")
    stale = write(client, note, "Mine again\n", saved.json()["version"])
    assert stale.status_code == 409 and stale.json()["code"] == "note_changed"
    assert note.read_text() == "Edited in another editor\n"
    current = stale.json()["version"]
    assert current == note_version(b"Edited in another editor\n")
    assert write(client, note, "Mine again\n", current).status_code == 200
    assert note.read_text() == "Mine again\n"
    assert not [path for path in note.parent.iterdir() if path.name.endswith(".tmp")]


def test_a_note_deleted_on_disk_is_a_conflict_and_overwriting_recreates_it(
    client: TestClient, note: Path
):
    version = read(client, note).json()["version"]
    note.unlink()
    gone = write(client, note, "Recreated\n", version)
    assert gone.status_code == 409 and gone.json()["version"] is None
    assert write(client, note, "Recreated\n", None).status_code == 200
    assert note.read_text() == "Recreated\n"


def test_notes_must_be_utf8_text_within_two_mib(client: TestClient, home: Path):
    latin = home / "notes" / "latin.md"
    latin.write_bytes("caf\xe9".encode("latin-1"))
    assert read(client, latin).status_code == 415
    binary = home / "notes" / "binary.md"
    binary.write_bytes(b"a\0b")
    assert read(client, binary).status_code == 415
    large = home / "notes" / "large.md"
    assert write(client, large, "x" * (2 * 1024 * 1024 + 1), None).status_code == 413
    assert not large.exists()


def test_new_note_dialog_creates_an_empty_file_but_never_empties_an_existing_one(
    tmp_path: Path, home: Path
):
    fresh = home / "notes" / "fresh.md"
    with notes_client(tmp_path, fake_note_picker=str(fresh)) as client:
        assert client.post("/api/files/notes/pick-new").json() == {"path": str(fresh)}
        assert fresh.read_text() == ""
        fresh.write_text("Kept")
        assert client.post("/api/files/notes/pick-new").json() == {"path": str(fresh)}
        assert fresh.read_text() == "Kept"
        assert client.post("/api/files/notes/pick-open").json() == {"path": str(fresh)}


def test_note_dialogs_are_unavailable_without_a_native_or_fake_picker(
    client: TestClient,
):
    assert client.post("/api/files/notes/pick-open").status_code == 503
    assert client.post("/api/files/notes/pick-new").status_code == 503


def test_fake_note_picker_answers_for_browser_verification(
    monkeypatch: pytest.MonkeyPatch, home: Path
):
    monkeypatch.setenv("VERSTEHEN_VERIFY_TOKEN", VERIFY_TOKEN)
    monkeypatch.setenv("VERSTEHEN_FAKE_NOTE_PICKER", "/notes/a.md")
    assert load_settings().fake_note_picker == "/notes/a.md"
    monkeypatch.setenv("VERSTEHEN_FAKE_NOTE_PICKER", "")
    assert load_settings().fake_note_picker == ""
    monkeypatch.delenv("VERSTEHEN_FAKE_NOTE_PICKER")
    assert load_settings().fake_note_picker is None


def test_pasted_images_are_stored_beside_the_note_under_a_portable_link(
    client: TestClient, note: Path
):
    saved = client.post(
        "/api/files/notes/images",
        params={"note": str(note), "name": "My Screenshot.png"},
        content=PNG,
    )
    assert saved.status_code == 200
    src = saved.json()["src"]
    assert src.startswith("algebra.assets/") and src.endswith("-My-Screenshot.png")
    assert (note.parent / src).read_bytes() == PNG
    image = client.get("/api/files/notes/image", params={"note": str(note), "src": src})
    assert image.status_code == 200 and image.content == PNG
    assert image.headers["content-type"] == "image/png"
    refused = client.post(
        "/api/files/notes/images",
        params={"note": str(note), "name": "x.png"},
        content=b"not an image",
    )
    assert refused.status_code == 415


def test_image_links_keep_the_punctuation_obsidian_does_not_decode(
    client: TestClient, note: Path
):
    named = note.with_name("Histograms, A&B (1).md")
    named.write_text("# Histograms\n")
    src = client.post(
        "/api/files/notes/images",
        params={"note": str(named), "name": "image.png"},
        content=PNG,
    ).json()["src"]
    assert src.startswith("Histograms,%20A&B%20%281%29.assets/")
    image = client.get(
        "/api/files/notes/image", params={"note": str(named), "src": src}
    )
    assert image.status_code == 200 and image.content == PNG


def test_note_images_resolve_relative_links_but_refuse_others(
    client: TestClient, note: Path, home: Path
):
    (home / "figures").mkdir()
    (home / "figures" / "plot.png").write_bytes(PNG)
    shown = client.get(
        "/api/files/notes/image",
        params={"note": str(note), "src": "../figures/plot.png"},
    )
    assert shown.status_code == 200
    for src in ("/etc/passwd.png", "https://example.com/a.png", "algebra.md"):
        response = client.get(
            "/api/files/notes/image", params={"note": str(note), "src": src}
        )
        assert response.status_code in (400, 415)
    (home / ".ssh").mkdir()
    (home / ".ssh" / "key.png").write_bytes(PNG)
    protected = client.get(
        "/api/files/notes/image", params={"note": str(note), "src": "../.ssh/key.png"}
    )
    assert protected.status_code == 403


def extraction_script(tmp_path: Path) -> Path:
    script = tmp_path / "script.json"
    findings = {
        "propositions": [
            {
                "id": "p1",
                "name": "Inverses",
                "statement": "Groups have inverses",
                "messageId": "m1",
            }
        ],
        "chains": [],
    }
    script.write_text(
        json.dumps(
            [
                {
                    "role": "extractor",
                    "tool_calls": [{"name": "submit_findings", "arguments": findings}],
                },
                {
                    "role": "auditor",
                    "tool_calls": [
                        {"name": "submit_review", "arguments": {"links": []}}
                    ],
                },
            ]
        )
    )
    return script


def test_only_extract_sends_the_saved_note_to_the_notes_importer(
    tmp_path: Path, home: Path, note: Path
):
    with notes_client(
        tmp_path, fake_model_script=extraction_script(tmp_path)
    ) as client:
        client.put(
            "/api/settings",
            json={"models": {"cheap": {"account": "fake", "model": "fake"}}},
        )
        session_id = new_session(client)
        open_notes(client, session_id, note, active=note)
        version = read(client, note).json()["version"]
        write(client, note, "# Algebra\n\nGroups have inverses.\n", version)
        assert not any(
            source["kind"] == "notes"
            for source in client.get("/api/graph/sources").json()["sources"]
        )

        result = client.post("/api/files/notes/extract", json={"path": str(note)})
        assert result.json()["ok"] and result.json()["outcome"] == "completed"
        assert result.json()["file_path"] == "notes/algebra.md"
        sources = client.get("/api/graph/sources").json()["sources"]
        assert [source["label"] for source in sources if source["kind"] == "notes"]
        assert len(client.get("/api/graph").json()["propositions"]) == 1
        files = client.get(f"/api/files/sessions/{session_id}").json()
        assert files["attachments"] == []


def test_a_note_outside_home_extracts_under_a_relative_name(tmp_path: Path, home: Path):
    outside = tmp_path / "drive" / "physics.md"
    outside.parent.mkdir()
    outside.write_text("# Physics\n\nForce is mass times acceleration.\n")
    with notes_client(
        tmp_path, fake_model_script=extraction_script(tmp_path)
    ) as client:
        client.put(
            "/api/settings",
            json={"models": {"cheap": {"account": "fake", "model": "fake"}}},
        )
        result = client.post("/api/files/notes/extract", json={"path": str(outside)})
        assert result.json()["file_path"] == str(outside.resolve()).lstrip("/")
        assert client.get("/api/graph/sources").status_code == 200


def test_extract_refuses_an_empty_or_unreadable_note(client: TestClient, home: Path):
    empty = home / "notes" / "empty.md"
    empty.write_text("  \n")
    response = client.post("/api/files/notes/extract", json={"path": str(empty)})
    assert response.status_code == 400
    missing = client.post(
        "/api/files/notes/extract", json={"path": str(home / "notes" / "gone.md")}
    )
    assert missing.status_code == 404


def test_concurrent_saves_of_one_version_let_only_the_first_through(
    client: TestClient, note: Path
):
    version = read(client, note).json()["version"]
    app = client.app
    service = app.state.session_notes_service  # type: ignore[attr-defined]

    async def both():
        return await asyncio.gather(
            service.write(str(note), "First\n", version),
            service.write(str(note), "Second\n", version),
        )

    assert client.portal is not None
    first, second = client.portal.call(both)
    assert getattr(first, "version", None) == note_version(b"First\n")
    assert getattr(second, "status", None) == 409
    assert note.read_text() == "First\n"


def attach(client: TestClient, session_id: str, *paths: Path) -> None:
    client.post(
        f"/api/files/sessions/{session_id}/attachments",
        json={"paths": [str(path) for path in paths]},
    )


def create_note(client: TestClient, session_id: str, directory: Path, name: str):
    return client.post(
        "/api/files/notes/create",
        json={"session_id": session_id, "directory": str(directory), "name": name},
    )


def create_folder(client: TestClient, session_id: str, directory: Path, name: str):
    return client.post(
        "/api/files/notes/folders",
        json={"session_id": session_id, "directory": str(directory), "name": name},
    )


def test_create_note_in_folder_appends_md_and_preserves_existing_files(
    client: TestClient, home: Path
):
    folder = home / "notes"
    session_id = new_session(client)
    attach(client, session_id, folder)
    created = create_note(client, session_id, folder, "deduction")
    assert created.status_code == 200
    target = folder / "deduction.md"
    assert created.json()["path"] == str(target.resolve())
    assert target.read_text() == ""

    target.write_text("# Keep me\n")
    reopened = create_note(client, session_id, folder, "deduction.md")
    assert reopened.status_code == 200
    assert target.read_text() == "# Keep me\n"

    markdown = create_note(client, session_id, folder, "outline.markdown")
    assert markdown.status_code == 200
    assert (folder / "outline.markdown").is_file()


def test_create_note_in_folder_refuses_bad_names_and_protected_or_missing_folders(
    client: TestClient, home: Path
):
    folder = home / "notes"
    session_id = new_session(client)
    attach(client, session_id, folder)
    for bad in ("", "   ", "../escape", "sub/file", "a\\b", ".", "..", ".md"):
        assert create_note(client, session_id, folder, bad).status_code == 400

    missing = create_note(client, session_id, folder / "no-such-folder", "note")
    assert missing.status_code == 404

    protected = home / ".ssh"
    protected.mkdir()
    denied = create_note(client, session_id, protected, "note")
    assert denied.status_code == 403
    assert "protected" in denied.json()["error"]
    assert create_note(client, session_id, folder, ".env").status_code == 403
    assert create_folder(client, session_id, folder, ".env").status_code == 403


def test_creating_is_confined_to_the_sessions_folders_and_the_collection(
    client: TestClient, home: Path, tmp_path: Path
):
    attached, elsewhere = home / "notes", home / "elsewhere"
    elsewhere.mkdir()
    session_id, other_id = new_session(client), new_session(client)
    attach(client, session_id, attached)
    (attached / "escape").symlink_to(elsewhere, target_is_directory=True)
    for directory in (elsewhere, attached / "escape", home):
        assert create_note(client, session_id, directory, "n").status_code == 403
        assert create_folder(client, session_id, directory, "f").status_code == 403
    assert create_note(client, other_id, attached, "n").status_code == 403
    assert create_note(client, "missing", attached, "n").status_code == 404
    (attached / "trap.md").symlink_to(elsewhere / "trap.md")
    assert create_note(client, session_id, attached, "trap").status_code == 403
    assert list(elsewhere.iterdir()) == []

    assert create_note(client, other_id, collection(client), "mine").status_code == 200


def test_creating_follows_folders_the_session_inherits(client: TestClient, home: Path):
    library = home / "library"
    library.mkdir()
    folder_id = client.post(
        "/api/graph/sources",
        json={"action": "create-folder", "name": "Shelf", "parent_id": None},
    ).json()["created_folder_id"]
    client.post(
        f"/api/files/folders/{folder_id}/attachments",
        json={"paths": [str(library)]},
    )
    session_id = new_session(client)
    assert create_folder(client, session_id, library, "rings").status_code == 403
    client.post(
        "/api/graph/sources",
        json={
            "action": "move",
            "kind": "source",
            "id": session_id,
            "parent_id": folder_id,
        },
    )
    assert create_folder(client, session_id, library, "rings").status_code == 200
    assert (library / "rings").is_dir()


def test_a_root_retargeted_to_a_link_grants_nothing(client: TestClient, home: Path):
    library, elsewhere = home / "library", home / "elsewhere"
    library.mkdir()
    elsewhere.mkdir()
    session_id = new_session(client)
    attach(client, session_id, library)
    library.rmdir()
    library.symlink_to(elsewhere, target_is_directory=True)
    assert create_note(client, session_id, library, "n").status_code == 403
    assert list(elsewhere.iterdir()) == []


def collection(client: TestClient) -> Path:
    return Path(client.get("/api/files/notes/collection").json()["path"])


def fill(root: Path) -> None:
    """A collection with a nested note, an image beside a note, and links in and out."""
    (root / "algebra" / "groups.assets").mkdir(parents=True)
    (root / "algebra" / "groups.md").write_text("![](groups.assets/a.png)\n")
    (root / "algebra" / "groups.assets" / "a.png").write_bytes(b"\x89PNG")
    (root / "inbox.md").write_text("# Inbox\n")
    (root / "shortcut.md").symlink_to("inbox.md")
    outside = root.parent / "outside"
    outside.mkdir(exist_ok=True)
    (outside / "keep.md").write_text("outside\n")
    (root / "outside-link").symlink_to(outside)


def test_the_collection_defaults_to_the_notes_folder_in_app_data_and_is_listed_for_sessions(
    client: TestClient, tmp_path: Path
):
    root = collection(client)
    assert root == tmp_path / "data" / "notes"
    assert root.is_dir()
    assert client.get("/api/files/notes/collection").json()["is_default"] is True
    (root / "first.md").write_text("# First\n")
    session_id = new_session(client)
    state = client.get(f"/api/files/sessions/{session_id}").json()
    assert state["notes_collection"] == str(root)
    assert state["attachments"] == []
    tree = client.get(
        f"/api/files/sessions/{session_id}/tree", params={"root": str(root)}
    )
    assert [entry["name"] for entry in tree.json()] == ["first.md"]


def test_the_tutor_and_file_viewer_get_nothing_from_the_collection(client: TestClient):
    root = collection(client)
    (root / "private.md").write_text("secret\n")
    session_id = new_session(client)
    content = client.get(
        f"/api/files/sessions/{session_id}/content",
        params={"path": str(root / "private.md")},
    )
    assert content.status_code == 403


def test_new_folders_are_created_at_any_depth_without_replacing_anything(
    client: TestClient, home: Path
):
    root = collection(client)
    session_id = new_session(client)
    created = create_folder(client, session_id, root, "algebra")
    assert created.json()["path"] == str(root / "algebra")
    nested = create_folder(client, session_id, root / "algebra", "groups")
    assert Path(nested.json()["path"]).is_dir()
    (root / "algebra" / "groups" / "keep.md").write_text("kept\n")
    again = create_folder(client, session_id, root / "algebra", "groups")
    assert again.status_code == 409
    assert (root / "algebra" / "groups" / "keep.md").read_text() == "kept\n"
    for bad in ("", "a/b", "..", "."):
        assert create_folder(client, session_id, root, bad).status_code == 400
    (home / ".ssh").mkdir()
    protected = create_folder(client, session_id, home / ".ssh", "keys")
    assert protected.status_code == 403
    assert "protected" in protected.json()["error"]


def test_using_an_existing_folder_switches_and_leaves_the_previous_collection(
    client: TestClient, home: Path, tmp_path: Path
):
    previous = collection(client)
    (previous / "old.md").write_text("old\n")
    chosen = home / "Documents" / "notes"
    chosen.mkdir(parents=True)
    used = client.post("/api/files/notes/collection/use", json={"path": str(chosen)})
    assert used.json() == {"path": str(chosen), "is_default": False, "warning": None}
    assert (previous / "old.md").read_text() == "old\n"
    with notes_client(tmp_path) as restarted:
        assert collection(restarted) == chosen


@pytest.mark.parametrize(
    "target", ["relative/notes", "{home}/missing", "{home}/.ssh", "{home}", "{data}"]
)
def test_using_a_folder_refuses_missing_protected_or_too_broad_places(
    client: TestClient, home: Path, tmp_path: Path, target: str
):
    (home / ".ssh").mkdir()
    path = target.format(home=home, data=tmp_path / "data")
    refused = client.post("/api/files/notes/collection/use", json={"path": path})
    assert refused.status_code in (400, 403, 404)
    assert collection(client) == tmp_path / "data" / "notes"


def test_moving_copies_everything_repoints_open_notes_and_removes_the_originals(
    client: TestClient, home: Path, tmp_path: Path
):
    source = collection(client)
    fill(source)
    elsewhere = home / "elsewhere.md"
    elsewhere.write_text("unrelated\n")
    first, second = new_session(client), new_session(client)
    open_notes(client, first, source / "algebra" / "groups.md", elsewhere)
    open_notes(client, second, source / "inbox.md", active=source / "inbox.md")
    target = home / "Notes"

    moved = client.post("/api/files/notes/collection/move", json={"path": str(target)})

    assert moved.json() == {"path": str(target), "is_default": False, "warning": None}
    assert not source.exists()
    assert (target / "algebra" / "groups.assets" / "a.png").read_bytes() == b"\x89PNG"
    assert (target / "shortcut.md").readlink() == Path("inbox.md")
    assert (target / "outside-link").is_symlink()
    assert (tmp_path / "data" / "outside" / "keep.md").read_text() == "outside\n"
    notes = client.get(f"/api/files/notes/sessions/{first}").json()["notes"]
    assert [note["path"] for note in notes] == [
        str(target / "algebra" / "groups.md"),
        str(elsewhere),
    ]
    reopened = client.get(f"/api/files/notes/sessions/{second}").json()
    assert reopened["active_path"] == str(target / "inbox.md")
    assert not list(target.glob(".moving-*"))


def test_moving_into_an_existing_empty_folder_works_but_never_overwrites(
    client: TestClient, home: Path
):
    source = collection(client)
    (source / "kept.md").write_text("kept\n")
    busy = home / "busy"
    busy.mkdir()
    (busy / "theirs.md").write_text("theirs\n")
    refused = client.post("/api/files/notes/collection/move", json={"path": str(busy)})
    assert refused.status_code == 409
    assert (busy / "theirs.md").read_text() == "theirs\n"
    assert (source / "kept.md").read_text() == "kept\n"

    empty = home / "empty"
    empty.mkdir()
    chosen = empty.stat().st_ino
    moved = client.post("/api/files/notes/collection/move", json={"path": str(empty)})
    assert moved.status_code == 200
    assert (empty / "kept.md").read_text() == "kept\n"
    assert empty.stat().st_ino == chosen
    assert sorted(path.name for path in empty.iterdir()) == ["kept.md"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores folder permissions")
def test_moving_into_an_empty_folder_needs_no_write_access_beside_it(
    client: TestClient, home: Path
):
    source = collection(client)
    (source / "kept.md").write_text("kept\n")
    locked = home / "locked"
    target = locked / "Notes"
    target.mkdir(parents=True)
    locked.chmod(0o555)
    try:
        moved = client.post(
            "/api/files/notes/collection/move", json={"path": str(target)}
        )
    finally:
        locked.chmod(0o755)
    assert moved.status_code == 200
    assert (target / "kept.md").read_text() == "kept\n"
    assert sorted(path.name for path in locked.iterdir()) == ["Notes"]


def test_moving_refuses_folders_inside_or_around_the_collection(
    client: TestClient, home: Path
):
    chosen = home / "chosen"
    chosen.mkdir()
    client.post("/api/files/notes/collection/use", json={"path": str(chosen)})
    for target in (chosen, chosen / "inner", home / "notes-link"):
        if target.name == "notes-link":
            target.symlink_to(chosen / "inner", target_is_directory=True)
        refused = client.post(
            "/api/files/notes/collection/move", json={"path": str(target)}
        )
        assert refused.status_code == 400
    assert collection(client) == chosen


def test_a_failed_copy_moves_nothing(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
):
    source = collection(client)
    (source / "kept.md").write_text("kept\n")

    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copytree", fail)
    refused = client.post(
        "/api/files/notes/collection/move", json={"path": str(home / "Notes")}
    )
    assert refused.status_code == 403
    assert not (home / "Notes").exists()
    assert (source / "kept.md").read_text() == "kept\n"
    assert collection(client) == source


def test_a_failed_copy_keeps_the_chosen_folder_and_files_added_to_it_meanwhile(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
):
    source = collection(client)
    (source / "kept.md").write_text("kept\n")
    chosen = home / "Notes"
    chosen.mkdir()
    copy = shutil.copytree

    def copy_then_fail(*args: object, **kwargs: object) -> None:
        copy(*args, **kwargs)  # type: ignore[arg-type]
        (chosen / "synced.md").write_text("from another device\n")
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copytree", copy_then_fail)
    refused = client.post(
        "/api/files/notes/collection/move", json={"path": str(chosen)}
    )
    assert refused.status_code == 403
    assert sorted(path.name for path in chosen.iterdir()) == ["synced.md"]
    assert (source / "kept.md").read_text() == "kept\n"
    assert collection(client) == source


def test_a_name_that_appears_in_the_target_during_the_copy_is_never_overwritten(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
):
    source = collection(client)
    (source / "a.md").write_text("ours\n")
    (source / "b.md").write_text("ours\n")
    chosen = home / "Notes"
    copy = shutil.copytree

    def copy_then_collide(*args: object, **kwargs: object) -> None:
        copy(*args, **kwargs)  # type: ignore[arg-type]
        (chosen / "b.md").write_text("theirs\n")

    monkeypatch.setattr(shutil, "copytree", copy_then_collide)
    refused = client.post(
        "/api/files/notes/collection/move", json={"path": str(chosen)}
    )
    assert refused.status_code == 409
    assert sorted(path.name for path in chosen.iterdir()) == ["b.md"]
    assert (chosen / "b.md").read_text() == "theirs\n"
    assert (source / "a.md").read_text() == "ours\n"
    assert collection(client) == source


def test_a_failed_save_after_copying_keeps_the_originals_and_the_old_location(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
):
    source = collection(client)
    (source / "kept.md").write_text("kept\n")

    async def fail(*args: object) -> None:
        raise RuntimeError("database locked")

    monkeypatch.setattr(SessionNotesStore, "move_root", fail)
    with pytest.raises(RuntimeError):
        client.post(
            "/api/files/notes/collection/move", json={"path": str(home / "Notes")}
        )
    assert not (home / "Notes").exists()
    assert (source / "kept.md").read_text() == "kept\n"
    assert collection(client) == source


def test_a_failed_save_removes_only_the_copies_and_keeps_the_chosen_folder(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
):
    source = collection(client)
    fill(source)
    chosen = home / "Notes"
    chosen.mkdir()

    async def fail(*args: object) -> None:
        (chosen / "synced.md").write_text("from another device\n")
        (chosen / "algebra" / "mine.md").write_text("added meanwhile\n")
        raise RuntimeError("database locked")

    monkeypatch.setattr(SessionNotesStore, "move_root", fail)
    with pytest.raises(RuntimeError):
        client.post("/api/files/notes/collection/move", json={"path": str(chosen)})
    assert sorted(path.relative_to(chosen) for path in chosen.rglob("*")) == [
        Path("algebra"),
        Path("algebra/mine.md"),
        Path("synced.md"),
    ]
    assert (source / "algebra" / "groups.assets" / "a.png").read_bytes() == b"\x89PNG"
    assert (home.parent / "data" / "outside" / "keep.md").read_text() == "outside\n"
    assert collection(client) == source


def test_files_written_to_the_old_folder_during_the_move_are_kept_there(
    client: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
):
    source = collection(client)
    fill(source)
    (source / "edited.md").write_text("before\n")
    chosen = home / "Notes"
    copy = shutil.copytree

    def copy_while_syncing(*args: object, **kwargs: object) -> None:
        copy(*args, **kwargs)  # type: ignore[arg-type]
        if args[0] != source:
            return
        (source / "algebra" / "synced.md").write_text("from another device\n")
        (source / "edited.md").write_text("after\n")

    monkeypatch.setattr(shutil, "copytree", copy_while_syncing)
    moved = client.post("/api/files/notes/collection/move", json={"path": str(chosen)})

    assert moved.status_code == 200
    assert moved.json()["warning"] == NOT_REMOVED.format(path=source)
    assert sorted(path.relative_to(source) for path in source.rglob("*")) == [
        Path("algebra"),
        Path("algebra/synced.md"),
        Path("edited.md"),
    ]
    assert (source / "edited.md").read_text() == "after\n"
    assert (chosen / "edited.md").read_text() == "before\n"
    assert (chosen / "algebra" / "groups.md").exists()
    assert (home.parent / "data" / "outside" / "keep.md").read_text() == "outside\n"
    assert collection(client) == chosen


def test_moving_a_missing_custom_folder_is_refused_and_keeps_it_selected(
    client: TestClient, home: Path
):
    chosen = home / "drive" / "notes"
    chosen.mkdir(parents=True)
    client.post("/api/files/notes/collection/use", json={"path": str(chosen)})
    chosen.rmdir()
    refused = client.post(
        "/api/files/notes/collection/move", json={"path": str(home / "Notes")}
    )
    assert refused.status_code == 404
    assert not (home / "Notes").exists()
    assert collection(client) == chosen


def test_show_folder_opens_the_collection_only_where_a_native_shell_exists(
    client: TestClient, tmp_path: Path, home: Path
):
    assert client.post("/api/files/notes/collection/show").status_code == 503
    (tmp_path / "desktop").mkdir()
    with notes_client(tmp_path / "desktop", fake_note_picker="") as desktop:
        assert desktop.post("/api/files/notes/collection/show").status_code == 204
        picker = desktop.app.state.note_picker  # type: ignore[attr-defined]
        assert picker.shown_folders == [str(collection(desktop))]


def test_a_data_folder_reached_through_a_link_gives_a_canonical_default(
    tmp_path: Path, home: Path
):
    (tmp_path / "real").mkdir()
    (tmp_path / "data").symlink_to(tmp_path / "real", target_is_directory=True)
    with notes_client(tmp_path) as client:
        root = collection(client)
        assert root == tmp_path / "real" / "notes"
        (root / "first.md").write_text("# First\n")
        session_id = new_session(client)
        tree = client.get(
            f"/api/files/sessions/{session_id}/tree", params={"root": str(root)}
        )
        assert [entry["name"] for entry in tree.json()] == ["first.md"]
        assert create_note(client, session_id, root, "second").status_code == 200
        used = client.post(
            "/api/files/notes/collection/use",
            json={"path": str(tmp_path / "data" / "notes")},
        )
        assert used.json()["is_default"] is True


def test_moving_refuses_a_collection_that_now_leads_somewhere_else(
    client: TestClient, home: Path, tmp_path: Path
):
    source = collection(client)
    shutil.rmtree(source)
    redirected = home / "Documents"
    redirected.mkdir()
    (redirected / "theirs.md").write_text("theirs\n")
    source.symlink_to(redirected, target_is_directory=True)
    refused = client.post(
        "/api/files/notes/collection/move", json={"path": str(home / "Notes")}
    )
    assert refused.status_code == 409
    assert (redirected / "theirs.md").read_text() == "theirs\n"
    assert source.is_symlink()
    assert not (home / "Notes").exists()


def test_folder_scoped_note_create_read_save_and_validation(
    client: TestClient, home: Path
):
    top_dir = home / "top"
    sub_dir = home / "sub"
    outside = home / "outside"
    for path in (top_dir, sub_dir, outside):
        path.mkdir()
    top = client.post(
        "/api/graph/sources",
        json={"action": "create-folder", "name": "Top", "parent_id": None},
    ).json()["created_folder_id"]
    low = client.post(
        "/api/graph/sources",
        json={"action": "create-folder", "name": "Low", "parent_id": top},
    ).json()["created_folder_id"]
    client.post(f"/api/files/folders/{top}/attachments", json={"paths": [str(top_dir)]})
    client.post(f"/api/files/folders/{low}/attachments", json={"paths": [str(sub_dir)]})

    # Validation: require exactly one owner
    assert (
        client.post(
            "/api/files/notes/create",
            json={"directory": str(sub_dir), "name": "bad"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/files/notes/create",
            json={
                "session_id": "s1",
                "folder_id": low,
                "directory": str(sub_dir),
                "name": "bad",
            },
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/files/notes/create",
            json={"folder_id": "missing", "directory": str(sub_dir), "name": "bad"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/files/notes/create",
            json={"folder_id": low, "directory": str(outside), "name": "bad"},
        ).status_code
        == 403
    )

    created_folder = client.post(
        "/api/files/notes/folders",
        json={"folder_id": low, "directory": str(top_dir), "name": "week1"},
    )
    assert created_folder.status_code == 200
    created_note = client.post(
        "/api/files/notes/create",
        json={
            "folder_id": low,
            "directory": created_folder.json()["path"],
            "name": "lec",
        },
    )
    assert created_note.status_code == 200
    note_path = Path(created_note.json()["path"])
    assert note_path == top_dir / "week1" / "lec.md"

    version = read(client, note_path).json()["version"]
    saved = write(client, note_path, "# Week 1\n\nGroups have inverses.\n", version)
    assert saved.status_code == 200
    assert (
        read(client, note_path).json()["text"] == "# Week 1\n\nGroups have inverses.\n"
    )

    in_collection = client.post(
        "/api/files/notes/create",
        json={"folder_id": low, "directory": str(collection(client)), "name": "mine"},
    )
    assert in_collection.status_code == 200


def test_extract_note_places_source_into_requested_folder(tmp_path: Path, home: Path):
    note_path = home / "notes" / "course.md"
    note_path.write_text("# Course\n\nGroups have inverses.\n")
    with notes_client(
        tmp_path, fake_model_script=extraction_script(tmp_path)
    ) as client:
        client.put(
            "/api/settings",
            json={"models": {"cheap": {"account": "fake", "model": "fake"}}},
        )
        folder_id = client.post(
            "/api/graph/sources",
            json={"action": "create-folder", "name": "Course", "parent_id": None},
        ).json()["created_folder_id"]
        assert (
            client.post(
                "/api/files/notes/extract",
                json={"path": str(note_path), "folder_id": "missing"},
            ).status_code
            == 404
        )
        result = client.post(
            "/api/files/notes/extract",
            json={"path": str(note_path), "folder_id": folder_id},
        )
        assert result.status_code == 200 and result.json()["ok"] is True
        directory = client.get("/api/graph/sources").json()
        source = next(s for s in directory["sources"] if s["kind"] == "notes")
        assert (
            directory["organization"]["placements"][source["id"]]["folder_id"]
            == folder_id
        )


def test_extract_note_from_foldered_session_places_source_in_session_folder(
    tmp_path: Path, home: Path
):
    note_dir = home / "uni" / "vault" / "WBS"
    note_dir.mkdir(parents=True)
    note_path = note_dir / "draft.md"
    note_path.write_text("# Logic\n\nImplication equals disjunction.\n")
    with notes_client(
        tmp_path, fake_model_script=extraction_script(tmp_path)
    ) as client:
        client.put(
            "/api/settings",
            json={"models": {"cheap": {"account": "fake", "model": "fake"}}},
        )
        folder_id = client.post(
            "/api/graph/sources",
            json={"action": "create-folder", "name": "WBS", "parent_id": None},
        ).json()["created_folder_id"]
        session_id = client.post("/api/sessions", json={"folder_id": folder_id}).json()[
            "id"
        ]
        result = client.post(
            "/api/files/notes/extract",
            json={"path": str(note_path), "session_id": session_id},
        )
        assert result.status_code == 200 and result.json()["ok"] is True
        directory = client.get("/api/graph/sources").json()
        source = next(s for s in directory["sources"] if s["kind"] == "notes")
        assert (
            directory["organization"]["placements"][source["id"]]["folder_id"]
            == folder_id
        )
        assert [f["name"] for f in directory["organization"]["folders"]] == ["WBS"]


def test_extract_note_from_unfiled_session_lands_unfiled_without_creating_path_folders(
    tmp_path: Path, home: Path
):
    note_dir = home / "uni" / "vault" / "WBS"
    note_dir.mkdir(parents=True)
    note_path = note_dir / "draft.md"
    note_path.write_text("# Logic\n\nImplication equals disjunction.\n")
    with notes_client(
        tmp_path, fake_model_script=extraction_script(tmp_path)
    ) as client:
        client.put(
            "/api/settings",
            json={"models": {"cheap": {"account": "fake", "model": "fake"}}},
        )
        session_id = client.post("/api/sessions", json={}).json()["id"]
        result = client.post(
            "/api/files/notes/extract",
            json={"path": str(note_path), "session_id": session_id},
        )
        assert result.status_code == 200 and result.json()["ok"] is True
        directory = client.get("/api/graph/sources").json()
        source = next(s for s in directory["sources"] if s["kind"] == "notes")
        assert (
            directory["organization"]["placements"][source["id"]]["folder_id"] is None
        )
        assert directory["organization"]["folders"] == []
