import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse

from verstehen.app import create_app
from verstehen.config import TOKEN_COOKIE, Settings

HEADERS = {"host": "localhost", "origin": "http://localhost"}
OFFER = {"type": "offer", "sdp": "test offer", "shareWithTutor": True}


def live_client(tmp_path: Path, fake_codex) -> TestClient:
    (tmp_path / "data").mkdir(exist_ok=True)
    script = tmp_path / "lesson.json"
    script.write_text(
        json.dumps([{"role": "teacher", "text": "Gravity", "title": "Lesson"}])
    )
    settings = Settings(
        tmp_path / "data",
        verify_token="window",
        fake_model_script=script,
        codex_command=fake_codex.command,
    )
    return TestClient(
        create_app(settings),
        base_url="http://localhost",
        cookies={TOKEN_COOKIE: "window"},
    )


def teach(client: TestClient) -> str:
    pick = {"account": "fake", "model": "fake"}
    assert client.put(
        "/api/settings",
        json={
            "models": {
                "strong": pick,
                "cheap": {"account": "fake", "model": "fake-title"},
                "vision": pick,
            }
        },
    ).is_success
    root = "/api/sessions/" + client.post("/api/sessions", json={}).json()["id"]
    client.post(root + "/input", json={"type": "text", "text": "Teach"})
    assert "[DONE]" in client.get(root + "/stream").text
    return root


def test_live_requires_the_trusted_window_and_a_signed_in_account(tmp_path, fake_codex):
    with live_client(tmp_path, fake_codex) as client:
        with pytest.raises(WebSocketDenialResponse) as denied:
            with client.websocket_connect(
                "/api/sessions/a/live",
                headers={**HEADERS, "origin": "https://example.com"},
            ):
                pytest.fail("accepted cross-site socket")
        assert denied.value.status_code == 403
        with client.websocket_connect("/api/sessions/a/live", headers=HEADERS) as ws:
            assert "Sign in" in ws.receive_json()["message"]
        assert not fake_codex.servers()


def test_hangup_saves_final_speech_before_acknowledging_and_leaves_the_lesson_alone(
    tmp_path, fake_codex
):
    fake_codex.sign_in(tmp_path / "data" / "codex")
    fake_codex.script(
        {
            "voice": [
                {
                    "method": "transcript/delta",
                    "params": {"role": "user", "delta": "Wh"},
                },
                {
                    "method": "transcript/done",
                    "params": {"role": "user", "text": "Why?"},
                },
                {
                    "method": "transcript/done",
                    "params": {"role": "assistant", "text": "Mass."},
                },
            ]
        }
    )
    with live_client(tmp_path, fake_codex) as client:
        root = teach(client)
        before = client.get(root).json()["entries"]
        segment = client.get(root).json()["side_segments"]["current"]
        with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
            ws.send_json({**OFFER, "segmentId": segment})
            assert ws.receive_json() == {"type": "answer", "sdp": "test answer"}
            assert ws.receive_json() == {"type": "delta", "role": "user", "delta": "Wh"}
            assert ws.receive_json()["text"] == "Why?"
            assert ws.receive_json()["text"] == "Mass."
            with client.websocket_connect(root + "/live", headers=HEADERS) as other:
                assert "current Live call" in other.receive_json()["message"]
            ws.send_json({"type": "stop"})
            assert ws.receive_json() == {"type": "closed"}
        [thread] = client.get(root + "/side-chats").json()["threads"]
        assert thread["share_with_tutor"]
        assert [m["text"] for m in thread["messages"]] == ["Why?", "Mass."]
        assert client.get(root).json()["entries"] == before
    [start] = fake_codex.requests("thread/start")
    assert start["ephemeral"] and not start["dynamicTools"]
    assert start["config"]["web_search"] == "disabled"
    [voice] = fake_codex.requests("thread/realtime/start")
    assert voice["transport"] == {"type": "webrtc", "sdp": "test offer"}
    assert "Gravity" in voice["initialItems"][0]["text"]
    assert not voice["includeStartupContext"]
    assert fake_codex.requests("thread/realtime/stop") == [
        {"threadId": voice["threadId"]}
    ]
    assert not fake_codex.requests("turn/start")


def test_stale_segment_is_refused_and_an_interrupted_private_call_keeps_only_final_text(
    tmp_path, fake_codex
):
    fake_codex.sign_in(tmp_path / "data" / "codex")
    fake_codex.script(
        {
            "voice": [
                {
                    "method": "transcript/done",
                    "params": {"role": "user", "text": "Can you explain?"},
                },
                {
                    "method": "transcript/delta",
                    "params": {"role": "assistant", "delta": "Half"},
                },
                {"method": "error", "params": {"message": "provider failure"}},
            ]
        }
    )
    with live_client(tmp_path, fake_codex) as client:
        root = teach(client)
        with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
            ws.send_json({**OFFER, "segmentId": "old"})
            assert "moved on" in ws.receive_json()["message"]
        assert not fake_codex.requests("thread/realtime/start")
        segment = client.get(root).json()["side_segments"]["current"]
        with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
            ws.send_json({**OFFER, "segmentId": segment, "shareWithTutor": False})
            assert [ws.receive_json()["type"] for _ in range(4)] == [
                "answer",
                "transcript",
                "delta",
                "error",
            ]
        [thread] = client.get(root + "/side-chats").json()["threads"]
        assert not thread["share_with_tutor"]
        assert [m["text"] for m in thread["messages"]] == ["Can you explain?"]


def test_silence_stops_the_call_without_creating_an_empty_chat(
    tmp_path, fake_codex, monkeypatch
):
    monkeypatch.setattr("verstehen.providers.codex.live.IDLE_SECONDS", 0.05)
    fake_codex.sign_in(tmp_path / "data" / "codex")
    with live_client(tmp_path, fake_codex) as client:
        root = teach(client)
        segment = client.get(root).json()["side_segments"]["current"]
        with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
            ws.send_json({**OFFER, "segmentId": segment})
            assert ws.receive_json()["type"] == "answer"
            assert ws.receive_json() == {"type": "error", "message": "Live timed out."}
        assert not client.get(root + "/side-chats").json()["threads"]
        assert len(fake_codex.requests("thread/realtime/stop")) == 1
