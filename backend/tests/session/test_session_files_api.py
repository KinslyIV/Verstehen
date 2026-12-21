import asyncio
import os
from contextlib import contextmanager
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from verstehen.app import DESKTOP_CSP, create_app
from verstehen.config import TOKEN_COOKIE, Settings, load_settings
from verstehen.session.files import (
    MAX_ATTACHED_PATHS,
    PREVIEW_SIZE_LIMITS,
    preview_kind,
)
from verstehen.teaching.images import MAX_IMAGE_BYTES
from verstehen.terminal.folder_picker import StaticFilePicker, StaticFolderPicker

VERIFY_TOKEN = "verify-token-" * 8
SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "content-security-policy": "sandbox",
    "cache-control": "no-store",
}


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    return path


@pytest.fixture
def client(tmp_path: Path, home: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    settings = Settings(data_dir, verify_token=VERIFY_TOKEN)
    with TestClient(
        create_app(settings),
        base_url="http://localhost",
        cookies={TOKEN_COOKIE: VERIFY_TOKEN},
    ) as client:
        yield client


@pytest.fixture
def session_id(client: TestClient) -> str:
    return client.post("/api/sessions", json={}).json()["id"]


@pytest.fixture
def library(tmp_path: Path) -> Path:
    root = tmp_path / "library"
    (root / "notes").mkdir(parents=True)
    (root / "notes" / "ch1.md").write_text("# One")
    (root / "paper.pdf").write_bytes(b"%PDF-1.4 fake")
    (root / "code.py").write_text("print(1)")
    (root / "figure.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    return root


def attach(client: TestClient, session_id: str, *paths: Path):
    return client.post(
        f"/api/files/sessions/{session_id}/attachments",
        json={"paths": [str(path) for path in paths]},
    )


def content(client: TestClient, session_id: str, path: Path | str):
    return client.get(
        f"/api/files/sessions/{session_id}/content", params={"path": str(path)}
    )


def tree(client: TestClient, session_id: str, root: Path, rel: str = ""):
    return client.get(
        f"/api/files/sessions/{session_id}/tree", params={"root": str(root), "rel": rel}
    )


def test_files_routes_exist_only_in_desktop_or_verify_windows(
    tmp_path: Path, home: Path
):
    routes = (
        ("POST", "/api/files/pick-folder"),
        ("POST", "/api/files/pick-files"),
        ("GET", "/api/files/sessions/s1"),
        ("GET", "/api/files/folders/f1"),
        ("POST", "/api/files/folders/f1/attachments"),
        ("DELETE", "/api/files/folders/f1/attachments?path=/x"),
        ("GET", "/api/files/folders/f1/tree?root=/x"),
        ("GET", "/api/files/folders/f1/content?path=/x"),
        ("POST", "/api/files/folders/f1/reveal"),
        ("GET", "/api/files/sessions/s1/content?path=/x"),
        ("POST", "/api/files/pasted-image"),
    )
    for name, settings in {
        "server": Settings(tmp_path / "server", server=True, host="127.0.0.1"),
        "browser": Settings(tmp_path / "browser"),
    }.items():
        settings.data_dir.mkdir()
        with TestClient(create_app(settings), base_url="http://localhost") as client:
            for method, path in routes:
                assert client.request(method, path).status_code in (401, 404), name
    (tmp_path / "wrong").mkdir()
    settings = Settings(tmp_path / "wrong", verify_token=VERIFY_TOKEN)
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        for method, path in routes:
            assert client.request(method, path).status_code == 403
            wrong = client.request(
                method, path, headers={"Cookie": f"{TOKEN_COOKIE}=nope"}
            )
            assert wrong.status_code == 403


def paste(client: TestClient, path: Path | str):
    return client.post("/api/files/pasted-image", json={"path": str(path)})


def test_a_pasted_image_path_is_read_from_anywhere_on_the_laptop(
    client: TestClient, tmp_path: Path
):
    shot = tmp_path / "Pictures" / "Screen shot.PNG"
    shot.parent.mkdir()
    shot.write_bytes(b"png bytes")
    response = paste(client, shot)
    assert response.status_code == 200
    assert response.content == b"png bytes"
    assert response.headers["content-type"] == "image/png"


def test_a_pasted_path_that_is_unsafe_or_not_a_readable_image_is_refused(
    client: TestClient, tmp_path: Path, home: Path
):
    (home / ".ssh").mkdir()
    (home / ".ssh" / "key.png").write_bytes(b"secret")
    (tmp_path / "notes.txt").write_text("text")
    big = tmp_path / "big.png"
    with big.open("wb") as stream:
        stream.truncate(MAX_IMAGE_BYTES + 1)
    for path, status in (
        ("shot.png", 400),
        (home / ".ssh" / "key.png", 403),
        (tmp_path / "notes.txt", 415),
        (tmp_path / "missing.png", 404),
        (big, 413),
    ):
        response = paste(client, path)
        assert response.status_code == status, path
        assert response.json()["error"]


def test_unknown_and_non_local_code_sessions_are_refused_while_local_code_sessions_work(
    client: TestClient, tmp_path: Path, library: Path
):
    assert client.get("/api/files/sessions/missing").status_code == 404
    assert attach(client, "missing", library).status_code == 404

    project = tmp_path / "project"
    project.mkdir()
    code = client.post("/api/code/sessions", json={"folder": str(project)})
    assert code.status_code == 200
    code_id = code.json()["id"]

    initial = client.get(f"/api/files/sessions/{code_id}")
    assert initial.status_code == 200
    assert initial.json()["attachments"] == []

    attached = attach(client, code_id, library)
    assert attached.status_code == 200
    assert [item["path"] for item in attached.json()["attachments"]] == [str(library)]
    assert tree(client, code_id, library).status_code == 200
    assert content(client, code_id, library / "notes" / "ch1.md").status_code == 200

    tab_path = str(library / "notes" / "ch1.md")
    saved = client.put(
        f"/api/files/sessions/{code_id}/state",
        json={"tabs": [{"path": tab_path}], "active_path": tab_path, "tree_open": True},
    )
    assert saved.status_code == 200
    assert [item["path"] for item in saved.json()["viewer_state"]["tabs"]] == [tab_path]

    detached = client.delete(
        f"/api/files/sessions/{code_id}/attachments", params={"path": str(library)}
    )
    assert detached.status_code == 200
    assert detached.json()["attachments"] == []
    assert detached.json()["viewer_state"]["tabs"] == []

    folder_id = make_folder(client, "Course")
    attach_folder(client, folder_id, library)
    move_session(client, code_id, folder_id)
    inherited = client.get(f"/api/files/sessions/{code_id}").json()
    assert [(item["name"], item["folder_name"]) for item in inherited["inherited"]] == [
        ("library", "Course")
    ]
    assert content(client, code_id, library / "notes" / "ch1.md").status_code == 200

    sessions_store = cast(
        FastAPI, client.app
    ).state.session_files_service.sessions_store
    assert client.portal is not None
    remote_code = client.portal.call(
        lambda: sessions_store.create("Remote code", kind="code")
    )
    refused = client.get(f"/api/files/sessions/{remote_code.id}")
    assert refused.status_code == 409
    assert refused.json()["code"] == "code_session_not_local"
    assert attach(client, remote_code.id, library).status_code == 409


def test_attach_detach_and_dedupe_keep_the_disk_untouched(
    client: TestClient, session_id: str, library: Path
):
    paper = library / "paper.pdf"
    state = attach(client, session_id, library, paper, library).json()
    assert [
        (item["path"], item["kind"], item["name"], item["exists"])
        for item in state["attachments"]
    ] == [
        (str(library), "folder", "library", True),
        (str(paper), "file", "paper.pdf", True),
    ]
    assert state["attachments"][1]["preview"] == "pdf"
    assert len(attach(client, session_id, library).json()["attachments"]) == 2
    detached = client.delete(
        f"/api/files/sessions/{session_id}/attachments", params={"path": str(paper)}
    )
    assert [item["path"] for item in detached.json()["attachments"]] == [str(library)]
    assert paper.exists()
    paper.unlink()
    listed = client.get(f"/api/files/sessions/{session_id}").json()
    assert listed["attachments"][0]["exists"] is True


def test_missing_attachment_is_reported_not_failed(
    client: TestClient, session_id: str, library: Path
):
    paper = library / "paper.pdf"
    attach(client, session_id, paper)
    paper.unlink()
    item = client.get(f"/api/files/sessions/{session_id}").json()["attachments"][0]
    assert item["exists"] is False


def test_attach_refuses_protected_relative_and_more_than_64_roots(
    client: TestClient, session_id: str, home: Path, tmp_path: Path
):
    ssh = home / ".ssh"
    ssh.mkdir()
    assert attach(client, session_id, ssh).status_code == 400
    assert attach(client, session_id, Path("relative")).status_code == 400
    folders = []
    for index in range(MAX_ATTACHED_PATHS):
        folders.append(tmp_path / f"f{index}")
        folders[-1].mkdir()
    assert attach(client, session_id, *folders).status_code == 200
    extra = tmp_path / "extra"
    extra.mkdir()
    assert attach(client, session_id, extra).status_code == 400
    state = client.get(f"/api/files/sessions/{session_id}").json()
    assert len(state["attachments"]) == MAX_ATTACHED_PATHS


def test_tree_lists_one_sorted_level_and_hides_skipped_and_protected_entries(
    client: TestClient, session_id: str, library: Path, tmp_path: Path
):
    for skipped in (".git", "node_modules", "__pycache__", ".venv"):
        (library / skipped).mkdir()
    (library / ".env").write_text("SECRET=1")
    (library / ".env.local").write_text("SECRET=1")
    (library / "Zebra").mkdir()
    (library / "alpha.txt").write_text("a")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("s")
    (library / "escape").symlink_to(outside)
    (library / "escape.txt").symlink_to(outside / "secret.txt")
    inside = library / "alias.md"
    inside.symlink_to(library / "notes" / "ch1.md")
    attach(client, session_id, library)
    entries = tree(client, session_id, library).json()
    assert [(entry["name"], entry["kind"]) for entry in entries] == [
        ("notes", "folder"),
        ("Zebra", "folder"),
        ("alias.md", "file"),
        ("alpha.txt", "file"),
        ("code.py", "file"),
        ("figure.svg", "file"),
        ("paper.pdf", "file"),
    ]
    assert entries[3]["preview"] == "code" and entries[3]["size"] == 1
    assert entries[0]["preview"] is None
    nested = tree(client, session_id, library, "notes").json()
    assert [entry["name"] for entry in nested] == ["ch1.md"]
    assert nested[0]["path"] == str(library / "notes" / "ch1.md")


def test_tree_refuses_traversal_unattached_roots_and_denied_folders(
    client: TestClient, session_id: str, library: Path, tmp_path: Path
):
    attach(client, session_id, library)
    assert tree(client, session_id, library, "..").status_code == 400
    assert tree(client, session_id, library, "notes/../..").status_code == 400
    assert tree(client, session_id, library, str(tmp_path)).status_code == 400
    assert tree(client, session_id, library.parent).status_code == 403
    assert tree(client, session_id, library / "notes").status_code == 403
    assert tree(client, session_id, library, "missing").status_code == 404
    outside = tmp_path / "outside"
    outside.mkdir()
    (library / "escape").symlink_to(outside)
    assert tree(client, session_id, library, "escape").status_code == 403


def test_content_serves_each_preview_kind_with_hardened_headers(
    client: TestClient, session_id: str, library: Path
):
    attach(client, session_id, library)
    expected = {
        library / "paper.pdf": "application/pdf",
        library / "notes" / "ch1.md": "text/markdown; charset=utf-8",
        library / "code.py": "text/plain; charset=utf-8",
        library / "figure.svg": "image/svg+xml",
    }
    for path, media_type in expected.items():
        response = content(client, session_id, path)
        assert response.status_code == 200, path
        assert response.headers["content-type"] == media_type
        for name, value in SECURITY_HEADERS.items():
            assert response.headers[name] == value
    assert content(client, session_id, library / "code.py").content == b"print(1)"


def test_content_serves_a_single_attached_file_but_not_its_siblings(
    client: TestClient, session_id: str, library: Path
):
    attach(client, session_id, library / "code.py")
    assert content(client, session_id, library / "code.py").status_code == 200
    assert content(client, session_id, library / "notes" / "ch1.md").status_code == 403
    assert content(client, session_id, "relative.md").status_code == 400


def test_preview_reports_a_missing_attached_folder(
    client: TestClient, session_id: str, library: Path
):
    attach(client, session_id, library)
    library.rename(library.with_name("moved"))
    assert content(client, session_id, library / "paper.pdf").status_code == 404


def test_a_folder_attachment_cannot_be_replaced_by_a_file(
    client: TestClient, session_id: str, library: Path
):
    folder = library / "notes.md"
    folder.mkdir()
    attach(client, session_id, folder)
    folder.rmdir()
    folder.write_text("replacement")
    assert content(client, session_id, folder).status_code == 403


def test_preview_needs_a_readable_root_or_another_attachment(
    client: TestClient, session_id: str, library: Path
):
    attach(client, session_id, library, library / "paper.pdf")
    library.chmod(0o111)
    try:
        if os.access(library, os.R_OK):
            pytest.skip("This user can read search-only directories")
        assert content(client, session_id, library / "code.py").status_code == 403
        assert content(client, session_id, library / "paper.pdf").status_code == 200
    finally:
        library.chmod(0o700)


def test_content_refuses_detached_files_and_symlink_escapes(
    client: TestClient, session_id: str, library: Path, tmp_path: Path
):
    attach(client, session_id, library)
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    (library / "link.txt").symlink_to(outside)
    assert content(client, session_id, library / "link.txt").status_code == 403
    assert content(client, session_id, outside).status_code == 403
    traversal = library / "notes" / ".." / ".." / "outside.txt"
    assert content(client, session_id, traversal).status_code == 403
    client.delete(
        f"/api/files/sessions/{session_id}/attachments", params={"path": str(library)}
    )
    assert content(client, session_id, library / "code.py").status_code == 403


def test_content_refuses_sensitive_paths_inside_an_attached_folder(
    client: TestClient, session_id: str, tmp_path: Path
):
    data_dir = tmp_path / "data"
    (data_dir / "plugins" / "p1" / "data").mkdir(parents=True)
    (data_dir / "plugins" / "p1" / "data" / "notes.txt").write_text("secret")
    (data_dir / "credentials.json").write_text("{}")
    (data_dir / "verstehen.db").write_bytes(b"SQLite")
    (data_dir / "plain.txt").write_text("fine")
    (data_dir / ".env").write_text("SECRET=1")
    attach(client, session_id, tmp_path)
    for path in (
        data_dir / "plugins" / "p1" / "data" / "notes.txt",
        data_dir / "credentials.json",
        data_dir / "verstehen.db",
        data_dir / ".env",
    ):
        assert content(client, session_id, path).status_code == 403, path
    assert content(client, session_id, data_dir / "plain.txt").status_code == 200
    names = [
        entry["name"] for entry in tree(client, session_id, tmp_path, "data").json()
    ]
    assert "credentials.json" not in names and ".env" not in names
    assert "verstehen.db" not in names


def test_content_refuses_oversized_unsupported_and_binary_files(
    client: TestClient, session_id: str, library: Path
):
    (library / "big.md").write_bytes(b"a" * (PREVIEW_SIZE_LIMITS["markdown"] + 1))
    (library / "tool.bin").write_bytes(b"\x7fELF")
    (library / "binary.txt").write_bytes(b"abc\x00def")
    attach(client, session_id, library)
    assert content(client, session_id, library / "big.md").status_code == 413
    assert content(client, session_id, library / "tool.bin").status_code == 415
    assert content(client, session_id, library / "binary.txt").status_code == 415
    assert content(client, session_id, library / "gone.md").status_code == 404
    assert content(client, session_id, library / "notes").status_code in (403, 415)


def test_preview_kind_by_name():
    kinds = {
        "a.PDF": "pdf",
        "a.md": "markdown",
        "a.PNG": "image",
        "a.py": "code",
        "Makefile": "code",
        ".gitignore": "code",
        "a.exe": "unsupported",
        "noext": "unsupported",
    }
    assert {name: preview_kind(Path(name)) for name in kinds} == kinds


def test_detach_closes_tabs_that_lose_their_root(
    client: TestClient, session_id: str, library: Path, tmp_path: Path
):
    other = tmp_path / "other.md"
    other.write_text("x")
    attach(client, session_id, library, other)
    tabs = [{"path": str(library / "code.py")}, {"path": str(other)}]
    saved = client.put(
        f"/api/files/sessions/{session_id}/state",
        json={"tabs": tabs, "active_path": str(library / "code.py")},
    )
    assert saved.status_code == 200
    detached = client.delete(
        f"/api/files/sessions/{session_id}/attachments", params={"path": str(library)}
    ).json()
    assert detached["viewer_state"]["tabs"] == [
        {"path": str(other), "page": None, "zoom": None, "scroll_top": None}
    ]
    assert detached["viewer_state"]["active_path"] == str(other)


def test_viewer_state_round_trips_and_survives_attachment_changes(
    client: TestClient, session_id: str, library: Path
):
    attach(client, session_id, library)
    state = {
        "tabs": [
            {"path": str(library / "paper.pdf"), "page": 3, "zoom": 1.5},
            {"path": str(library / "code.py"), "scroll_top": 120.5},
        ],
        "active_path": str(library / "code.py"),
        "tree_open": False,
    }
    saved = client.put(f"/api/files/sessions/{session_id}/state", json=state)
    assert saved.status_code == 200
    assert saved.json()["viewer_state"]["tabs"][0]["page"] == 3
    attach(client, session_id, library / "paper.pdf")
    restored = client.get(f"/api/files/sessions/{session_id}").json()["viewer_state"]
    assert restored["active_path"] == str(library / "code.py")
    assert restored["tree_open"] is False
    assert restored["tabs"][1]["scroll_top"] == 120.5


@pytest.mark.parametrize(
    "state",
    [
        {"tabs": [{"path": f"/a/{index}"} for index in range(13)]},
        {"tabs": [{"path": "/a"}, {"path": "/a"}]},
        {"tabs": [{"path": ""}]},
        {"tabs": [{"path": "/a"}], "active_path": "/b"},
        {"tabs": [{"path": "/a", "page": 0}]},
        {"tabs": [{"path": "/a", "zoom": 0}]},
        {"tabs": [{"path": "/a", "zoom": 99}]},
        {"tabs": [{"path": "/a", "scroll_top": -1}]},
        {"tabs": "nope"},
    ],
)
def test_viewer_state_refuses_invalid_state(
    client: TestClient, session_id: str, state: dict
):
    response = client.put(f"/api/files/sessions/{session_id}/state", json=state)
    assert response.status_code == 400


def test_viewer_state_refuses_bodies_over_64_kib(client: TestClient, session_id: str):
    state = {"tabs": [{"path": "/a" * 40_000}]}
    response = client.put(f"/api/files/sessions/{session_id}/state", json=state)
    assert response.status_code == 400


def test_fake_pickers_answer_for_browser_verification(
    tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("VERSTEHEN_VERIFY_TOKEN", VERIFY_TOKEN)
    monkeypatch.setenv("VERSTEHEN_FAKE_FOLDER_PICKER", "/chosen/folder")
    monkeypatch.setenv(
        "VERSTEHEN_FAKE_FILE_PICKER", os.pathsep.join(["/a.pdf", "/b.md"])
    )
    settings = load_settings()
    assert settings.fake_file_picker == ["/a.pdf", "/b.md"]
    cookies: dict[str, str] = {TOKEN_COOKIE: VERIFY_TOKEN}
    with TestClient(
        create_app(settings), base_url="http://localhost", cookies=cookies
    ) as client:
        assert client.post("/api/files/pick-folder").json() == {
            "path": "/chosen/folder"
        }
        assert client.post("/api/files/pick-files").json() == {
            "paths": ["/a.pdf", "/b.md"]
        }
    monkeypatch.setenv("VERSTEHEN_FAKE_FILE_PICKER", "")
    monkeypatch.setenv("VERSTEHEN_FAKE_FOLDER_PICKER", "")
    cancelled = load_settings()
    assert cancelled.fake_file_picker == []
    with TestClient(
        create_app(cancelled), base_url="http://localhost", cookies=cookies
    ) as client:
        assert client.post("/api/files/pick-folder").json() == {"path": None}
        assert client.post("/api/files/pick-files").json() == {"paths": []}
    monkeypatch.delenv("VERSTEHEN_FAKE_FILE_PICKER")
    assert load_settings().fake_file_picker is None


def test_pickers_are_unavailable_without_a_native_or_fake_picker(
    tmp_path: Path, home: Path
):
    (tmp_path / "data").mkdir()
    settings = Settings(tmp_path / "data", verify_token=VERIFY_TOKEN)
    with TestClient(
        create_app(settings),
        base_url="http://localhost",
        cookies={TOKEN_COOKIE: VERIFY_TOKEN},
    ) as client:
        assert client.post("/api/files/pick-folder").status_code == 503
        assert client.post("/api/files/pick-files").status_code == 503


def test_desktop_injected_pickers_answer(tmp_path: Path, home: Path):
    (tmp_path / "data").mkdir()
    token = "desktop-token-" * 6
    app = create_app(
        Settings(tmp_path / "data", desktop=True, token=token),
        folder_picker=StaticFolderPicker("/d"),
        file_picker=StaticFilePicker(["/f"]),
    )
    with TestClient(
        app, base_url="http://127.0.0.1:8765", cookies={TOKEN_COOKIE: token}
    ) as client:
        assert client.post("/api/files/pick-folder").json() == {"path": "/d"}
        assert client.post("/api/files/pick-files").json() == {"paths": ["/f"]}


def test_desktop_files_keep_their_sandbox_while_the_app_gets_the_desktop_csp(
    tmp_path: Path, home: Path, library: Path
):
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<html></html>")
    (tmp_path / "data").mkdir()
    token = "desktop-token-" * 6
    app = create_app(
        Settings(tmp_path / "data", desktop=True, token=token, spa_dir=spa)
    )
    with TestClient(
        app, base_url="http://127.0.0.1:8765", cookies={TOKEN_COOKIE: token}
    ) as client:
        session = client.post("/api/sessions", json={}).json()["id"]
        attach(client, session, library)
        svg = content(client, session, library / "figure.svg")
        assert svg.headers["content-security-policy"] == "sandbox"
        assert client.get("/").headers["content-security-policy"] == DESKTOP_CSP


def test_a_retargeted_attached_folder_is_missing_and_refuses_tree_and_content(
    client: TestClient, session_id: str, library: Path, tmp_path: Path
):
    attach(client, session_id, library)
    moved = tmp_path / "moved"
    library.rename(moved)
    library.symlink_to(moved)
    item = client.get(f"/api/files/sessions/{session_id}").json()["attachments"][0]
    assert item["exists"] is False
    assert tree(client, session_id, library).status_code in (403, 404)
    assert content(client, session_id, library / "code.py").status_code in (403, 404)


def test_a_retargeted_attached_file_is_missing_and_refuses_content(
    client: TestClient, session_id: str, library: Path, tmp_path: Path
):
    paper = library / "paper.pdf"
    attach(client, session_id, paper)
    secret = tmp_path / "secret.pdf"
    secret.write_bytes(b"%PDF-1.4 secret")
    paper.unlink()
    paper.symlink_to(secret)
    item = client.get(f"/api/files/sessions/{session_id}").json()["attachments"][0]
    assert item["exists"] is False
    assert content(client, session_id, paper).status_code == 403
    assert content(client, session_id, secret).status_code == 403


def test_tree_hides_links_back_to_ancestors_but_lists_valid_aliases(
    client: TestClient, session_id: str, library: Path
):
    course = library / "course"
    (course / "chapter1").mkdir(parents=True)
    (course / "chapter1" / "a.md").write_text("# A")
    (course / "sub").mkdir()
    (course / "current").symlink_to(course)
    (course / "sub" / "up").symlink_to(course)
    (course / "alias").symlink_to(course / "chapter1")
    (library / "a").mkdir()
    (library / "b").mkdir()
    (library / "a" / "to_b").symlink_to(library / "b")
    (library / "b" / "to_a").symlink_to(library / "a")
    attach(client, session_id, library)

    def names(rel: str) -> list[str]:
        return [
            entry["name"] for entry in tree(client, session_id, library, rel).json()
        ]

    assert names("course") == ["alias", "chapter1", "sub"]
    assert names("course/sub") == []
    assert names("a") == ["to_b"]
    assert names("a/to_b") == []
    assert tree(client, session_id, library, "a/to_b/to_a").status_code == 403
    aliased = tree(client, session_id, library, "course/alias").json()
    assert aliased[0]["path"] == str(course / "alias" / "a.md")
    assert content(client, session_id, aliased[0]["path"]).status_code == 200


def test_concurrent_detaches_leave_neither_root_attached(
    client: TestClient, session_id: str, library: Path, tmp_path: Path
):
    other = tmp_path / "other"
    other.mkdir()
    attach(client, session_id, library, other)
    service = cast(FastAPI, client.app).state.session_files_service

    async def detach_both():
        await asyncio.gather(
            service.detach(session_id, str(library)),
            service.detach(session_id, str(other)),
        )

    assert client.portal is not None
    client.portal.call(detach_both)
    assert client.get(f"/api/files/sessions/{session_id}").json()["attachments"] == []


def test_retrying_a_create_request_succeeds_after_its_attached_file_moved(
    client: TestClient, library: Path
):
    paper = library / "paper.pdf"
    body = {"client_request_id": "retry-1", "attached_paths": [str(paper)]}
    first = client.post("/api/sessions", json=body)
    assert first.status_code == 200
    paper.unlink()
    retry = client.post("/api/sessions", json=body)
    assert retry.status_code == 200
    assert retry.json()["id"] == first.json()["id"]


def test_stale_viewer_state_save_cannot_resurrect_a_detached_tab(
    client: TestClient, session_id: str, library: Path, tmp_path: Path
):
    other = tmp_path / "other.md"
    other.write_text("x")
    attach(client, session_id, library, other)
    client.delete(
        f"/api/files/sessions/{session_id}/attachments", params={"path": str(library)}
    )
    stale = {
        "tabs": [{"path": str(library / "code.py")}, {"path": str(other)}],
        "active_path": str(library / "code.py"),
    }
    saved = client.put(f"/api/files/sessions/{session_id}/state", json=stale)
    expected = [{"path": str(other), "page": None, "zoom": None, "scroll_top": None}]
    assert saved.json()["viewer_state"]["tabs"] == expected
    assert saved.json()["viewer_state"]["active_path"] == str(other)
    listed = client.get(f"/api/files/sessions/{session_id}").json()
    assert listed["viewer_state"]["tabs"] == expected


def make_folder(client: TestClient, name: str, parent_id: str | None = None) -> str:
    response = client.post(
        "/api/graph/sources",
        json={"action": "create-folder", "name": name, "parent_id": parent_id},
    )
    return response.json()["created_folder_id"]


def move_session(client: TestClient, session_id: str, folder_id: str | None):
    client.post(
        "/api/graph/sources",
        json={
            "action": "move",
            "kind": "source",
            "id": session_id,
            "parent_id": folder_id,
        },
    )


def attach_folder(client: TestClient, folder_id: str, *paths: Path):
    return client.post(
        f"/api/files/folders/{folder_id}/attachments",
        json={"paths": [str(path) for path in paths]},
    )


def test_folder_attachments_attach_dedupe_detach_and_refuse_bad_requests(
    client: TestClient, library: Path
):
    folder_id = make_folder(client, "Shelf")
    state = attach_folder(client, folder_id, library, library / "paper.pdf", library)
    assert [(item["name"], item["kind"]) for item in state.json()["attachments"]] == [
        ("library", "folder"),
        ("paper.pdf", "file"),
    ]
    assert client.get(f"/api/files/folders/{folder_id}").json() == state.json()
    detached = client.delete(
        f"/api/files/folders/{folder_id}/attachments", params={"path": str(library)}
    )
    assert [item["name"] for item in detached.json()["attachments"]] == ["paper.pdf"]
    assert attach_folder(client, "missing", library).status_code == 404
    assert client.get("/api/files/folders/missing").json() == {
        "error": "Folder not found."
    }
    assert attach_folder(client, folder_id, Path("relative")).status_code == 400
    many = [library / f"f{index}" for index in range(MAX_ATTACHED_PATHS + 1)]
    for path in many:
        path.write_text("x")
    assert attach_folder(client, folder_id, *many).status_code == 400


def test_a_session_lists_roots_inherited_from_its_folder_chain_and_reads_them(
    client: TestClient, session_id: str, library: Path, tmp_path: Path
):
    top = make_folder(client, "Top")
    low = make_folder(client, "Low", top)
    extra = tmp_path / "extra.md"
    extra.write_text("# Extra")
    attach_folder(client, top, library)
    attach_folder(client, low, extra)
    assert client.get(f"/api/files/sessions/{session_id}").json()["inherited"] == []
    move_session(client, session_id, low)
    state = client.get(f"/api/files/sessions/{session_id}").json()
    assert [(item["name"], item["folder_name"]) for item in state["inherited"]] == [
        ("extra.md", "Low"),
        ("library", "Top"),
    ]
    assert state["inherited"][0]["folder_id"] == low
    assert tree(client, session_id, library).status_code == 200
    assert content(client, session_id, library / "notes" / "ch1.md").status_code == 200
    detached = client.delete(
        f"/api/files/sessions/{session_id}/attachments", params={"path": str(library)}
    )
    assert len(detached.json()["inherited"]) == 2
    move_session(client, session_id, None)
    assert content(client, session_id, extra).status_code == 403


def test_viewer_tabs_inside_an_inherited_root_survive_pruning(
    client: TestClient, session_id: str, library: Path
):
    folder_id = make_folder(client, "Shelf")
    attach_folder(client, folder_id, library)
    move_session(client, session_id, folder_id)
    tab = {"path": str(library / "notes" / "ch1.md")}
    outside = {"path": str(library.parent / "elsewhere.md")}
    saved = client.put(
        f"/api/files/sessions/{session_id}/state",
        json={"tabs": [tab, outside], "active_path": tab["path"], "tree_open": True},
    )
    assert [item["path"] for item in saved.json()["viewer_state"]["tabs"]] == [
        tab["path"]
    ]


def test_a_fresh_read_drops_tabs_whose_inherited_root_is_gone(
    client: TestClient, session_id: str, library: Path
):
    folder_id = make_folder(client, "Shelf")
    attach_folder(client, folder_id, library)
    move_session(client, session_id, folder_id)
    tab = str(library / "notes" / "ch1.md")
    client.put(
        f"/api/files/sessions/{session_id}/state",
        json={"tabs": [{"path": tab}], "active_path": tab, "tree_open": True},
    )
    assert (
        len(
            client.get(f"/api/files/sessions/{session_id}").json()["viewer_state"][
                "tabs"
            ]
        )
        == 1
    )
    client.delete(
        f"/api/files/folders/{folder_id}/attachments", params={"path": str(library)}
    )
    state = client.get(f"/api/files/sessions/{session_id}").json()
    assert state["viewer_state"]["tabs"] == []
    assert state["viewer_state"]["active_path"] is None
    attach_folder(client, folder_id, library)
    move_session(client, session_id, None)
    assert (
        client.get(f"/api/files/sessions/{session_id}").json()["viewer_state"]["tabs"]
        == []
    )


def test_a_tab_closed_by_a_detach_stays_closed_after_reattaching(
    client: TestClient, session_id: str, library: Path
):
    attach(client, session_id, library)
    tab = str(library / "notes" / "ch1.md")
    client.put(
        f"/api/files/sessions/{session_id}/state",
        json={"tabs": [{"path": tab}], "active_path": tab, "tree_open": True},
    )
    detached = client.delete(
        f"/api/files/sessions/{session_id}/attachments", params={"path": str(library)}
    )
    assert detached.json()["viewer_state"]["tabs"] == []
    reattached = attach(client, session_id, library)
    assert reattached.json()["viewer_state"]["tabs"] == []


@pytest.mark.parametrize(
    ("range_header", "expected"),
    [
        ("bytes=0-3", b"%PDF"),
        ("bytes=9-", b"fake"),
        ("bytes=-4", b"fake"),
        ("bytes=9-999", b"fake"),
    ],
)
def test_content_serves_single_ranges_with_hardened_headers(
    client: TestClient,
    session_id: str,
    library: Path,
    range_header: str,
    expected: bytes,
):
    attach(client, session_id, library)
    response = client.get(
        f"/api/files/sessions/{session_id}/content",
        params={"path": str(library / "paper.pdf")},
        headers={"Range": range_header},
    )
    assert response.status_code == 206
    assert response.content == expected
    assert response.headers["accept-ranges"] == "bytes"
    assert response.headers["content-length"] == str(len(expected))
    start = 0 if range_header == "bytes=0-3" else 9
    assert (
        response.headers["content-range"]
        == f"bytes {start}-{start + len(expected) - 1}/13"
    )
    for key, value in SECURITY_HEADERS.items():
        assert response.headers[key] == value


@pytest.mark.parametrize(
    "range_header",
    [
        "bytes=99-",
        "bytes=4-2",
        "bytes=-0",
        "bytes=-",
        "bytes=0-1,4-5",
        "items=0-3",
        "bytes=x-3",
        "bytes=" + "9" * 5000 + "-",
    ],
)
def test_invalid_ranges_return_416_with_the_file_size(
    client: TestClient,
    session_id: str,
    library: Path,
    range_header: str,
):
    attach(client, session_id, library)
    response = client.get(
        f"/api/files/sessions/{session_id}/content",
        params={"path": str(library / "paper.pdf")},
        headers={"Range": range_header},
    )
    assert response.status_code == 416
    assert response.headers["content-range"] == "bytes */13"


def test_ranges_keep_size_binary_and_attachment_checks(
    client: TestClient,
    session_id: str,
    library: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    attach(client, session_id, library)
    monkeypatch.setitem(PREVIEW_SIZE_LIMITS, "pdf", 2)
    (library / "binary.txt").write_bytes(b"abc\0def")
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"secret")
    (library / "escape.pdf").symlink_to(outside)
    for path, status in [
        (library / "paper.pdf", 413),
        (library / "binary.txt", 415),
        (library / "escape.pdf", 403),
        (outside, 403),
    ]:
        response = client.get(
            f"/api/files/sessions/{session_id}/content",
            params={"path": str(path)},
            headers={"Range": "bytes=0-1"},
        )
        assert response.status_code == status


def test_pdf_range_reads_only_the_requested_slice(
    client: TestClient,
    session_id: str,
    library: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from verstehen.session import files

    attach(client, session_id, library)
    original = files.regular_file
    reads = []

    class TrackedFile:
        def __init__(self, stream):
            self.stream = stream

        def fileno(self):
            return self.stream.fileno()

        def seek(self, offset):
            return self.stream.seek(offset)

        def read(self, size):
            reads.append(size)
            return self.stream.read(size)

    @contextmanager
    def tracked_open(path):
        with original(path) as stream:
            yield TrackedFile(stream)

    monkeypatch.setattr(files, "regular_file", tracked_open)
    response = client.get(
        f"/api/files/sessions/{session_id}/content",
        params={"path": str(library / "paper.pdf")},
        headers={"Range": "bytes=2-4"},
    )
    assert response.status_code == 206
    assert response.content == b"DF-"
    assert reads == [3]


def test_full_pdf_response_streams_in_bounded_chunks_and_closes_the_file(
    client: TestClient,
    session_id: str,
    library: Path,
):
    from verstehen.api.session_files import pdf_chunks
    from verstehen.session.files import FileStream

    path = library / "paper.pdf"
    data = b"%PDF" + b"x" * (200 * 1024)
    path.write_bytes(data)
    attach(client, session_id, library)
    response = content(client, session_id, path)
    assert response.content == data
    assert response.headers["content-length"] == str(len(data))
    assert response.headers["accept-ranges"] == "bytes"
    stream = path.open("rb")
    chunks = pdf_chunks(FileStream(stream, len(data), "application/pdf"))
    assert len(next(chunks)) == 64 * 1024
    chunks.close()
    assert stream.closed


def test_folder_tree_and_content_browse_own_inherited_and_notes_with_guards(
    client: TestClient, library: Path, tmp_path: Path
):
    top = make_folder(client, "Top")
    low = make_folder(client, "Low", top)
    extra = tmp_path / "extra.md"
    extra.write_text("# Extra")
    outside = tmp_path / "outside.md"
    outside.write_text("secret")
    (library / "escape.md").symlink_to(outside)
    attach_folder(client, top, library)
    attach_folder(client, low, extra)

    state = client.get(f"/api/files/folders/{low}").json()
    assert [item["name"] for item in state["attachments"]] == ["extra.md"]
    assert [(item["name"], item["folder_name"]) for item in state["inherited"]] == [
        ("library", "Top")
    ]
    collection = Path(state["notes_collection"])
    (collection / "personal.md").write_text("# Personal")

    top_tree = client.get(
        f"/api/files/folders/{low}/tree", params={"root": str(library)}
    )
    assert top_tree.status_code == 200
    assert "escape.md" not in [entry["name"] for entry in top_tree.json()]
    notes_tree = client.get(
        f"/api/files/folders/{low}/tree", params={"root": str(collection)}
    )
    assert [entry["name"] for entry in notes_tree.json()] == ["personal.md"]

    assert (
        client.get(
            f"/api/files/folders/{low}/tree",
            params={"root": str(library), "rel": "../outside"},
        ).status_code
        == 400
    )
    assert (
        client.get(
            f"/api/files/folders/{top}/tree", params={"root": str(tmp_path)}
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/files/folders/missing/tree", params={"root": str(library)}
        ).status_code
        == 404
    )

    own = client.get(f"/api/files/folders/{low}/content", params={"path": str(extra)})
    assert own.status_code == 200 and own.content == b"# Extra"
    assert own.headers["accept-ranges"] == "bytes"
    for key, value in SECURITY_HEADERS.items():
        assert own.headers[key] == value

    inherited = client.get(
        f"/api/files/folders/{low}/content",
        params={"path": str(library / "paper.pdf")},
        headers={"Range": "bytes=0-3"},
    )
    assert inherited.status_code == 206 and inherited.content == b"%PDF"
    assert (
        client.get(
            f"/api/files/folders/{low}/content",
            params={"path": str(library / "escape.md")},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/files/folders/{low}/content", params={"path": str(outside)}
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/files/folders/missing/content", params={"path": str(extra)}
        ).status_code
        == 404
    )


def test_folder_reveal_validates_bounds_and_calls_native_picker(
    client: TestClient, tmp_path: Path, library: Path, home: Path
):
    folder_id = make_folder(client, "Shelf")
    attach_folder(client, folder_id, library)
    assert (
        client.post(
            f"/api/files/folders/{folder_id}/reveal",
            json={"path": str(library / "paper.pdf")},
        ).status_code
        == 503
    )
    (tmp_path / "reveal-app").mkdir()
    with TestClient(
        create_app(
            Settings(
                tmp_path / "reveal-app",
                verify_token=VERIFY_TOKEN,
                fake_note_picker="",
            )
        ),
        base_url="http://localhost",
        cookies={TOKEN_COOKIE: VERIFY_TOKEN},
    ) as desktop:
        desk_folder = make_folder(desktop, "Shelf")
        attach_folder(desktop, desk_folder, library)
        picker = desktop.app.state.note_picker  # type: ignore[attr-defined]
        assert (
            desktop.post(
                f"/api/files/folders/{desk_folder}/reveal",
                json={"path": str(library / "notes" / "ch1.md")},
            ).status_code
            == 204
        )
        assert (
            desktop.post(
                f"/api/files/folders/{desk_folder}/reveal",
                json={"path": str(library)},
            ).status_code
            == 204
        )
        assert picker.shown_folders == [str(library / "notes"), str(library)]
        assert (
            desktop.post(
                f"/api/files/folders/{desk_folder}/reveal",
                json={"path": "relative.md"},
            ).status_code
            == 400
        )
        assert (
            desktop.post(
                f"/api/files/folders/{desk_folder}/reveal",
                json={"path": str(tmp_path / "elsewhere.md")},
            ).status_code
            == 403
        )
        assert (
            desktop.post(
                "/api/files/folders/missing/reveal",
                json={"path": str(library)},
            ).status_code
            == 404
        )
