import asyncio
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import uvicorn
import websockets
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse
from starlette.websockets import WebSocket, WebSocketDisconnect
from websockets.typing import Origin

from verstehen.api.code import MAX_LAYOUT_BODY_BYTES, MAX_LAYOUT_TABS
from verstehen.app import DESKTOP_CSP, create_app
from verstehen.cli import mint_device_token
from verstehen.config import TOKEN_COOKIE, Settings, load_settings
from verstehen.terminal import fonts as terminal_fonts
from verstehen.terminal.folder_picker import StaticFolderPicker
from verstehen.terminal.fonts import FontLookup, list_monospace_fonts, resolve_font_file
from verstehen.terminal.pty_process import (
    MAX_TERMINAL_DIMENSION,
    MIN_TERMINAL_DIMENSION,
)

TOKEN = "test-token-" * 8
VERIFY_TOKEN = "verify-token-" * 8
ORIGIN = "http://127.0.0.1:8765"
HOST = "127.0.0.1:8765"
COOKIE_HEADERS = {"Cookie": f"{TOKEN_COOKIE}={TOKEN}"}


def receive_replay_start(ws) -> dict:
    """The replay-start frame's `cols` and `rows` (of the first output), and `undelivered`."""
    frame = ws.receive_json()
    assert frame.pop("type") == "replay-start"
    return frame


def receive_sized_output(ws, start: dict, end: str) -> list[tuple[int, int, bytes]]:
    """Output up to the `end` frame, each part with the size announced for it."""
    size = (start["cols"], start["rows"])
    parts: list[tuple[int, int, bytes]] = []
    while True:
        message = ws.receive()
        if message.get("bytes"):
            parts.append((size[0], size[1], message["bytes"]))
            continue
        frame = json.loads(message["text"])
        if frame["type"] == end:
            return parts
        assert frame["type"] == "replay-size"
        size = (frame["cols"], frame["rows"])


