import asyncio
import json
from pathlib import Path
from threading import Event

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketDenialResponse

from verstehen.api.live import LessonVoice
from verstehen.app import create_app
from verstehen.config import TOKEN_COOKIE, Settings
from verstehen.sidechat.live import LIVE_REWOUND
from verstehen.sidechat.service import SideChatRefused
from verstehen.store.rewinds import RemovedContent
from verstehen.store.side_chats import SideAnchor, SideExchange, SideThread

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
            assert len(markers) == 1
            assert (
                sum(
                    marker.count("Helper:\nSide Chat has answered.")
                    for marker in markers
                )
                == 2
            )
            for label, text in zip(
                ["Consultation requested through Live", "Helper"] * 2,
                texts,
                strict=True,
            ):
                assert sum(marker.count(f"{label}:\n{text}") for marker in markers) == 1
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


@pytest.mark.parametrize("before_caption", [True, False])
def test_sharing_off_before_or_after_the_first_caption_keeps_it_from_main(
    tmp_path, fake_codex, monkeypatch, before_caption
):
    fake_codex.sign_in(tmp_path / "data" / "codex")
    fake_codex.script(
        {
            "voice": [
                {
                    "method": "transcript/done",
                    "params": {"role": "user", "text": "Private first utterance"},
                }
            ],
        }
    )
    voiced = LessonVoice.frame
    shared = asyncio.Event()
    frame_waiting = Event()

    async def hold_first_caption(self, frame):
        if before_caption and frame["type"] == "transcript":
            frame_waiting.set()
            await shared.wait()
        await voiced(self, frame)

    monkeypatch.setattr(LessonVoice, "frame", hold_first_caption)
    with live_client(tmp_path, fake_codex) as client:
        root = teach(client)
        segment = client.get(root).json()["side_segments"]["current"]
        assert isinstance(client.app, FastAPI)
        service = client.app.state.side_chat_service
        set_share = service.set_share_with_tutor

        async def shared_in_store(session_id, thread_id, share):
            try:
                return await set_share(session_id, thread_id, share)
            finally:
                shared.set()

        monkeypatch.setattr(service, "set_share_with_tutor", shared_in_store)
        with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
            ws.send_json({**OFFER, "segmentId": segment})
            assert ws.receive_json()["type"] == "answer"
            if before_caption:
                assert frame_waiting.wait(3)
            else:
                assert ws.receive_json()["type"] == "transcript"
            ws.send_json(
                {"type": "share", "segmentId": segment, "shareWithTutor": False}
            )
            assert client.portal is not None
            client.portal.call(asyncio.wait_for, shared.wait(), 3)
            if before_caption:
                assert ws.receive_json()["type"] == "transcript"
            [thread] = client.get(root + "/side-chats").json()["threads"]
            assert not thread["share_with_tutor"]
            assert [message["text"] for message in thread["messages"]] == [
                "Private first utterance"
            ]
            assert client.post(
                root + "/input", json={"type": "text", "text": "Continue"}
            ).is_success
            assert "[DONE]" in client.get(root + "/stream").text
            entries = client.get(root).json()["entries"]
            assert all(entry.get("marker_type") != "side-question" for entry in entries)
            ws.send_json({"type": "stop"})
            assert ws.receive_json() == {"type": "closed"}


def test_cancelled_live_reply_drops_the_partial_and_releases_the_previous_step(
    tmp_path, fake_codex
):
    fake_codex.sign_in(tmp_path / "data" / "codex")
    fake_codex.script(
        {
            "voice": [
                {
                    "method": "transcript/done",
                    "params": {"role": "user", "text": "Step one question"},
                },
                {
                    "method": "transcript/delta",
                    "params": {"role": "assistant", "delta": "Abandoned"},
                },
                {
                    "method": "itemAdded",
                    "params": {"item": {"type": "response.cancelled"}},
                },
            ],
            "voice_update_after": "Lesson two: orbits.",
            "voice_updates": [
                {
                    "method": "transcript/delta",
                    "params": {"role": "assistant", "delta": "New"},
                },
                {
                    "method": "transcript/done",
                    "params": {"role": "assistant", "text": "New step reply"},
                },
            ],
        }
    )
    with live_client(tmp_path, fake_codex) as client:
        root = teach(client)
        first = client.get(root).json()["side_segments"]["current"]
        with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
            ws.send_json({**OFFER, "segmentId": first})
            assert [ws.receive_json()["type"] for _ in range(3)] == [
                "answer",
                "transcript",
                "delta",
            ]
            assert ws.receive_json() == {"type": "cancelled", "role": "assistant"}
            assert client.post(
                root + "/input", json={"type": "text", "text": "Continue"}
            ).is_success
            assert "[DONE]" in client.get(root + "/stream").text
            second = client.get(root).json()["side_segments"]["current"]
            assert ws.receive_json()["delta"] == "New"
            assert ws.receive_json()["text"] == "New step reply"
            ws.send_json({"type": "stop"})
            assert ws.receive_json() == {"type": "closed"}
        threads = client.get(root + "/side-chats").json()["threads"]
        assert {
            thread["anchor"]["entry_id"]: [m["text"] for m in thread["messages"]]
            for thread in threads
        } == {
            first: ["Step one question"],
            second: ["New step reply"],
        }


