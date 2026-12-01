import asyncio
import json
import os
import subprocess
from pathlib import Path

import pytest
import uvicorn
import websockets
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse
from websockets.typing import Origin

from verstehen.app import create_app
from verstehen.cli import mint_device_token
from verstehen.config import TOKEN_COOKIE, Settings, load_settings
from verstehen.terminal import fonts as terminal_fonts
from verstehen.terminal.folder_picker import StaticFolderPicker
from verstehen.terminal.fonts import list_monospace_fonts, resolve_font_file

TOKEN = "test-token-" * 8
VERIFY_TOKEN = "verify-token-" * 8
ORIGIN = "http://127.0.0.1:8765"
HOST = "127.0.0.1:8765"
COOKIE_HEADERS = {"Cookie": f"{TOKEN_COOKIE}={TOKEN}"}


def _data_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def _configure_clean_shell(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    monkeypatch.setenv("SHELL", "/bin/sh")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("ENV", raising=False)


def _create_desktop_code_session(client: TestClient, folder: Path) -> tuple[str, str]:
    headers = COOKIE_HEADERS
    session = client.post(
        "/api/code/sessions",
        json={"folder": str(folder)},
        headers=headers,
    )
    assert session.status_code == 200
    session_id = session.json()["id"]
    term = client.post(
        f"/api/code/sessions/{session_id}/terminals",
        json={"kind": "shell", "cols": 80, "rows": 24},
        headers=headers,
    )
    assert term.status_code == 200
    return session_id, term.json()["id"]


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
        term = client.post(
            f"/api/code/sessions/{session.json()['id']}/terminals",
            json={"kind": "shell"},
        )
        assert term.status_code == 200
        term_id = term.json()["id"]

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
                ("PUT", "/api/code/sessions/s1/layout", {"layout": {}}),
                ("GET", "/api/code/recent-folders", None),
                ("POST", "/api/code/sessions/s1/terminals", {"kind": "shell"}),
                ("DELETE", "/api/terminals/t1", None),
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

        layout = {"tabs": [{"id": "t1", "panes": [{"id": "p1", "kind": "shell"}]}]}
        put_resp = client.put(
            f"/api/code/sessions/{data_a['id']}/layout", json={"layout": layout}
        )
        assert put_resp.status_code == 200
        assert put_resp.json() == {"ok": True}
        assert client.get(f"/api/code/sessions/{data_a['id']}").json() == {
            "id": data_a["id"],
            "title": "alpha-project",
            "folder": str(project_a.resolve()),
            "layout": layout,
        }

        chat_id = client.post(
            "/api/sessions", json={"title": "Chat", "kind": "chat"}
        ).json()["id"]
        assert client.get(f"/api/code/sessions/{chat_id}").status_code == 404
        assert (
            client.put(
                f"/api/code/sessions/{chat_id}/layout", json={"layout": {}}
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/code/sessions/{chat_id}/terminals", json={"kind": "shell"}
            ).status_code
            == 404
        )
        assert client.get("/api/code/sessions/missing").status_code == 404

        t1 = client.post(
            f"/api/code/sessions/{data_a['id']}/terminals", json={"kind": "shell"}
        ).json()["id"]
        t2 = client.post(
            f"/api/code/sessions/{data_a['id']}/terminals", json={"kind": "shell"}
        ).json()["id"]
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
        assert asyncio.run(app.state.code_sessions_store.get(data_a["id"])) is None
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
            assert ws.receive_json() == {"type": "replay-start"}
            message = ws.receive()
            if message.get("bytes"):
                message = ws.receive()
            assert json.loads(message["text"]) == {"type": "replay-end"}
            ws.send_bytes(b"echo __LIVE_OUTPUT__\n")
            received = bytearray()
            while b"__LIVE_OUTPUT__" not in received:
                received.extend(ws.receive_bytes())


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

        assert (
            client.post(
                "/api/code/sessions/unknown/terminals",
                json={"kind": "shell"},
                headers=headers,
            ).status_code
            == 404
        )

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
            assert ws.receive_json() == {"type": "replay-start"}
            scrollback = ws.receive_bytes()
            assert b"__WS_ECHO_35 110__" in scrollback
            assert ws.receive_json() == {"type": "replay-end"}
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

        deleted = client.delete(f"/api/terminals/{terminal_id}", headers=headers)
        assert deleted.status_code == 200
        assert deleted.json() == {"ok": True}
        assert (
            client.delete(f"/api/terminals/{terminal_id}", headers=headers).status_code
            == 404
        )

        missing_dir = tmp_path / "gone"
        missing_dir.mkdir()
        gone_id = client.post(
            "/api/code/sessions",
            json={"folder": str(missing_dir)},
            headers=headers,
        ).json()["id"]
        missing_dir.rmdir()
        assert (
            client.post(
                f"/api/code/sessions/{gone_id}/terminals",
                json={"kind": "shell"},
                headers=headers,
            ).status_code
            == 400
        )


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
        if argv == ["fc-list", ":spacing=mono", "family"]:
            return subprocess.CompletedProcess(
                argv,
                0,
                stdout="Zeta Mono,Zeta Mono Regular\nAlpha Mono\nWoff Mono\nOtf Mono\nTtc Mono\nUnlisted Mono\nAlpha Mono\n",
                stderr="",
            )
        if argv == ["fc-list", ":spacing=mono", "file"]:
            return subprocess.CompletedProcess(
                argv,
                0,
                stdout=f"{ttf_font}: \n{otf_font}: \n{ttc_font}: \n{woff_font}: \n",
                stderr="",
            )
        if argv[:3] == ["fc-match", "-f", "%{family}|%{weight}|%{slant}|%{file}"]:
            mapping = {
                "Alpha Mono": str(ttf_font),
                "Otf Mono": str(otf_font),
                "Ttc Mono": str(ttc_font),
                "Woff Mono": str(woff_font),
                "Unlisted Mono": str(unlisted_font),
            }
            file = mapping.get(argv[3], "/etc/passwd")
            return subprocess.CompletedProcess(
                argv, 0, stdout=f"{argv[3]}|80|0|{file}", stderr=""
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
    assert resolve_font_file("Alpha Mono") == ttf_font.resolve()
    assert resolve_font_file("Otf Mono") == otf_font.resolve()
    assert resolve_font_file("Ttc Mono") == ttc_font.resolve()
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


def test_font_file_style_resolves_real_variants_and_skips_missing_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    regular = tmp_path / "Alpha-Regular.ttf"
    bold = tmp_path / "Alpha-Bold.ttf"
    regular.write_bytes(b"REGULAR")
    bold.write_bytes(b"BOLD")
    matches = {
        "Alpha Mono": f"Alpha Mono|80|0|{regular}",
        "Alpha Mono:weight=bold": f"Alpha Mono,Alpha Mono Bold|200|0|{bold}",
        "Alpha Mono:slant=italic": f"Alpha Mono|80|0|{regular}",
        "Alpha Mono:weight=bold:slant=italic": f"Alpha Mono|200|0|{bold}",
        "Beta Mono": f"Other Family|80|0|{regular}",
    }

    def fake_run(
        argv: list[str], **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        if argv == ["fc-list", ":spacing=mono", "family"]:
            return subprocess.CompletedProcess(
                argv, 0, stdout="Alpha Mono\nBeta Mono\n", stderr=""
            )
        if argv == ["fc-list", ":spacing=mono", "file"]:
            return subprocess.CompletedProcess(
                argv, 0, stdout=f"{regular}: \n{bold}: \n", stderr=""
            )
        if argv[:3] == ["fc-match", "-f", "%{family}|%{weight}|%{slant}|%{file}"]:
            return subprocess.CompletedProcess(
                argv,
                0,
                stdout=matches.get(argv[3], "Other|80|0|/etc/passwd"),
                stderr="",
            )
        return subprocess.CompletedProcess(argv, 1, stdout="", stderr="unknown")

    monkeypatch.setattr(terminal_fonts.subprocess, "run", fake_run)

    assert resolve_font_file("Alpha Mono", "regular") == regular.resolve()
    assert resolve_font_file("Alpha Mono", "bold") == bold.resolve()
    assert resolve_font_file("Alpha Mono", "italic") is None
    assert resolve_font_file("Alpha Mono", "bold-italic") is None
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
        missing = client.get(
            path, params={"family": "Alpha Mono", "style": "bold-italic"}
        )
        assert (missing.status_code, missing.content) == (204, b"")
        for family, style in (
            ("Alpha Mono", "oblique"),
            ("Alpha Mono", ":file=/etc/passwd"),
            ("Unknown", "bold"),
        ):
            resp = client.get(path, params={"family": family, "style": style})
            assert resp.status_code == 404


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
        ("DELETE", "/api/terminals/t1", None),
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


def test_session_terminals_route_lists_running_terminals_with_their_pane_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "list-project"
    project.mkdir()
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = client.post(
            "/api/code/sessions", json={"folder": str(project)}, headers=COOKIE_HEADERS
        ).json()["id"]
        opened = client.post(
            f"/api/code/sessions/{session_id}/terminals",
            json={"kind": "shell", "pane_id": "pane-1"},
            headers=COOKIE_HEADERS,
        ).json()
        listed = client.get(
            f"/api/code/sessions/{session_id}/terminals", headers=COOKIE_HEADERS
        )
        assert listed.json() == {
            "terminals": [
                {
                    "terminal_id": opened["id"],
                    "pane_id": "pane-1",
                    "kind": "shell",
                    "exited": False,
                }
            ]
        }
        again = client.post(
            f"/api/code/sessions/{session_id}/terminals",
            json={"kind": "shell", "pane_id": "pane-1"},
            headers=COOKIE_HEADERS,
        ).json()
        assert again["id"] == opened["id"]
        client.delete(f"/api/terminals/{opened['id']}", headers=COOKIE_HEADERS)
        empty = client.get(
            f"/api/code/sessions/{session_id}/terminals", headers=COOKIE_HEADERS
        )
        assert empty.json() == {"terminals": []}


def test_closing_a_pane_terminal_by_pane_id_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "pane-close-project"
    project.mkdir()
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = client.post(
            "/api/code/sessions", json={"folder": str(project)}, headers=COOKIE_HEADERS
        ).json()["id"]
        opened = client.post(
            f"/api/code/sessions/{session_id}/terminals",
            json={"kind": "shell", "pane_id": "pane-1"},
            headers=COOKIE_HEADERS,
        ).json()
        url = f"/api/code/sessions/{session_id}/panes/pane-1/terminal"
        assert client.delete(url, headers=COOKIE_HEADERS).json() == {"ok": True}
        assert app.state.terminal_service.get(opened["id"]) is None
        assert client.delete(url, headers=COOKIE_HEADERS).json() == {"ok": True}
        other = f"/api/code/sessions/{session_id}/panes/never-opened/terminal"
        assert client.delete(other, headers=COOKIE_HEADERS).status_code == 200


def test_opening_a_pane_whose_terminal_exited_starts_a_fresh_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _configure_clean_shell(monkeypatch, tmp_path)
    project = tmp_path / "exited-project"
    project.mkdir()
    app = create_app(Settings(_data_dir(tmp_path / "data"), desktop=True, token=TOKEN))
    with TestClient(app, base_url=ORIGIN) as client:
        session_id = client.post(
            "/api/code/sessions", json={"folder": str(project)}, headers=COOKIE_HEADERS
        ).json()["id"]
        url = f"/api/code/sessions/{session_id}/terminals"
        opened = client.post(
            url, json={"kind": "shell", "pane_id": "pane-1"}, headers=COOKIE_HEADERS
        ).json()
        client.cookies.set(TOKEN_COOKIE, TOKEN)
        with client.websocket_connect(
            f"/api/terminals/{opened['id']}/ws",
            headers={"host": HOST, "origin": ORIGIN},
        ) as ws:
            ws.send_bytes(b"exit 0\n")
            while True:
                message = ws.receive()
                text = message.get("text")
                if text and json.loads(text)["type"] == "exit":
                    break
                if message["type"] == "websocket.close":
                    break
        assert app.state.terminal_service.get(opened["id"]).exited is True

        fresh = client.post(
            url, json={"kind": "shell", "pane_id": "pane-1"}, headers=COOKIE_HEADERS
        ).json()
        assert fresh["id"] != opened["id"]
        listed = client.get(url, headers=COOKIE_HEADERS).json()["terminals"]
        assert [t["terminal_id"] for t in listed] == [fresh["id"]]
        assert listed[0]["exited"] is False