def _data_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def _configure_clean_shell(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    monkeypatch.setenv("SHELL", "/bin/sh")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("ENV", raising=False)


def _layout(*pane_ids: str, kind: str = "shell") -> dict[str, object]:
    """A layout with one tab per pane id."""
    tabs = [
        {
            "id": f"tab-{pane_id}",
            "direction": None,
            "ratio": 0.5,
            "panes": [{"id": pane_id, "kind": kind}],
        }
        for pane_id in pane_ids
    ]
    return {"tabs": tabs, "activeTabId": tabs[0]["id"] if tabs else None}


def _reconcile(
    client: TestClient,
    session_id: str,
    layout: dict[str, object],
    headers: dict[str, str] | None = None,
    **extra: object,
):
    return client.put(
        f"/api/code/sessions/{session_id}/layout",
        json={"layout": layout, **extra},
        headers=headers,
    )


def _terminal_ids(response) -> dict[str, str | None]:
    return {pane["pane_id"]: pane["terminal_id"] for pane in response.json()["panes"]}


def _restore(client: TestClient, session_id: str, **extra: object):
    return client.post(
        f"/api/code/sessions/{session_id}/restore", json=extra, headers=COOKIE_HEADERS
    )


def _detail(client: TestClient, session_id: str) -> dict[str, object]:
    return client.get(f"/api/code/sessions/{session_id}", headers=COOKIE_HEADERS).json()


def _create_desktop_code_session(client: TestClient, folder: Path) -> tuple[str, str]:
    headers = COOKIE_HEADERS
    session = client.post(
        "/api/code/sessions",
        json={"folder": str(folder)},
        headers=headers,
    )
    assert session.status_code == 200
    session_id = session.json()["id"]
    reconciled = _reconcile(client, session_id, _layout("p1"), headers)
    assert reconciled.status_code == 200
    terminal_id = _terminal_ids(reconciled)["p1"]
    assert terminal_id is not None
    return session_id, terminal_id


def test_websocket_security_refuses_bad_auth_origin_host_and_server_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "proj"
    project.mkdir()

    desktop_app = create_app(
        Settings(_data_dir(tmp_path / "desktop"), desktop=True, token=TOKEN)
    )
    with TestClient(desktop_app, base_url=ORIGIN) as client:
        _, terminal_id = _create_desktop_code_session(client, project)

        with pytest.raises(WebSocketDenialResponse) as missing_cookie:
            with client.websocket_connect(
                f"/api/terminals/{terminal_id}/ws",
                headers={"host": HOST, "origin": ORIGIN},
            ):
                pass
        assert missing_cookie.value.status_code == 403

        with pytest.raises(WebSocketDenialResponse) as header_only:
            with client.websocket_connect(
                f"/api/terminals/{terminal_id}/ws",
                headers={
                    "host": HOST,
                    "origin": ORIGIN,
                    "x-verstehen-token": TOKEN,
                },
            ):
                pass
        assert header_only.value.status_code == 403

        client.cookies.set(TOKEN_COOKIE, "wrong-" * 10)
        with pytest.raises(WebSocketDenialResponse) as wrong_cookie:
            with client.websocket_connect(
                f"/api/terminals/{terminal_id}/ws",
                headers={"host": HOST, "origin": ORIGIN},
            ):
                pass
        assert wrong_cookie.value.status_code == 403

        client.cookies.set(TOKEN_COOKIE, TOKEN)
        for bad_headers in (
            {"host": HOST},
            {"host": HOST, "origin": "null"},
            {"host": HOST, "origin": "http://evil.example"},
            {"host": HOST, "origin": "http://127.0.0.1:9999"},
            {"host": HOST, "origin": "ws://127.0.0.1:8765"},
        ):
            with pytest.raises(WebSocketDenialResponse) as bad_origin:
                with client.websocket_connect(
                    f"/api/terminals/{terminal_id}/ws",
                    headers=bad_headers,
                ):
                    pass
            assert bad_origin.value.status_code == 403

        with pytest.raises(WebSocketDenialResponse) as unknown_terminal:
            with client.websocket_connect(
                "/api/terminals/does-not-exist/ws",
                headers={"host": HOST, "origin": ORIGIN},
            ):
                pass
        assert unknown_terminal.value.status_code == 404

    verify_app = create_app(
        Settings(_data_dir(tmp_path / "browser"), verify_token=VERIFY_TOKEN)
    )
    with TestClient(verify_app, base_url="http://localhost") as client:
        client.cookies.set(TOKEN_COOKIE, VERIFY_TOKEN)
        session = client.post("/api/code/sessions", json={"folder": str(project)})
        assert session.status_code == 200
        term = _reconcile(client, session.json()["id"], _layout("p1"))
        assert term.status_code == 200
        term_id = _terminal_ids(term)["p1"]

        with pytest.raises(WebSocketDenialResponse) as foreign_host:
            with client.websocket_connect(
                f"/api/terminals/{term_id}/ws",
                headers={
                    "host": "evil.example:8765",
                    "origin": "http://evil.example:8765",
                },
            ):
                pass
        assert foreign_host.value.status_code == 403

        with pytest.raises(WebSocketDenialResponse) as foreign_origin:
            with client.websocket_connect(
                f"/api/terminals/{term_id}/ws",
                headers={"host": "localhost:8765", "origin": "http://evil.example"},
            ):
                pass
        assert foreign_origin.value.status_code == 403

    server_app = create_app(Settings(_data_dir(tmp_path / "server"), server=True))
    with TestClient(server_app) as client:
        with pytest.raises(WebSocketDenialResponse) as server_denied:
            with client.websocket_connect(
                "/api/terminals/any-id/ws",
                headers={"host": HOST, "origin": ORIGIN},
            ):
                pass
        assert server_denied.value.status_code == 404


def test_http_code_and_terminal_routes_return_404_in_server_mode(tmp_path: Path):
    server_dir = tmp_path / "server"
    minted = asyncio.run(mint_device_token("Laptop", server_dir))
    auth_headers = {"Authorization": f"Bearer {minted['token']}"}
    app = create_app(Settings(server_dir, server=True))

    with TestClient(app) as client:
        for headers in ({}, auth_headers):
            for method, path, body in (
                ("POST", "/api/code/sessions", {"folder": str(tmp_path)}),
                ("POST", "/api/code/pick-folder", None),
                ("GET", "/api/code/sessions/s1", None),
                ("PUT", "/api/code/sessions/s1/layout", {"layout": _layout("p1")}),
                ("GET", "/api/code/recent-folders", None),
                ("GET", "/api/terminal/agents", None),
                ("GET", "/api/terminal/fonts", None),
                ("GET", "/api/terminal/font-file?family=DejaVu%20Sans%20Mono", None),
            ):
                response = client.request(method, path, json=body, headers=headers)
                assert response.status_code == 404, f"{method} {path}: {response.text}"


def test_code_session_routes_and_deletion_terminates_terminals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project_a = tmp_path / "alpha-project"
    project_b = tmp_path / "beta-project"
    project_a.mkdir()
    project_b.mkdir()
    kept_file = project_a / "notes.txt"
    kept_file.write_text("keep me", encoding="utf-8")
    not_a_dir = tmp_path / "plain.txt"
    not_a_dir.write_text("file", encoding="utf-8")

    app = create_app(Settings(_data_dir(tmp_path / "data"), verify_token=VERIFY_TOKEN))
    with TestClient(
        app, base_url="http://localhost", cookies={TOKEN_COOKIE: VERIFY_TOKEN}
    ) as client:
        assert client.post("/api/code/sessions", json={"folder": ""}).status_code == 400
        assert (
            client.post(
                "/api/code/sessions", json={"folder": str(tmp_path / "missing")}
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/code/sessions", json={"folder": str(not_a_dir)}
            ).status_code
            == 400
        )

        queue: asyncio.Queue = asyncio.Queue()
        app.state.notifications.subscribers.add(queue)
        try:
            created_a = client.post(
                "/api/code/sessions", json={"folder": str(project_a)}
            )
            assert created_a.status_code == 200
            data_a = created_a.json()
            assert data_a["title"] == "alpha-project"
            assert data_a["folder"] == str(project_a.resolve())
            assert data_a["layout"] is None
            assert queue.get_nowait().model_dump(include={"type", "session_id"}) == {
                "type": "chats-changed",
                "session_id": data_a["id"],
            }
        finally:
            app.state.notifications.subscribers.discard(queue)

        bad_folder = client.post(
            "/api/code/sessions",
            json={"folder": str(project_a), "folder_id": "missing-folder"},
        )
        assert bad_folder.status_code == 400

        folder_id = client.post(
            "/api/graph/sources",
            json={"action": "create-folder", "name": "Work", "parent_id": None},
        ).json()["created_folder_id"]
        created_b = client.post(
            "/api/code/sessions",
            json={"folder": str(project_b), "folder_id": folder_id},
        )
        assert created_b.status_code == 200
        placements = client.get("/api/graph/sources").json()["organization"][
            "placements"
        ]
        assert placements[created_b.json()["id"]]["folder_id"] == folder_id

        created_a2 = client.post("/api/code/sessions", json={"folder": str(project_a)})
        assert created_a2.status_code == 200

        assert client.get("/api/code/recent-folders").json() == {
            "folders": [str(project_a.resolve()), str(project_b.resolve())]
        }

        layout = _layout("p1")
        put_resp = _reconcile(client, data_a["id"], layout)
        assert put_resp.status_code == 200
        assert put_resp.json()["layout"] == layout
        assert _reconcile(client, data_a["id"], {"tabs": "nope"}).status_code == 400
        running = {
            terminal.pane_id: terminal
            for terminal in app.state.terminal_service.list_session(data_a["id"])
        }
        assert client.get(f"/api/code/sessions/{data_a['id']}").json() == {
            "id": data_a["id"],
            "title": "alpha-project",
            "folder": str(project_a.resolve()),
            "layout": layout,
            "terminals": [
                {"pane_id": "p1", "terminal_id": running["p1"].id, "exited": False}
            ],
        }

        chat_id = client.post(
            "/api/sessions", json={"title": "Chat", "kind": "chat"}
        ).json()["id"]
        assert client.get(f"/api/code/sessions/{chat_id}").status_code == 404
        assert _reconcile(client, chat_id, layout).status_code == 404
        assert client.get("/api/code/sessions/missing").status_code == 404

        two_panes = _layout("p1")
        two_panes["tabs"][0]["panes"].append({"id": "p2", "kind": "shell"})  # type: ignore[index]
        two_panes["tabs"][0]["direction"] = "right"  # type: ignore[index]
        terminals = _terminal_ids(_reconcile(client, data_a["id"], two_panes))
        t1, t2 = terminals["p1"], terminals["p2"]
        pids = [
            app.state.terminal_service.get(t1).pid,
            app.state.terminal_service.get(t2).pid,
        ]

        deleted = client.delete(f"/api/sessions/{data_a['id']}")
        assert deleted.status_code == 200
        assert app.state.terminal_service.list_session(data_a["id"]) == []
        for pid in pids:
            with pytest.raises(ProcessLookupError):
                os.kill(pid, 0)
        assert client.get(f"/api/code/sessions/{data_a['id']}").status_code == 404
        assert client.portal is not None
        assert (
            client.portal.call(app.state.code_sessions_store.get, data_a["id"]) is None
        )
        assert project_a.is_dir()
        assert kept_file.read_text(encoding="utf-8") == "keep me"


def test_websocket_frames_the_scrollback_replay_between_start_and_end_markers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "replay-project"
    project.mkdir()
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        _, terminal_id = _create_desktop_code_session(client, project)
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        ws_headers = {"host": HOST, "origin": ORIGIN}
        with client.websocket_connect(
            f"/api/terminals/{terminal_id}/ws", headers=ws_headers
        ) as ws:
            start = receive_replay_start(ws)
            assert ws.receive_json() == {"type": "replay-end"}
            if start["undelivered"]:
                ws.receive_bytes()
                assert ws.receive_json() == {"type": "replay-settled"}
            ws.send_bytes(b"echo __LIVE_OUTPUT__\n")
            received = bytearray()
            while b"__LIVE_OUTPUT__" not in received:
                received.extend(ws.receive_bytes())


def test_output_before_the_first_attach_is_live_and_a_second_attach_replays_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "unseen-project"
    project.mkdir()
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        _, terminal_id = _create_desktop_code_session(client, project)
        terminal = app.state.terminal_service.get(terminal_id)
        terminal.write(b"printf '__QUERY_%s__' 'BEFORE'\n")
        deadline = time.monotonic() + 5.0
        while b"__QUERY_BEFORE__" not in terminal._scrollback.snapshot():
            assert time.monotonic() < deadline
            time.sleep(0.02)
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        ws_headers = {"host": HOST, "origin": ORIGIN}
        url = f"/api/terminals/{terminal_id}/ws"
        with client.websocket_connect(url, headers=ws_headers) as ws:
            receive_replay_start(ws)
            assert ws.receive_json() == {"type": "replay-end"}
            live = bytearray()
            while b"__QUERY_BEFORE__" not in live:
                live.extend(ws.receive_bytes())
        with client.websocket_connect(url, headers=ws_headers) as ws:
            receive_replay_start(ws)
            assert b"__QUERY_BEFORE__" in ws.receive_bytes()
            assert ws.receive_json() == {"type": "replay-end"}


def test_websocket_roundtrip_resize_reattach_and_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "ws-project"
    project.mkdir()

    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    headers = COOKIE_HEADERS
    ws_headers = {"host": HOST, "origin": ORIGIN}

    with TestClient(app, base_url=ORIGIN) as client:
        agents_resp = client.get("/api/terminal/agents", headers=headers)
        assert agents_resp.status_code == 200
        assert any(
            agent == {"kind": "shell", "label": "Shell"}
            for agent in agents_resp.json()["agents"]
        )

        assert _reconcile(client, "unknown", _layout("p1"), headers).status_code == 404

        session_id, terminal_id = _create_desktop_code_session(client, project)
        terminal = app.state.terminal_service.get(terminal_id)
        assert terminal is not None

        client.cookies.set(TOKEN_COOKIE, TOKEN)
        with client.websocket_connect(
            f"/api/terminals/{terminal_id}/ws", headers=ws_headers
        ) as ws:
            ws.send_text("not json")
            ws.send_text(json.dumps({"type": "resize", "cols": True, "rows": 0}))
            ws.send_text(json.dumps({"type": "resize", "cols": 110, "rows": 35}))
            ws.send_bytes(b'printf "__WS_ECHO_%s__\\n" "$(stty size)"\n')
            received = bytearray()
            while b"__WS_ECHO_35 110__" not in received:
                message = ws.receive()
                received.extend(message.get("bytes") or b"")

        os.kill(terminal.pid, 0)
        assert terminal.exited is False

        with client.websocket_connect(
            f"/api/terminals/{terminal_id}/ws", headers=ws_headers
        ) as ws:
            start = receive_replay_start(ws)
            cols, rows, output = receive_sized_output(ws, start, "replay-end")[-1]
            assert (cols, rows) == (110, 35)
            assert b"__WS_ECHO_35 110__" in output
            if start["undelivered"]:
                ws.receive_bytes()
                assert ws.receive_json() == {"type": "replay-settled"}
            ws.send_bytes(b"exit 0\n")
            exit_frame: dict[str, object] | None = None
            while True:
                message = ws.receive()
                if message["type"] == "websocket.send":
                    if message.get("text"):
                        exit_frame = json.loads(message["text"])
                        break
                elif message["type"] == "websocket.close":
                    break
            assert exit_frame == {"type": "exit", "code": 0}

        emptied = _reconcile(client, session_id, _layout(), headers)
        assert emptied.json()["panes"] == []
        assert app.state.terminal_service.get(terminal_id) is None

        missing_dir = tmp_path / "gone"
        missing_dir.mkdir()
        gone_id = client.post(
            "/api/code/sessions",
            json={"folder": str(missing_dir)},
            headers=headers,
        ).json()["id"]
        missing_dir.rmdir()
        gone = _reconcile(client, gone_id, _layout("p1"), headers)
        assert gone.status_code == 200
        assert gone.json()["panes"][0]["terminal_id"] is None
        assert "Folder does not exist" in gone.json()["panes"][0]["error"]


FC_LIST_ARGV = ["fc-list", "-f", "%{file}|%{family}\n", ":spacing=mono"]


def test_font_routes_and_fontconfig_filtering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    font_dir = tmp_path / "fonts"
    font_dir.mkdir()
    ttf_font = font_dir / "TestMono.ttf"
    otf_font = font_dir / "TestMono.otf"
    ttc_font = font_dir / "TestMono.ttc"
    woff_font = font_dir / "TestMono.woff2"
    unlisted_font = font_dir / "Unlisted.ttf"
    ttf_font.write_bytes(b"TTF_DATA")
    otf_font.write_bytes(b"OTF_DATA")
    ttc_font.write_bytes(b"TTC_DATA")
    woff_font.write_bytes(b"WOFF2_DATA")
    unlisted_font.write_bytes(b"UNLISTED")

    def fake_run(
        argv: list[str], **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        if argv == FC_LIST_ARGV:
            listed = (
                "|Zeta Mono,Zeta Mono Regular\n"
                f"{ttf_font}|Alpha Mono\n{woff_font}|Woff Mono\n"
                f"{otf_font}|Otf Mono\n{ttc_font}|Ttc Mono\n|Unlisted Mono\n"
                f"{ttf_font}|Alpha Mono\n"
            )
            return subprocess.CompletedProcess(argv, 0, stdout=listed, stderr="")
        if argv[:3] == ["fc-query", "-i", "0"]:
            return subprocess.CompletedProcess(argv, 0, stdout="80|0\n", stderr="")
        if argv[:3] == ["fc-match", "-f", "%{family}|%{index}|%{file}"]:
            mapping = {
                "Alpha Mono": str(ttf_font),
                "Otf Mono": str(otf_font),
                "Ttc Mono": str(ttc_font),
                "Woff Mono": str(woff_font),
                "Unlisted Mono": str(unlisted_font),
            }
            file = mapping.get(argv[3], "/etc/passwd")
            return subprocess.CompletedProcess(
                argv, 0, stdout=f"{argv[3]}|0|{file}", stderr=""
            )
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="unknown")

    monkeypatch.setattr(terminal_fonts.subprocess, "run", fake_run)

    assert list_monospace_fonts() == [
        "Alpha Mono",
        "Otf Mono",
        "Ttc Mono",
        "Unlisted Mono",
        "Woff Mono",
        "Zeta Mono",
        "Zeta Mono Regular",
    ]
    assert resolve_font_file("Alpha Mono") == FontLookup(ttf_font.resolve())
    assert resolve_font_file("Otf Mono") == FontLookup(otf_font.resolve())
    assert resolve_font_file("Ttc Mono") == FontLookup(ttc_font.resolve())
    assert resolve_font_file("Woff Mono") is None
    assert resolve_font_file("Unlisted Mono") is None
    assert resolve_font_file("Alpha Mono:file=/etc/passwd") is None
    assert resolve_font_file("") is None

    app = create_app(Settings(_data_dir(tmp_path / "data"), verify_token=VERIFY_TOKEN))
    with TestClient(
        app, base_url="http://localhost", cookies={TOKEN_COOKIE: VERIFY_TOKEN}
    ) as client:
        fonts_resp = client.get("/api/terminal/fonts")
        assert fonts_resp.status_code == 200
        assert fonts_resp.json() == {"families": list_monospace_fonts()}

        for family, media_type, content in (
            ("Alpha Mono", "font/ttf", b"TTF_DATA"),
            ("Otf Mono", "font/otf", b"OTF_DATA"),
            ("Ttc Mono", "font/collection", b"TTC_DATA"),
        ):
            resp = client.get("/api/terminal/font-file", params={"family": family})
            assert resp.status_code == 200
            assert resp.content == content
            assert resp.headers["content-type"].startswith(media_type)
            assert resp.headers["cache-control"] == "public, max-age=86400"

        for bad_family in (
            "/etc/passwd",
            "../../etc/passwd",
            "Alpha Mono:file=/etc/passwd",
            "Unknown Font",
            "Woff Mono",
            "Unlisted Mono",
            "",
        ):
            assert (
                client.get(
                    "/api/terminal/font-file", params={"family": bad_family}
                ).status_code
                == 404
            )

    def missing_fc_list(*_args: object, **_kwargs: object) -> object:
        raise FileNotFoundError("fc-list not found")

    monkeypatch.setattr(terminal_fonts.subprocess, "run", missing_fc_list)
    assert list_monospace_fonts() == []
    assert resolve_font_file("Alpha Mono") is None


def _fontconfig_fake(
    regular: Path,
    matches: dict[str, str],
    intrinsic: dict[Path, str],
    monospace_files: list[Path],
):
    def fake_run(
        argv: list[str], **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        if argv == FC_LIST_ARGV:
            files = "".join(f"{file}|Alpha Mono\n" for file in monospace_files)
            listed = files + "|Beta Mono\n"
            return subprocess.CompletedProcess(argv, 0, stdout=listed, stderr="")
        if argv[:3] == ["fc-query", "-i", "0"]:
            assert argv[3:5] == ["-f", "%{weight}|%{slant}\n"]
            return subprocess.CompletedProcess(
                argv, 0, stdout=intrinsic[Path(argv[5])] + "\n", stderr=""
            )
        if argv[:3] == ["fc-match", "-f", "%{family}|%{index}|%{file}"]:
            return subprocess.CompletedProcess(
                argv,
                0,
                stdout=matches.get(argv[3], "Other|0|/etc/passwd"),
                stderr="",
            )
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="unknown")

    return fake_run


def test_font_file_style_resolves_real_variants_and_skips_missing_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    regular = tmp_path / "Alpha-Regular.ttf"
    bold = tmp_path / "Alpha-Bold.ttf"
    bold_italic = tmp_path / "Alpha-BoldItalic.ttf"
    for file, content in ((regular, b"REGULAR"), (bold, b"BOLD"), (bold_italic, b"BI")):
        file.write_bytes(content)
    matches = {
        "Alpha Mono": f"Alpha Mono|0|{regular}",
        "Alpha Mono:weight=bold": f"Alpha Mono,Alpha Mono Bold|0|{bold}",
        "Alpha Mono:slant=italic": f"Alpha Mono|0|{regular}",
        "Alpha Mono:weight=bold:slant=italic": f"Alpha Mono|0|{bold_italic}",
        "Beta Mono": f"Other Family|0|{regular}",
    }
    intrinsic = {regular: "80|0", bold: "200|0", bold_italic: "200|100"}
    monkeypatch.setattr(
        terminal_fonts.subprocess,
        "run",
        _fontconfig_fake(regular, matches, intrinsic, [regular, bold, bold_italic]),
    )

    assert resolve_font_file("Alpha Mono", "regular") == FontLookup(regular.resolve())
    assert resolve_font_file("Alpha Mono", "bold") == FontLookup(bold.resolve())
    assert resolve_font_file("Alpha Mono", "italic") == FontLookup(None)
    assert resolve_font_file("Alpha Mono", "bold-italic") == FontLookup(
        bold_italic.resolve()
    )
    assert resolve_font_file("Beta Mono") is None
    assert resolve_font_file("Alpha Mono", "weight=bold:file=/etc/passwd") is None
    assert resolve_font_file("Unknown", "bold") is None

    app = create_app(Settings(_data_dir(tmp_path / "data"), verify_token=VERIFY_TOKEN))
    with TestClient(
        app, base_url="http://localhost", cookies={TOKEN_COOKIE: VERIFY_TOKEN}
    ) as client:
        path = "/api/terminal/font-file"
        assert client.get(path, params={"family": "Alpha Mono"}).content == b"REGULAR"
        bold_resp = client.get(path, params={"family": "Alpha Mono", "style": "bold"})
        assert bold_resp.content == b"BOLD"
        missing = client.get(path, params={"family": "Alpha Mono", "style": "italic"})
        assert (missing.status_code, missing.content) == (204, b"")
        for family, style in (
            ("Alpha Mono", "oblique"),
            ("Alpha Mono", ":file=/etc/passwd"),
            ("Unknown", "bold"),
        ):
            resp = client.get(path, params={"family": family, "style": style})
            assert resp.status_code == 404


def test_a_variable_font_serves_its_one_file_for_every_weight_it_has(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    variable = tmp_path / "Alpha-VF.ttf"
    variable.write_bytes(b"VARIABLE")
    semibold = 4 << 16
    matches = {
        "Alpha Mono": f"Alpha Mono|0|{variable}",
        "Alpha Mono:weight=semibold": f"Alpha Mono|{semibold}|{variable}",
        "Alpha Mono:slant=italic": f"Alpha Mono|0|{variable}",
    }
    fake_run = _fontconfig_fake(variable, matches, {variable: "80|0"}, [variable])

    def run(argv: list[str], **kwargs: object):
        if argv[:3] == ["fc-query", "-i", str(semibold)]:
            return subprocess.CompletedProcess(argv, 0, stdout="180|0\n", stderr="")
        return fake_run(argv, **kwargs)

    monkeypatch.setattr(terminal_fonts.subprocess, "run", run)
    assert resolve_font_file("Alpha Mono", "semibold") == FontLookup(variable.resolve())
    assert resolve_font_file("Alpha Mono", "italic") == FontLookup(None)


def test_a_missing_style_request_lists_fonts_once_and_matches_regular_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    regular = tmp_path / "Alpha-Regular.ttf"
    regular.write_bytes(b"REGULAR")
    matches = {
        "Alpha Mono": f"Alpha Mono|0|{regular}",
        "Alpha Mono:slant=italic": f"Alpha Mono|0|{regular}",
    }
    fake_run = _fontconfig_fake(regular, matches, {regular: "80|0"}, [regular])
    commands: list[str] = []

    def counting_run(argv: list[str], **kwargs: object):
        commands.append(argv[0])
        return fake_run(argv, **kwargs)

    monkeypatch.setattr(terminal_fonts.subprocess, "run", counting_run)
    app = create_app(Settings(_data_dir(tmp_path / "data"), verify_token=VERIFY_TOKEN))
    with TestClient(
        app, base_url="http://localhost", cookies={TOKEN_COOKIE: VERIFY_TOKEN}
    ) as client:
        resp = client.get(
            "/api/terminal/font-file",
            params={"family": "Alpha Mono", "style": "italic"},
        )

    assert resp.status_code == 204
    assert sorted(commands) == ["fc-list", "fc-match", "fc-match"]


@pytest.mark.parametrize(
    ("style", "intrinsic", "accepted"),
    [
        ("bold", "200|0", True),
        ("bold", "200|100", False),
        ("bold", "80|0", False),
        ("italic", "80|100", True),
        ("italic", "200|100", False),
        ("italic", "80|0", False),
        ("bold-italic", "200|100", True),
        ("bold-italic", "200|0", False),
        ("bold-italic", "80|100", False),
        ("semibold", "180|0", True),
        ("semibold", "200|0", False),
        ("semibold-italic", "180|100", True),
        ("semibold-italic", "180|0", False),
        ("medium", "100|0", True),
        ("medium", "180|0", False),
        ("medium-italic", "100|100", True),
    ],
)
def test_a_styled_file_must_be_exactly_that_style_in_both_weight_and_slant(
    style: str,
    intrinsic: str,
    accepted: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    regular = tmp_path / "Alpha-Regular.ttf"
    styled = tmp_path / "Alpha-Styled.ttf"
    regular.write_bytes(b"REGULAR")
    styled.write_bytes(b"STYLED")
    pattern = (
        "Alpha Mono"
        + {
            "bold": ":weight=bold",
            "italic": ":slant=italic",
            "bold-italic": ":weight=bold:slant=italic",
            "semibold": ":weight=semibold",
            "semibold-italic": ":weight=semibold:slant=italic",
            "medium": ":weight=medium",
            "medium-italic": ":weight=medium:slant=italic",
        }[style]
    )
    matches = {
        "Alpha Mono": f"Alpha Mono|0|{regular}",
        pattern: f"Alpha Mono|0|{styled}",
    }
    monkeypatch.setattr(
        terminal_fonts.subprocess,
        "run",
        _fontconfig_fake(
            regular, matches, {regular: "80|0", styled: intrinsic}, [regular, styled]
        ),
    )

    assert resolve_font_file("Alpha Mono", style) == FontLookup(
        styled.resolve() if accepted else None
    )


def test_real_fontconfig_monospace_smoke(tmp_path: Path):
    families = list_monospace_fonts()
    app = create_app(Settings(_data_dir(tmp_path / "data"), verify_token=VERIFY_TOKEN))
    with TestClient(
        app, base_url="http://localhost", cookies={TOKEN_COOKIE: VERIFY_TOKEN}
    ) as client:
        resp = client.get("/api/terminal/fonts")
        assert resp.status_code == 200
        assert resp.json() == {"families": families}
        for family in families:
            if resolve_font_file(family) is not None:
                font_resp = client.get(
                    "/api/terminal/font-file", params={"family": family}
                )
                assert font_resp.status_code == 200
                assert len(font_resp.content) > 0
                assert font_resp.headers["cache-control"] == "public, max-age=86400"
                break


def test_pick_folder_route_uses_injected_or_env_fake_and_refuses_when_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    chosen = str((tmp_path / "chosen-project").resolve())
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(_data_dir(tmp_path / "env-data")))

    injected_app = create_app(
        Settings(_data_dir(tmp_path / "injected-path"), desktop=True, token=TOKEN),
        folder_picker=StaticFolderPicker(chosen),
    )
    with TestClient(injected_app, base_url=ORIGIN) as client:
        resp = client.post("/api/code/pick-folder", headers=COOKIE_HEADERS)
        assert resp.status_code == 200
        assert resp.json() == {"folder": chosen}

    cancelled_app = create_app(
        Settings(_data_dir(tmp_path / "injected-cancel"), desktop=True, token=TOKEN),
        folder_picker=StaticFolderPicker(None),
    )
    with TestClient(cancelled_app, base_url=ORIGIN) as client:
        resp = client.post("/api/code/pick-folder", headers=COOKIE_HEADERS)
        assert resp.status_code == 200
        assert resp.json() == {"folder": None}

    monkeypatch.setenv("VERSTEHEN_VERIFY_TOKEN", VERIFY_TOKEN)
    monkeypatch.setenv("VERSTEHEN_FAKE_FOLDER_PICKER", chosen)
    browser_settings = load_settings()
    assert browser_settings.fake_folder_picker == chosen
    with TestClient(
        create_app(browser_settings),
        base_url="http://localhost",
        cookies={TOKEN_COOKIE: VERIFY_TOKEN},
    ) as client:
        resp = client.post("/api/code/pick-folder")
        assert resp.status_code == 200
        assert resp.json() == {"folder": chosen}

    monkeypatch.setenv("VERSTEHEN_FAKE_FOLDER_PICKER", "")
    cancel_settings = load_settings()
    assert cancel_settings.fake_folder_picker == ""
    with TestClient(
        create_app(cancel_settings),
        base_url="http://localhost",
        cookies={TOKEN_COOKIE: VERIFY_TOKEN},
    ) as client:
        resp = client.post("/api/code/pick-folder")
        assert resp.status_code == 200
        assert resp.json() == {"folder": None}

    monkeypatch.setenv("VERSTEHEN_FAKE_FOLDER_PICKER", chosen)
    desktop_settings = load_settings(desktop_token=TOKEN)
    assert desktop_settings.fake_folder_picker is None
    with TestClient(create_app(desktop_settings), base_url=ORIGIN) as client:
        resp = client.post("/api/code/pick-folder", headers=COOKIE_HEADERS)
        assert resp.status_code == 503
        assert resp.json() == {
            "error": "Native folder picker is only available in the desktop app."
        }

    forced_desktop = Settings(
        _data_dir(tmp_path / "forced-desktop"),
        desktop=True,
        token=TOKEN,
        fake_folder_picker=chosen,
    )
    with TestClient(create_app(forced_desktop), base_url=ORIGIN) as client:
        resp = client.post("/api/code/pick-folder", headers=COOKIE_HEADERS)
        assert resp.status_code == 503

    server_settings = load_settings(server=True)
    assert server_settings.fake_folder_picker is None
    with TestClient(create_app(server_settings)) as client:
        assert client.post("/api/code/pick-folder").status_code == 404

    monkeypatch.delenv("VERSTEHEN_FAKE_FOLDER_PICKER", raising=False)
    unconfigured_app = create_app(load_settings())
    with TestClient(
        unconfigured_app,
        base_url="http://localhost",
        cookies={TOKEN_COOKIE: VERIFY_TOKEN},
    ) as client:
        resp = client.post("/api/code/pick-folder")
        assert resp.status_code == 503
        assert resp.json() == {
            "error": "Native folder picker is only available in the desktop app."
        }


def test_code_routes_need_desktop_or_verification_mode_and_the_cookie(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "gate-project"
    project.mkdir()
    code_requests = (
        ("POST", "/api/code/sessions", {"folder": str(project)}),
        ("GET", "/api/terminal/agents", None),
        ("PUT", "/api/code/sessions/s1/layout", {"layout": _layout("p1")}),
    )

    plain_browser = create_app(Settings(_data_dir(tmp_path / "plain")))
    with TestClient(plain_browser, base_url="http://localhost") as client:
        client.cookies.set(TOKEN_COOKIE, VERIFY_TOKEN)
        for method, path, body in code_requests:
            assert client.request(method, path, json=body).status_code == 404
        with pytest.raises(WebSocketDenialResponse) as denied:
            with client.websocket_connect(
                "/api/terminals/t1/ws",
                headers={"host": "localhost", "origin": "http://localhost"},
            ):
                pass
        assert denied.value.status_code == 404
        assert client.get("/api/health").status_code == 200

    desktop = create_app(
        Settings(_data_dir(tmp_path / "desktop"), desktop=True, token=TOKEN)
    )
    with TestClient(desktop, base_url=ORIGIN) as client:
        header_only = {"x-verstehen-token": TOKEN}
        for method, path, body in code_requests:
            response = client.request(method, path, json=body, headers=header_only)
            assert response.status_code == 403
        assert client.get("/api/terminal/agents").status_code == 403
        assert (
            client.get("/api/terminal/agents", headers=COOKIE_HEADERS).status_code
            == 200
        )

    verification = create_app(
        Settings(_data_dir(tmp_path / "verify"), verify_token=VERIFY_TOKEN)
    )
    with TestClient(verification, base_url="http://localhost") as client:
        for method, path, body in code_requests:
            assert client.request(method, path, json=body).status_code == 403
        client.cookies.set(TOKEN_COOKIE, "wrong")
        assert client.get("/api/terminal/agents").status_code == 403
        with pytest.raises(WebSocketDenialResponse) as no_cookie:
            with client.websocket_connect(
                "/api/terminals/t1/ws",
                headers={"host": "localhost", "origin": "http://localhost"},
            ):
                pass
        assert no_cookie.value.status_code == 403
        client.cookies.set(TOKEN_COOKIE, VERIFY_TOKEN)
        assert client.get("/api/terminal/agents").status_code == 200
        assert client.get("/api/health").status_code == 200

    monkeypatch.setenv("VERSTEHEN_VERIFY_TOKEN", "short")
    with pytest.raises(ValueError, match="VERSTEHEN_VERIFY_TOKEN"):
        load_settings()
    monkeypatch.setenv("VERSTEHEN_VERIFY_TOKEN", VERIFY_TOKEN)
    assert load_settings(server=True).verify_token is None
    assert load_settings(desktop_token=TOKEN).verify_token is None


def test_websocket_round_trip_over_a_real_uvicorn_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))

    async def scenario() -> bytes:
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
        )
        serving = asyncio.create_task(server.serve())
        try:
            async with asyncio.timeout(15):
                while not server.started:
                    await asyncio.sleep(0.01)
                port = server.servers[0].sockets[0].getsockname()[1]
                terminal = app.state.terminal_service.open("s1", "shell", tmp_path)
                async with websockets.connect(
                    f"ws://127.0.0.1:{port}/api/terminals/{terminal.id}/ws",
                    origin=Origin(f"http://127.0.0.1:{port}"),
                    additional_headers={"Cookie": f"{TOKEN_COOKIE}={TOKEN}"},
                ) as socket:
                    await socket.send(
                        json.dumps({"type": "resize", "cols": 90, "rows": 30})
                    )
                    await socket.send(b'printf "__REAL_%s__\\n" "$(stty size)"\n')
                    received = bytearray()
                    while b"__REAL_30 90__" not in received:
                        message = await socket.recv()
                        if isinstance(message, bytes):
                            received.extend(message)
                    return bytes(received)
        finally:
            server.should_exit = True
            await serving

    assert b"__REAL_30 90__" in asyncio.run(scenario())