def test_live_handoff_waits_for_a_typed_answer_and_retries_with_the_same_identity(
    tmp_path, fake_codex, monkeypatch
):
    fake_codex.sign_in(tmp_path / "data" / "codex")
    fake_codex.script(
        {
            "voice": [
                {
                    "method": "itemAdded",
                    "params": {
                        "item": {
                            "type": "handoff_request",
                            "handoff_id": "busy",
                            "input_transcript": "Live hint please",
                        }
                    },
                }
            ],
        }
    )
    release = asyncio.Event()
    waiting = Event()
    attempts = []
    with live_client(tmp_path, fake_codex) as client:
        root = teach(client)
        segment = client.get(root).json()["side_segments"]["current"]
        assert isinstance(client.app, FastAPI)
        service = client.app.state.side_chat_service
        answer = service.answer
        ask = service.ask

        async def hold_typed(*args, question_id, **kwargs):
            if question_id == "typed":
                await release.wait()
            await answer(*args, question_id=question_id, **kwargs)

        async def track_live(session_id, input, *, live_revision=None, live_share=None):
            result = await ask(
                session_id, input, live_revision=live_revision, live_share=live_share
            )
            if live_revision is not None:
                attempts.append(
                    (
                        input.request_id,
                        live_revision,
                        isinstance(result, SideChatRefused),
                    )
                )
                if isinstance(result, SideChatRefused):
                    assert result.busy and result.thread_id == f"side_{segment}"
                    waiting.set()
            return result

        monkeypatch.setattr(service, "answer", hold_typed)
        monkeypatch.setattr(service, "ask", track_live)
        try:
            assert client.post(
                root + "/side-chats",
                json={
                    "anchor": {"entry_id": segment},
                    "text": "Typed question",
                    "request_id": "typed",
                },
            ).is_success
            with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
                ws.send_json({**OFFER, "segmentId": segment})
                assert ws.receive_json()["type"] == "answer"
                assert waiting.wait(3)
                assert len(attempts) == 1 and attempts[0][2]
                assert client.portal is not None
                client.portal.call(release.set)
                assert ws.receive_json()["text"] == "Side Chat has answered."
                ws.send_json({"type": "stop"})
                assert ws.receive_json() == {"type": "closed"}
        finally:
            assert client.portal is not None
            client.portal.call(release.set)
        [(request, revision, busy), (retried, retry_revision, refused)] = attempts
        assert busy and not refused
        assert request == retried and revision == retry_revision
        [thread] = client.get(root + "/side-chats").json()["threads"]
        assert [m["text"] for m in thread["messages"][:4]] == [
            "Typed question",
            "Start with the **force** on each object.",
            "Live consultation\n\nLive hint please",
            "Compare the **mass** of each object.",
        ]
        assert thread["messages"][3]["request_id"] == request
    [speech] = fake_codex.requests("thread/realtime/appendSpeech")
    assert "**mass**" in speech["text"]


