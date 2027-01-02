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
        json.dumps(
            [
                {"role": "teacher", "text": "Gravity", "title": "Lesson"},
                {"role": "teacher", "text": "Lesson two: orbits."},
                {"role": "teacher", "text": "Lesson three: acceleration."},
                {
                    "role": "sideQuestion",
                    "text": "Start with the **force** on each object.",
                },
                {
                    "role": "sideQuestion",
                    "text": "Compare the **mass** of each object.",
                },
            ]
        )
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
    assert start["environments"] == []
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
    monkeypatch.setattr("verstehen.providers.codex.live.SECONDS_PER_MINUTE", 0.01)
    fake_codex.sign_in(tmp_path / "data" / "codex")
    with live_client(tmp_path, fake_codex) as client:
        root = teach(client)
        segment = client.get(root).json()["side_segments"]["current"]
        with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
            ws.send_json({**OFFER, "segmentId": segment})
            assert ws.receive_json()["type"] == "answer"
            assert ws.receive_json() == {"type": "closed"}
        assert not client.get(root + "/side-chats").json()["threads"]
        assert len(fake_codex.requests("thread/realtime/stop")) == 1


def test_completed_voice_reaches_main_once_and_call_continues_at_the_next_step(
    tmp_path, fake_codex
):
    fake_codex.sign_in(tmp_path / "data" / "codex")
    fake_codex.script(
        {
            "voice": [
                {
                    "method": "transcript/done",
                    "params": {"role": "user", "text": "First step."},
                },
            ],
            "voice_update_after": "Lesson two: orbits.",
            "voice_updates": [
                {
                    "method": "transcript/done",
                    "params": {"role": "user", "text": "Second step."},
                },
            ],
        }
    )
    with live_client(tmp_path, fake_codex) as client:
        root = teach(client)
        first = client.get(root).json()["side_segments"]["current"]
        with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
            ws.send_json({**OFFER, "segmentId": first})
            assert ws.receive_json()["type"] == "answer"
            assert ws.receive_json()["text"] == "First step."
            assert client.post(
                root + "/input", json={"type": "text", "text": "Continue"}
            ).is_success
            assert "[DONE]" in client.get(root + "/stream").text
            assert ws.receive_json()["text"] == "Second step."
            detail = client.get(root).json()
            second = detail["side_segments"]["current"]
            assert second != first
            markers = [
                entry
                for entry in detail["entries"]
                if entry.get("marker_type") == "side-question"
            ]
            assert len(markers) == 1
            assert "Learner:\nFirst step." in markers[0]["content"]
            threads = client.get(root + "/side-chats").json()["threads"]
            assert {
                thread["anchor"]["entry_id"]: [m["text"] for m in thread["messages"]]
                for thread in threads
            } == {
                first: ["First step."],
                second: ["Second step."],
            }
            ws.send_json({"type": "stop"})
            assert ws.receive_json() == {"type": "closed"}
    assert all(
        update["role"] == "developer"
        for update in fake_codex.requests("thread/realtime/appendText")
    )
    assert not fake_codex.requests("thread/realtime/appendSpeech")


def test_live_delegates_once_and_appends_the_exchange_to_main(tmp_path, fake_codex):
    fake_codex.sign_in(tmp_path / "data" / "codex")
    handoff = {
        "method": "itemAdded",
        "params": {
            "item": {
                "type": "handoff_request",
                "handoff_id": "delegation_test",
                "input_transcript": "Ask Side Chat for a written hint.",
            }
        },
    }
    fake_codex.script(
        {
            "voice": [
                {
                    "method": "itemAdded",
                    "params": {"item": {"type": "handoff_request", "handoff_id": 25}},
                },
                {
                    "method": "itemAdded",
                    "params": {"item": {"type": "message", "text": "Backing answer"}},
                },
                handoff,
                handoff,
                {
                    "method": "itemAdded",
                    "params": {
                        "item": {
                            "type": "handoff_request",
                            "handoff_id": "delegation_follow_up",
                            "input_transcript": "Ask Side Chat for a follow-up.",
                        }
                    },
                },
            ]
        }
    )
    with live_client(tmp_path, fake_codex) as client:
        root = teach(client)
        before = client.get(root).json()
        segment = before["side_segments"]["current"]
        with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
            ws.send_json({**OFFER, "segmentId": segment})
            assert ws.receive_json()["type"] == "answer"
            assert ws.receive_json()["text"] == "Side Chat has answered."
            assert ws.receive_json()["text"] == "Side Chat has answered."
            [thread] = client.get(root + "/side-chats").json()["threads"]
            texts = [
                "Live consultation\n\nAsk Side Chat for a written hint.",
                "Start with the **force** on each object.",
                "Live consultation\n\nAsk Side Chat for a follow-up.",
                "Compare the **mass** of each object.",
            ]
            assert [
                message["text"]
                for message in thread["messages"]
                if message["model"] != "codex-live"
            ] == texts
            assert [
                message["text"]
                for message in thread["messages"]
                if message["model"] == "codex-live"
            ] == ["Side Chat has answered."] * 2
            ws.send_json({"type": "stop"})
            assert ws.receive_json() == {"type": "closed"}
        assert client.get(root).json()["entries"] == before["entries"]
        for expected in ("Lesson two: orbits.", "Lesson three: acceleration."):
            assert client.post(
                root + "/input", json={"type": "text", "text": "Continue"}
            ).is_success
            assert "[DONE]" in client.get(root + "/stream").text
            entries = client.get(root).json()["entries"]
            assert entries[: len(before["entries"])] == before["entries"]
            markers = [
                entry["content"]
                for entry in entries
                if entry.get("marker_type") == "side-question"
            ]
            assert len(markers) == len(texts) + 2
            assert (
                sum("Helper:\nSide Chat has answered." in marker for marker in markers)
                == 2
            )
            for label, text in zip(
                ["Consultation requested through Live", "Helper"] * 2,
                texts,
                strict=True,
            ):
                assert sum(f"{label}:\n{text}" in marker for marker in markers) == 1
            assert any(
                part.get("text") == expected
                for entry in entries[len(before["entries"]) :]
                for part in entry.get("parts", [])
            )
            before = {"entries": entries}
    [start] = fake_codex.requests("thread/realtime/start")
    assert start["clientManagedHandoffs"] and start["delegationAckFiller"] is False
    first, second = fake_codex.requests("thread/realtime/appendSpeech")
    assert "**force**" in first["text"]
    assert "**mass**" in second["text"]