def _session_with_project(client: TestClient, project: Path) -> str:
    project.mkdir(exist_ok=True)
    return client.post(
        "/api/code/sessions", json={"folder": str(project)}, headers=COOKIE_HEADERS
    ).json()["id"]


def test_reconcile_opens_new_panes_is_idempotent_and_closes_removed_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = _session_with_project(client, tmp_path / "reconcile-project")
        terminals = app.state.terminal_service
        first = _reconcile(client, session_id, _layout("a", "b"), COOKIE_HEADERS)
        ids = _terminal_ids(first)
        assert set(ids) == {"a", "b"} and None not in ids.values()
        assert [p["exited"] for p in first.json()["panes"]] == [False, False]

        again = _reconcile(client, session_id, _layout("a", "b"), COOKIE_HEADERS)
        assert _terminal_ids(again) == ids
        assert len(terminals.list_session(session_id)) == 2

        removed = _reconcile(client, session_id, _layout("a"), COOKIE_HEADERS)
        assert _terminal_ids(removed) == {"a": ids["a"]}
        assert terminals.get(ids["b"]) is None
        assert terminals.get(ids["a"]) is not None
        saved = client.get(f"/api/code/sessions/{session_id}", headers=COOKIE_HEADERS)
        assert saved.json()["layout"] == _layout("a")