@pytest.mark.parametrize("rewind", [False, True], ids=["unshare", "synced_rewind"])
def test_live_consultation_admission_observes_sharing_and_rewind(
    tmp_path, fake_codex, monkeypatch, rewind
):
    fake_codex.sign_in(tmp_path / "data" / "codex")
    fake_codex.script(
        {
            "voice": [
                {
                    "method": "itemAdded",
                    "params": {
                        "item": {
                            "type": "handoff_request",
                            "handoff_id": "pending",
                            "input_transcript": "Live hint please",
                        }
                    },
                }
            ]
        }
    )
    admitting = Event()
    share_received = Event()
    release = asyncio.Event()
    admissions = []
    calls = []

    with live_client(tmp_path, fake_codex) as client:
        root = teach(client)
        session_id = root.rsplit("/", 1)[-1]
        segment = client.get(root).json()["side_segments"]["current"]
        assert isinstance(client.app, FastAPI)
        assert client.portal is not None
        portal = client.portal
        state = client.app.state
        service = state.side_chat_service
        before_ask = service.before_ask
        ask = service.ask
        append = service.side_chats_store.append
        receive_json = WebSocket.receive_json
        consult = LessonVoice.consult

        async def hold_admission(sid):
            if calls and not release.is_set():
                admitting.set()
                await release.wait()
            await before_ask(sid)

        async def record_admission(sid, input, **kwargs):
            result = await ask(sid, input, **kwargs)
            if kwargs.get("live_revision") is not None:
                admissions.append(result)
            return result

        async def record_share(socket, *args, **kwargs):
            frame = await receive_json(socket, *args, **kwargs)
            if frame.get("type") == "share":
                share_received.set()
            return frame

        async def record_call(voice, lesson, text):
            calls.append(voice)
            await consult(voice, lesson, text)

        async def append_private(sid, thread, exchange, *args):
            if exchange and exchange.role == "user":
                assert thread.share_with_tutor is False
            await append(sid, thread, exchange, *args)

        monkeypatch.setattr(service, "before_ask", hold_admission)
        monkeypatch.setattr(service, "ask", record_admission)
        monkeypatch.setattr(WebSocket, "receive_json", record_share)
        monkeypatch.setattr(LessonVoice, "consult", record_call)

        async def seed_rewound_work():
            runner = state.job_service.job_runner
            started = asyncio.Event()

            async def hold_job(_):
                started.set()
                await asyncio.Future()

            monkeypatch.setattr(runner, "work", hold_job)
            thread = SideThread(
                id=f"side_{segment}", anchor=SideAnchor(entry_id=segment)
            )
            await service.side_chats_store.append(
                session_id,
                thread,
                SideExchange(id="old", role="user", text="Old question"),
            )
            call_id = "verstehen-side:old:read"
            job = await runner.jobs_store.create(
                session_id, "research", call_id, {"question": "Old question"}
            )
            runner.start(job.id)
            await asyncio.wait_for(started.wait(), 3)
            return RemovedContent(
                side_exchanges=[f"{thread.id}:old"], jobs=[job.id], job_calls=[call_id]
            )

        async def receive_rewind(removed):
            rewind_service = state.rewind_service
            await rewind_service.rewinds_store.apply("incoming", session_id, removed)
            rewind_service.forget(session_id, removed)
            runner = state.job_service.job_runner
            job_id = removed.jobs[0]
            job_task = runner.live[job_id]
            await runner.reconcile(check_sources=True)
            await asyncio.wait_for(job_task, 3)
            assert await runner.jobs_store.get(job_id) is None

        removed = portal.call(seed_rewound_work) if rewind else None
        if removed is None:
            monkeypatch.setattr(service.side_chats_store, "append", append_private)

        with client.websocket_connect(root + "/live", headers=HEADERS) as ws:
            try:
                ws.send_json({**OFFER, "segmentId": segment})
                assert ws.receive_json()["type"] == "answer"
                assert admitting.wait(3)
                if removed is not None:
                    revision = calls[0].lesson.revision
                    portal.call(receive_rewind, removed)
                    assert service.live_revisions[session_id] == revision + 1
                else:
                    ws.send_json(
                        {"type": "share", "segmentId": segment, "shareWithTutor": False}
                    )
                    assert share_received.wait(3)
            finally:
                portal.call(release.set)
            frame = ws.receive_json()
            [admission] = admissions
            if rewind:
                assert isinstance(admission, SideChatRefused)
                assert admission.reason == {"error": LIVE_REWOUND}
                assert frame == {"type": "error", "message": LIVE_REWOUND}
                assert fake_codex.requests("thread/realtime/appendSpeech") == []
                [thread] = client.get(root + "/side-chats").json()["threads"]
                assert thread["messages"] == []
            else:
                assert frame["type"] == "transcript"
                [thread] = client.get(root + "/side-chats").json()["threads"]
                assert thread["share_with_tutor"] is False
                assert "Live hint please" in thread["messages"][0]["text"]
                assert client.post(
                    root + "/input", json={"type": "text", "text": "Continue"}
                ).is_success
                assert "[DONE]" in client.get(root + "/stream").text
                entries = client.get(root).json()["entries"]
                assert all(
                    entry.get("marker_type") != "side-question" for entry in entries
                )
                ws.send_json({"type": "stop"})
                assert ws.receive_json() == {"type": "closed"}