def test_reconcile_closes_orphans_the_layout_never_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "orphan-project"
    project.mkdir()
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = _session_with_project(client, project)
        terminals = app.state.terminal_service

        def open_terminals():
            return (
                terminals.open(session_id, "shell", project, pane_id="gone"),
                terminals.open(session_id, "shell", project),
                terminals.open("another-session", "shell", project, pane_id="gone"),
            )

        assert client.portal is not None
        orphan, unnamed, other = client.portal.call(open_terminals)
        reconciled = _reconcile(client, session_id, _layout("a"), COOKIE_HEADERS)
        assert terminals.get(orphan.id) is None
        assert terminals.get(unnamed.id) is None
        assert terminals.get(other.id) is other
        assert [t.pane_id for t in terminals.list_session(session_id)] == ["a"]
        assert _terminal_ids(reconciled)["a"] is not None


def test_a_failed_save_opens_and_closes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as client:
        session_id = _session_with_project(client, tmp_path / "save-project")
        terminals = app.state.terminal_service
        kept = _terminal_ids(
            _reconcile(client, session_id, _layout("a"), COOKIE_HEADERS)
        )

        async def failing_save(*_args: object) -> bool:
            raise OSError("disk full")

        monkeypatch.setattr(app.state.code_sessions_store, "save_layout", failing_save)
        failed = _reconcile(client, session_id, _layout("b"), COOKIE_HEADERS)
        assert failed.status_code == 500
        assert [t.id for t in terminals.list_session(session_id)] == [kept["a"]]


def test_a_missing_agent_is_an_error_on_its_pane_and_the_other_panes_still_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        real_which = app.state.terminal_service._which
        monkeypatch.setattr(
            app.state.terminal_service,
            "_which",
            lambda name: None if name == "claude" else real_which(name),
        )
        session_id = _session_with_project(client, tmp_path / "agent-project")
        layout = _layout("agent", kind="claude")
        layout["tabs"][0]["panes"].append({"id": "shell", "kind": "shell"})  # type: ignore[index]
        panes = {
            pane["pane_id"]: pane
            for pane in _reconcile(client, session_id, layout, COOKIE_HEADERS).json()[
                "panes"
            ]
        }
        assert panes["agent"]["terminal_id"] is None
        assert "claude" in panes["agent"]["error"].lower()
        assert panes["shell"]["error"] is None


def test_reconcile_keeps_a_failed_terminal_and_restore_replaces_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = _session_with_project(client, tmp_path / "exited-project")
        first = _terminal_ids(
            _reconcile(client, session_id, _layout("pane-1"), COOKIE_HEADERS)
        )["pane-1"]
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        with client.websocket_connect(
            f"/api/terminals/{first}/ws", headers={"host": HOST, "origin": ORIGIN}
        ) as ws:
            ws.send_bytes(b"exit 3\n")
            while True:
                message = ws.receive()
                text = message.get("text")
                if text and json.loads(text)["type"] == "exit":
                    break
                if message["type"] == "websocket.close":
                    break
        assert app.state.terminal_service.get(first).exited is True

        kept = _reconcile(client, session_id, _layout("pane-1"), COOKIE_HEADERS)
        assert kept.json()["panes"] == [
            {
                "pane_id": "pane-1",
                "terminal_id": first,
                "exited": True,
                "exit_code": 3,
                "error": None,
                "notice": None,
            }
        ]
        assert _detail(client, session_id)["terminals"] == [
            {"pane_id": "pane-1", "terminal_id": first, "exited": True}
        ]
        restored = _restore(client, session_id)
        assert restored.json()["layout"] == _layout("pane-1")
        fresh_id = _terminal_ids(restored)["pane-1"]
        assert fresh_id != first
        assert restored.json()["panes"][0]["exited"] is False
        assert app.state.terminal_service.get(first) is None


def test_restore_keeps_a_cleanly_exited_terminal_for_the_page_to_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = _session_with_project(client, tmp_path / "clean-exit-project")
        first = _terminal_ids(
            _reconcile(client, session_id, _layout("pane-1"), COOKIE_HEADERS)
        )["pane-1"]
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        with client.websocket_connect(
            f"/api/terminals/{first}/ws", headers={"host": HOST, "origin": ORIGIN}
        ) as ws:
            ws.send_bytes(b"exit 0\n")
            while True:
                text = ws.receive().get("text")
                if text and json.loads(text)["type"] == "exit":
                    break
        restored = _restore(client, session_id)
        (pane,) = restored.json()["panes"]
        assert (pane["terminal_id"], pane["exited"], pane["exit_code"]) == (
            first,
            True,
            0,
        )
        assert app.state.terminal_service.get(first) is not None
        emptied = _reconcile(client, session_id, _layout(), COOKIE_HEADERS)
        assert emptied.json()["panes"] == []
        assert app.state.terminal_service.get(first) is None


def test_restore_reconciles_the_current_saved_layout_and_never_writes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = _session_with_project(client, tmp_path / "restore-project")
        never_saved = _restore(client, session_id)
        assert never_saved.json() == {"layout": None, "panes": []}
        assert app.state.terminal_service.list_session(session_id) == []

        _reconcile(client, session_id, _layout("a", "b"), COOKIE_HEADERS)
        saved = _reconcile(client, session_id, _layout("a"), COOKIE_HEADERS)

        async def forbidden_save(*_args: object) -> bool:
            raise AssertionError("restore must not save the layout")

        monkeypatch.setattr(
            app.state.code_sessions_store, "save_layout", forbidden_save
        )
        restored = _restore(client, session_id)
        assert restored.status_code == 200
        assert restored.json()["layout"] == _layout("a")
        assert _terminal_ids(restored) == _terminal_ids(saved)
        assert [
            t.pane_id for t in app.state.terminal_service.list_session(session_id)
        ] == ["a"]
        assert _restore(client, "missing").status_code == 404
        assert _restore(client, session_id, cols=0).status_code == 400


def test_concurrent_reconciles_of_one_session_are_serialized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = _session_with_project(client, tmp_path / "race-project")
        store = app.state.code_sessions_store
        real_save = store.save_layout
        running = 0
        most_running = 0

        async def slow_save(*args: object) -> bool:
            nonlocal running, most_running
            running += 1
            most_running = max(most_running, running)
            await asyncio.sleep(0.05)
            try:
                return await real_save(*args)
            finally:
                running -= 1

        monkeypatch.setattr(store, "save_layout", slow_save)
        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(
                pool.map(
                    lambda _: _reconcile(
                        client, session_id, _layout("a", "b"), COOKIE_HEADERS
                    ),
                    range(4),
                )
            )
        assert most_running == 1
        assert all(_terminal_ids(r) == _terminal_ids(responses[0]) for r in responses)
        assert len(app.state.terminal_service.list_session(session_id)) == 2


def _tab(tab_id: str, *pane_ids: str) -> dict[str, object]:
    return {
        "id": tab_id,
        "direction": None,
        "ratio": 0.5,
        "panes": [{"id": pane_id, "kind": "shell"} for pane_id in pane_ids],
    }


@pytest.mark.parametrize(
    "layout",
    [
        {"tabs": [_tab("t", "a"), _tab("t", "b")], "activeTabId": "t"},
        {"tabs": [_tab("t1", "a"), _tab("t2", "a")], "activeTabId": "t1"},
        {"tabs": [_tab("t", "a", "a")], "activeTabId": "t"},
        {"tabs": [_tab("", "a")], "activeTabId": None},
        {"tabs": [_tab("t", "")], "activeTabId": "t"},
        {"tabs": [_tab("t")], "activeTabId": "t"},
        {"tabs": [_tab("t", "a", "b", "c")], "activeTabId": "t"},
        {"tabs": [_tab("t", "a")], "activeTabId": "missing"},
        {
            "tabs": [_tab(f"t{n}", f"p{n}") for n in range(MAX_LAYOUT_TABS + 1)],
            "activeTabId": None,
        },
    ],
    ids=[
        "duplicate-tab-ids",
        "duplicate-pane-ids-across-tabs",
        "duplicate-pane-ids-in-a-tab",
        "empty-tab-id",
        "empty-pane-id",
        "tab-without-panes",
        "three-panes",
        "unknown-active-tab",
        "too-many-tabs",
    ],
)
def test_an_invalid_layout_is_refused_and_nothing_is_saved_or_opened(
    layout: dict[str, object], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = _session_with_project(client, tmp_path / "invalid-project")
        refused = _reconcile(client, session_id, layout, COOKIE_HEADERS)
        assert refused.status_code == 400
        assert _detail(client, session_id)["layout"] is None
        assert app.state.terminal_service.list_session(session_id) == []


def test_a_layout_with_the_most_tabs_and_no_active_tab_is_accepted_and_a_huge_body_is_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = _session_with_project(client, tmp_path / "limits-project")
        full: dict[str, object] = {
            "tabs": [_tab(f"t{n}", f"p{n}") for n in range(MAX_LAYOUT_TABS)],
            "activeTabId": None,
        }
        assert _reconcile(client, session_id, full, COOKIE_HEADERS).status_code == 200
        padding = "x" * MAX_LAYOUT_BODY_BYTES
        huge: dict[str, object] = {
            "tabs": [{**_tab("t", "a"), "title": padding}],
            "activeTabId": "t",
        }
        assert _reconcile(client, session_id, huge, COOKIE_HEADERS).status_code == 400
        assert len(_detail(client, session_id)["layout"]["tabs"]) == MAX_LAYOUT_TABS  # type: ignore[index]


def test_dimensions_outside_the_bounds_are_refused_before_saving(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = _session_with_project(client, tmp_path / "size-project")
        for extra in (
            {"cols": 0},
            {"rows": 0},
            {"cols": MAX_TERMINAL_DIMENSION + 1},
            {"rows": 70000},
        ):
            refused = _reconcile(
                client, session_id, _layout("a"), COOKIE_HEADERS, **extra
            )
            assert refused.status_code == 400
        assert _detail(client, session_id)["layout"] is None
        assert app.state.terminal_service.list_session(session_id) == []
        ok = _reconcile(
            client,
            session_id,
            _layout("a"),
            COOKIE_HEADERS,
            cols=MAX_TERMINAL_DIMENSION,
            rows=MIN_TERMINAL_DIMENSION,
        )
        assert ok.status_code == 200


def test_dimensions_and_ratio_must_be_strict_numbers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = _session_with_project(client, tmp_path / "strict-project")
        for extra in ({"cols": "80"}, {"rows": True}, {"cols": 80.5}):
            refused = _reconcile(
                client, session_id, _layout("a"), COOKIE_HEADERS, **extra
            )
            assert refused.status_code == 400
            assert _restore(client, session_id, **extra).status_code == 400
        for ratio in ('"0.5"', "true", "Infinity", "NaN"):
            body = (
                '{"layout": {"tabs": [{"id": "t", "direction": null, "ratio": '
                + ratio
                + ', "panes": [{"id": "a", "kind": "shell"}]}], "activeTabId": "t"}}'
            )
            refused = client.put(
                f"/api/code/sessions/{session_id}/layout",
                content=body,
                headers=COOKIE_HEADERS,
            )
            assert refused.status_code == 400
        assert _detail(client, session_id)["layout"] is None


def test_the_openapi_schema_declares_the_layout_request_body(tmp_path: Path):
    app = create_app(Settings(_data_dir(tmp_path / "data")))
    put = app.openapi()["paths"]["/api/code/sessions/{session_id}/layout"]["put"]
    schema = put["requestBody"]["content"]["application/json"]["schema"]
    assert "layout" in schema["properties"]
    assert "$ref" not in str(schema)


def test_a_websocket_resize_outside_the_bounds_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "resize-project"
    project.mkdir()
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        _, terminal_id = _create_desktop_code_session(client, project)
        terminal = app.state.terminal_service.get(terminal_id)
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        with client.websocket_connect(
            f"/api/terminals/{terminal_id}/ws", headers={"host": HOST, "origin": ORIGIN}
        ) as ws:
            for cols, rows in ((70000, 24), (80, 70000), (1001, 1001)):
                ws.send_text(json.dumps({"type": "resize", "cols": cols, "rows": rows}))
            ws.send_text(json.dumps({"type": "resize", "cols": 100, "rows": 30}))
            ws.send_bytes(b'printf "__SIZE_%s__\\n" "$(stty size)"\n')
            received = bytearray()
            while b"__SIZE_30 100__" not in received:
                received.extend(ws.receive().get("bytes") or b"")
        assert (terminal.rows, terminal.cols) == (30, 100)


def test_websocket_connect_resizes_the_pty_before_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        _, terminal_id = _create_desktop_code_session(client, tmp_path)
        terminal = app.state.terminal_service.get(terminal_id)
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        with client.websocket_connect(
            f"/api/terminals/{terminal_id}/ws?cols=61&rows=30",
            headers={"host": HOST, "origin": ORIGIN},
        ) as ws:
            receive_replay_start(ws)
            assert (terminal.cols, terminal.rows) == (61, 30)


@pytest.mark.parametrize(
    "query",
    ["cols=61", "rows=30", "cols=61.5&rows=30", "cols=0&rows=30", "cols=61&rows=1001"],
)
def test_websocket_connect_ignores_invalid_or_incomplete_sizes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: str
):
    _configure_clean_shell(monkeypatch, tmp_path)
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        _, terminal_id = _create_desktop_code_session(client, tmp_path)
        terminal = app.state.terminal_service.get(terminal_id)
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        with client.websocket_connect(
            f"/api/terminals/{terminal_id}/ws?{query}",
            headers={"host": HOST, "origin": ORIGIN},
        ) as ws:
            start = receive_replay_start(ws)
            assert (start["cols"], start["rows"]) == (80, 24)
            assert (terminal.cols, terminal.rows) == (80, 24)


def test_output_whose_send_failed_is_live_again_for_the_next_attach(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "dropped-project"
    project.mkdir()
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        _, terminal_id = _create_desktop_code_session(client, project)
        terminal = app.state.terminal_service.get(terminal_id)
        terminal.write(b"printf '__NEVER_%s__' 'SENT'\n")
        deadline = time.monotonic() + 5.0
        while b"__NEVER_SENT__" not in terminal._scrollback.snapshot():
            assert time.monotonic() < deadline
            time.sleep(0.02)
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        ws_headers = {"host": HOST, "origin": ORIGIN}
        url = f"/api/terminals/{terminal_id}/ws"

        async def disconnect_on_send(_self: object, _data: bytes) -> None:
            raise WebSocketDisconnect()

        with monkeypatch.context() as patch:
            patch.setattr(WebSocket, "send_bytes", disconnect_on_send)
            with client.websocket_connect(url, headers=ws_headers) as ws:
                receive_replay_start(ws)
                assert ws.receive_json() == {"type": "replay-end"}
        with client.websocket_connect(url, headers=ws_headers) as ws:
            receive_replay_start(ws)
            assert ws.receive_json() == {"type": "replay-end"}
            live = bytearray()
            while b"__NEVER_SENT__" not in live:
                live.extend(ws.receive_bytes())


def test_replay_sends_each_output_at_the_size_it_was_written_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "sized-project"
    project.mkdir()
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        headers = {"host": HOST, "origin": ORIGIN, "x-verstehen-token": TOKEN}
        _, terminal_id = _create_desktop_code_session(client, project)
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        url = f"/api/terminals/{terminal_id}/ws"
        with client.websocket_connect(url, headers=headers) as ws:
            received = bytearray()
            for cols, rows in ((120, 40), (61, 30)):
                ws.send_text(json.dumps({"type": "resize", "cols": cols, "rows": rows}))
                ws.send_bytes(b'printf "__SIZED_%s__\\n" "$(stty size)"\n')
                while f"__SIZED_{rows} {cols}__".encode() not in received:
                    received.extend(ws.receive().get("bytes") or b"")
        with client.websocket_connect(f"{url}?cols=50&rows=20", headers=headers) as ws:
            start = receive_replay_start(ws)
            parts = receive_sized_output(ws, start, "replay-end")
        sizes = [(cols, rows) for cols, rows, _ in parts]
        assert sizes[-2:] == [(120, 40), (61, 30)]
        assert b"__SIZED_40 120__" in parts[-2][2]
        assert b"__SIZED_30 61__" in parts[-1][2]


def test_a_wide_prompt_queued_before_a_narrow_reattach_is_announced_and_settled_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "queued-project"
    project.mkdir()
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        _, terminal_id = _create_desktop_code_session(client, project)
        terminal = app.state.terminal_service.get(terminal_id)
        terminal.resize(rows=24, cols=127)
        terminal.write(b"printf '__WIDE_%s__' 'QUEUED'\n")
        deadline = time.monotonic() + 5.0
        while b"__WIDE_QUEUED__" not in terminal._scrollback.snapshot():
            assert time.monotonic() < deadline
            time.sleep(0.02)
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        headers = {"host": HOST, "origin": ORIGIN}
        with client.websocket_connect(
            f"/api/terminals/{terminal_id}/ws?cols=61&rows=24", headers=headers
        ) as ws:
            start = receive_replay_start(ws)
            assert start["undelivered"] is True
            assert ws.receive_json() == {"type": "replay-end"}
            cols, _, output = receive_sized_output(ws, start, "replay-settled")[-1]
            assert cols == 127
            assert b"__WIDE_QUEUED__" in output


@pytest.mark.slow
def test_desktop_csp_allows_wasm_compilation_without_unsafe_eval():
    from playwright.sync_api import Route, sync_playwright

    app = "http://127.0.0.1:8420/"

    def serve(route: Route) -> None:
        route.fulfill(
            content_type="text/html",
            headers={"Content-Security-Policy": DESKTOP_CSP},
            body="<script>"
            "try { new WebAssembly.Module(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0]));"
            " window.wasmOk = true; } catch (e) { window.wasmOk = String(e); }"
            "try { eval('1'); window.evalBlocked = false; }"
            " catch (e) { window.evalBlocked = true; }"
            "</script>",
        )

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chromium")
        page = browser.new_page()
        page.route("**/*", serve)
        page.goto(app)
        assert page.evaluate("window.wasmOk") is True
        assert page.evaluate("window.evalBlocked") is True
        browser.close()
