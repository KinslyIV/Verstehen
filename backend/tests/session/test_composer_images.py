import asyncio
import os
from io import BytesIO
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from PIL import Image
from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.tests.session.test_sessions_api import client_for
from backend.tests.session.test_turns import completed, turn_service_context
from backend.tests.sidechat.test_side_chat import ask_input, side_context
from verstehen.providers.fake import FakeAccountAdapter
from verstehen.providers.resolve import NO_IMAGES_ERROR
from verstehen.session.projection import to_llm_messages, tool_returns, user_message
from verstehen.session.results import Refused
from verstehen.session.runtime import SessionRuntime, TurnRun
from verstehen.session.turns import TurnInput, TurnService, TurnState
from verstehen.session.upload_pins import UPLOAD_PIN_SECONDS, UploadPins
from verstehen.sidechat.service import SideChatRefused
from verstehen.store.entries import (
    Entry,
    MarkerEntry,
    ToolResultEntry,
    UserEntry,
    UserImage,
)
from verstehen.store.settings import Settings
from verstehen.teaching.files.read import save_attachment

NO_RUNTIME = cast(SessionRuntime, None)
NOTE = "[Attached image omitted: current model does not support images.]"


async def idle(messages: list[ModelMessage], info: AgentInfo):
    yield "ok"


def fake_adapter(service: TurnService) -> FakeAccountAdapter:
    adapter = service.resolver_service.accounts_service.adapters[0]
    assert isinstance(adapter, FakeAccountAdapter)
    return adapter


def stored_image(data_dir: Path, color: str = "red") -> UserImage:
    buffer = BytesIO()
    Image.new("RGB", (8, 6), color).save(buffer, format="PNG")
    attachment = save_attachment(buffer.getvalue(), "png", data_dir)
    return UserImage(sha256=attachment.sha256, extension="png", width=8, height=6)


def parts_of(message: ModelMessage) -> list:
    assert isinstance(message, ModelRequest)
    part = message.parts[0]
    assert isinstance(part, UserPromptPart)
    return [part.content] if isinstance(part.content, str) else list(part.content)


def test_the_model_sees_the_text_then_each_attached_image_as_bytes(tmp_path: Path):
    first, second = stored_image(tmp_path, "red"), stored_image(tmp_path, "blue")
    entry = UserEntry(text="What is this?", images=[first, second])
    parts = parts_of(user_message(entry, tmp_path))
    assert parts[0] == "What is this?"
    assert [type(part) for part in parts[1:]] == [BinaryContent, BinaryContent]
    assert all(part.media_type == "image/png" for part in parts[1:])


def test_an_image_only_message_projects_just_its_images(tmp_path: Path):
    entry = UserEntry(text="", images=[stored_image(tmp_path)])
    (part,) = parts_of(user_message(entry, tmp_path))
    assert isinstance(part, BinaryContent)


def test_a_text_only_model_gets_a_note_in_place_of_the_image_bytes(tmp_path: Path):
    entry = UserEntry(text="Look", images=[stored_image(tmp_path)])
    assert parts_of(user_message(entry, tmp_path, accepts_images=False)) == [
        f"{NOTE}\n\nLook"
    ]
    image_only = UserEntry(
        text="", images=[stored_image(tmp_path), stored_image(tmp_path, "blue")]
    )
    assert parts_of(user_message(image_only, tmp_path, accepts_images=False)) == [
        "[2 attached images omitted: current model does not support images.]"
    ]


def test_a_missing_image_file_is_named_instead_of_dropped_silently(tmp_path: Path):
    gone = UserImage(sha256="a" * 64, extension="png", width=1, height=1)
    entry = UserEntry(text="Look", images=[gone, stored_image(tmp_path)])
    parts = parts_of(user_message(entry, tmp_path))
    assert parts[0] == "[Attached image omitted: file not found.]\n\nLook"
    assert isinstance(parts[1], BinaryContent) and len(parts) == 2


def test_history_omits_user_images_when_the_model_changes_to_text_only(tmp_path: Path):
    entries = [UserEntry(text="Look", images=[stored_image(tmp_path)])]
    with_images = to_llm_messages(entries, data_dir=tmp_path)
    without = to_llm_messages(entries, data_dir=tmp_path, accepts_images=False)
    assert any(isinstance(part, BinaryContent) for part in parts_of(with_images[0]))
    assert parts_of(without[0]) == [f"{NOTE}\n\nLook"]


def read_returns(data_dir: Path, accepts_images: bool) -> ToolReturnPart:
    image = stored_image(data_dir)
    response = ModelResponse(parts=[ToolCallPart("read", {}, "call")])
    result = ToolResultEntry(
        tool_call_id="call",
        tool_name="read",
        text="Read image file [image/png]",
        details={"image": image.model_dump(mode="json")},
    )
    (returned,) = tool_returns(
        response, [result], data_dir, accepts_images=accepts_images
    )
    return returned


def test_read_image_attachments_are_omitted_for_a_text_only_model(tmp_path: Path):
    sent = read_returns(tmp_path, True)
    assert isinstance(sent.content, list)
    assert isinstance(sent.content[1], BinaryContent)
    omitted = read_returns(tmp_path, False)
    assert omitted.content == f"Read image file [image/png]\n{NOTE}"


def test_a_marker_is_still_plain_text_and_ignores_images(tmp_path: Path):
    marker = MarkerEntry(marker_type="side-question", content="note")
    assert parts_of(user_message(marker, tmp_path, accepts_images=False)) == ["note"]


def test_text_input_needs_text_or_images_and_keeps_the_images(tmp_path: Path):
    image = stored_image(tmp_path)
    for text in (None, "", "  "):
        state = TurnState("s", TurnInput(type="text", text=text), NO_RUNTIME)
        with pytest.raises(ValueError, match="non-empty text or images"):
            TurnService.input_appends(state)
    state = TurnState("s", TurnInput(type="text", images=[image]), NO_RUNTIME)
    (entry,) = TurnService.input_appends(state)
    assert isinstance(entry, UserEntry)
    assert (entry.text, entry.images) == ("", [image])
    other = TurnState("s", TurnInput(type="continue", images=[image]), NO_RUNTIME)
    with pytest.raises(
        ValueError, match="images are only accepted on text and thinking input"
    ):
        TurnService.input_appends(other)


def test_input_saves_images_and_an_image_only_session_stays_untitled(tmp_path: Path):
    image = stored_image(tmp_path)
    with client_for(
        tmp_path, [{"role": "teacher", "text": "Seen", "title": "Title"}]
    ) as client:
        session_id = client.post("/api/sessions", json={}).json()["id"]
        root = f"/api/sessions/{session_id}"
        response = client.post(
            root + "/input",
            json={
                "type": "text",
                "text": "",
                "images": [image.model_dump(mode="json")],
            },
        )
        assert response.status_code == 200
        assert "[DONE]" in client.get(root + "/stream").text
        detail = client.get(root).json()
        user = next(entry for entry in detail["entries"] if entry["kind"] == "user")
        assert user["text"] == "" and user["images"] == [image.model_dump(mode="json")]
        assert detail["title"] == "Untitled session"


def test_input_refuses_missing_files_and_more_than_five_images(tmp_path: Path):
    image = stored_image(tmp_path).model_dump(mode="json")
    missing = {**image, "sha256": "b" * 64}
    with client_for(tmp_path) as client:
        session_id = client.post("/api/sessions", json={}).json()["id"]
        url = f"/api/sessions/{session_id}/input"
        gone = client.post(url, json={"type": "text", "images": [missing]})
        assert gone.status_code == 400
        assert gone.json() == {"error": "An attached image was not found"}
        many = client.post(url, json={"type": "text", "images": [image] * 6})
        assert many.status_code == 400
        empty = client.post(url, json={"type": "text", "text": " "})
        assert empty.status_code == 400
        steer = client.post(
            f"/api/sessions/{session_id}/steer",
            json={"id": "s1", "text": "", "images": [image] * 6},
        )
        assert steer.status_code == 400
        assert client.get(f"/api/sessions/{session_id}").json()["entries"] == []


def test_text_only_models_refuse_images_on_input_and_save_nothing(tmp_path: Path):
    image = stored_image(tmp_path).model_dump(mode="json")
    with client_for(tmp_path, [{"role": "teacher", "text": "Hi"}]) as client:
        models = {"strong": {"account": "fake", "model": "fake-title"}}
        assert client.put("/api/settings", json={"models": models}).status_code == 200
        session_id = client.post("/api/sessions", json={}).json()["id"]
        refused = client.post(
            f"/api/sessions/{session_id}/input",
            json={"type": "text", "text": "Look", "images": [image]},
        )
        assert refused.status_code == 400
        assert refused.json() == {"error": NO_IMAGES_ERROR}
        assert client.get(f"/api/sessions/{session_id}").json()["entries"] == []


def test_the_title_starts_for_a_text_opening_but_not_an_image_only_one(
    tmp_path: Path,
):
    async def scenario():
        async def stream(messages: list[ModelMessage], info: AgentInfo):
            yield "ok"

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (
            service,
            session_id,
        ):
            started: list[str] = []

            def start(session_id: str, first_message: UserEntry) -> None:
                started.append(first_message.text)

            service.title_service.start = start  # type: ignore[method-assign]
            image = stored_image(tmp_path)
            first = await service.start(
                session_id, TurnInput(type="text", images=[image])
            )
            assert isinstance(first, TurnState) and first.run is not None
            await completed(first.run)
            assert started == []
            second_session = (await service.sessions_store.create("Two")).id
            second = await service.start(
                second_session, TurnInput(type="text", text="Hello", images=[image])
            )
            assert isinstance(second, TurnState) and second.run is not None
            await completed(second.run)
            assert started == ["Hello"]

    asyncio.run(scenario())


def live_run(service: TurnService, session_id: str, accepts_images: bool) -> TurnRun:
    runtime = service.runtimes.get(session_id)
    runtime.run = TurnRun()
    runtime.run.accepts_images = accepts_images
    return runtime.run


def test_steer_accepts_image_only_text_and_stores_the_images(tmp_path: Path):
    async def scenario():
        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=idle)
        ) as (
            service,
            session_id,
        ):
            live_run(service, session_id, True)
            image = stored_image(tmp_path)
            steers = service.delivery_service
            assert await steers.steer(session_id, "s1", "", None, [image]) is None
            (update,) = service.runtimes.get(session_id).delivery.updates
            assert isinstance(update.entry, UserEntry)
            assert update.entry.images == [image] and update.entry.text == ""
            nothing = await steers.steer(session_id, "s2", "  ", None, [])
            assert isinstance(nothing, Refused) and nothing.status == 400

    asyncio.run(scenario())


def test_steer_refuses_missing_files_and_a_live_text_only_model(tmp_path: Path):
    async def scenario():
        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=idle)
        ) as (
            service,
            session_id,
        ):
            run = live_run(service, session_id, False)
            image = stored_image(tmp_path)
            steers = service.delivery_service
            refused = await steers.steer(session_id, "s1", "hi", None, [image])
            assert isinstance(refused, Refused) and refused.status == 400
            assert refused.reason == {"error": NO_IMAGES_ERROR}
            run.accepts_images = True
            gone = UserImage(sha256="c" * 64, extension="png", width=1, height=1)
            missing = await steers.steer(session_id, "s2", "hi", None, [gone])
            assert isinstance(missing, Refused) and missing.status == 400
            assert service.runtimes.get(session_id).delivery.updates == []

    asyncio.run(scenario())


def test_a_steer_with_images_reaches_the_model_as_bytes_or_as_a_note(tmp_path: Path):
    async def scenario(accepts_images: bool) -> list:
        seen: list[ModelMessage] = []

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            seen.extend(messages)
            yield "ok"

        directory = tmp_path / ("vision" if accepts_images else "text")
        directory.mkdir()
        async with turn_service_context(
            directory, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            if not accepts_images:
                adapter = fake_adapter(service)
                adapter.models_by_id["fake-title"] = adapter.models_by_id["fake"]
                await service.settings_store.write(
                    Settings.model_validate(
                        {
                            "models": {
                                "strong": {"account": "fake", "model": "fake-title"}
                            }
                        }
                    )
                )
            image = stored_image(directory)
            steer = UserEntry(entry_id="s1", text="See", images=[image])
            service.runtimes.get(session_id).delivery.add("composer_steer", steer)
            started = await service.start(session_id, TurnInput(type="text", text="Go"))
            assert isinstance(started, TurnState) and started.run is not None
            await completed(started.run)
        return [
            part
            for message in seen
            if isinstance(message, ModelRequest)
            for part in message.parts
            if isinstance(part, UserPromptPart) and "See" in str(part.content)
        ]

    (sent,) = asyncio.run(scenario(True))
    assert isinstance(sent.content, list)
    assert any(isinstance(item, BinaryContent) for item in sent.content)
    (omitted,) = asyncio.run(scenario(False))
    assert omitted.content == f"{NOTE}\n\nSee"


def test_an_image_that_vanishes_before_the_save_refuses_and_saves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=idle)
        ) as (
            service,
            session_id,
        ):
            image = stored_image(tmp_path)
            checks = iter([True, False])
            held: list[bool] = []

            def vanishing(images, data_dir):
                held.append(service.images_lock.locked())
                return next(checks)

            monkeypatch.setattr("verstehen.session.turns.image_blobs_exist", vanishing)
            refused = await service.start(
                session_id, TurnInput(type="text", text="Look", images=[image])
            )
            assert isinstance(refused, Refused) and refused.status == 400
            assert refused.reason == {"error": "An attached image was not found"}
            assert held == [True, True]
            assert await service.entries_store.list(session_id) == []
            assert service.runtimes.get(session_id).run is None
            assert not service.images_lock.locked()

    asyncio.run(scenario())


def test_a_send_waiting_for_the_prompt_lock_leaves_the_images_lock_to_sync(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=idle)
        ) as (
            service,
            session_id,
        ):
            image = stored_image(tmp_path)
            side_note = MarkerEntry(marker_type="side-question", content="note")

            async def one_pending_side_update(entries, state, threads=None):
                return [side_note]

            async def without_compaction(
                state: TurnState, appends: list[Entry]
            ) -> None:
                pass

            monkeypatch.setattr(service, "side_updates", one_pending_side_update)
            monkeypatch.setattr(service, "compaction_gate", without_compaction)
            async with service.prompt_edit_lock:
                sending = asyncio.create_task(
                    service.start(
                        session_id,
                        TurnInput(type="text", text="Look", images=[image]),
                    )
                )
                await asyncio.sleep(0.05)
                assert not sending.done()
                async with asyncio.timeout(2):
                    async with service.images_lock:
                        pass
            started = await asyncio.wait_for(sending, 5)
            assert isinstance(started, TurnState) and started.run is not None
            await completed(started.run)

    asyncio.run(scenario())


def test_a_steer_checks_its_images_while_holding_the_images_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=idle)
        ) as (
            service,
            session_id,
        ):
            live_run(service, session_id, True)
            held: list[bool] = []

            def gone(images, data_dir):
                held.append(service.images_lock.locked())
                return False

            monkeypatch.setattr("verstehen.session.delivery.image_blobs_exist", gone)
            refused = await service.delivery_service.steer(
                session_id, "s1", "hi", None, [stored_image(tmp_path)]
            )
            assert isinstance(refused, Refused) and refused.status == 400
            assert held == [True]
            assert service.runtimes.get(session_id).delivery.updates == []

    asyncio.run(scenario())


def test_a_steer_is_refused_when_the_turn_finishes_while_it_waits_for_the_images_lock(
    tmp_path: Path,
):
    async def scenario():
        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=idle)
        ) as (
            service,
            session_id,
        ):
            run = live_run(service, session_id, True)
            image = stored_image(tmp_path)
            async with service.images_lock:
                steering = asyncio.create_task(
                    service.delivery_service.steer(
                        session_id, "s1", "hi", None, [image]
                    )
                )
                await asyncio.sleep(0.05)
                assert not steering.done()
                run.finishing = True
            refused = await asyncio.wait_for(steering, 5)
            assert isinstance(refused, Refused) and refused.status == 409
            assert service.runtimes.get(session_id).delivery.updates == []

    asyncio.run(scenario())


def test_deleting_a_session_keeps_an_image_a_live_steer_in_another_session_holds(
    tmp_path: Path,
):
    image = stored_image(tmp_path)
    blob = tmp_path / "images" / f"{image.sha256}.png"
    with client_for(tmp_path) as client:
        deleted_id = client.post("/api/sessions", json={}).json()["id"]
        live_id = client.post("/api/sessions", json={}).json()["id"]
        state = cast(FastAPI, client.app).state
        assert client.portal is not None
        steer = UserEntry(text="", images=[image])

        async def hold_image_only_in_the_deleted_session() -> None:
            await state.turn_service.entries_store.append(
                deleted_id, [UserEntry(text="", images=[image])]
            )
            state.runtimes.get(live_id).delivery.add("composer_steer", steer)

        client.portal.call(hold_image_only_in_the_deleted_session)
        assert client.delete(f"/api/sessions/{deleted_id}").status_code == 200
        assert blob.is_file()

        async def save_the_steer() -> None:
            runtime = state.runtimes.get(live_id)
            run = runtime.run = TurnRun()
            turn = TurnState(live_id, TurnInput(type="text"), runtime, run=run)
            run.finishing = True
            await state.turn_service.settle(turn, [steer])

        client.portal.call(save_the_steer)
        saved = client.get(f"/api/sessions/{live_id}").json()["entries"]
        assert [entry["images"] for entry in saved] == [[image.model_dump(mode="json")]]
        assert state.runtimes.get(live_id).delivery.updates == []
        assert blob.is_file()
        assert client.delete(f"/api/sessions/{live_id}").status_code == 200
        assert not blob.exists()


def test_the_session_reports_whether_the_live_run_accepts_images(tmp_path: Path):
    with client_for(tmp_path, [{"role": "teacher", "text": "Hi"}]) as client:
        session_id = client.post("/api/sessions", json={}).json()["id"]
        state = cast(FastAPI, client.app).state
        assert (
            client.get(f"/api/sessions/{session_id}").json()["running_accepts_images"]
            is None
        )

        run = state.runtimes.get(session_id).run = TurnRun()
        run.accepts_images = False
        picked = client.patch(
            f"/api/sessions/{session_id}",
            json={"model": {"account": "fake", "model": "fake"}},
        )

        assert picked.status_code == 200
        detail = client.get(f"/api/sessions/{session_id}").json()
        assert detail["turn_in_flight"] is True
        assert detail["running_accepts_images"] is False
        state.runtimes.get(session_id).run = None
        assert (
            client.get(f"/api/sessions/{session_id}").json()["running_accepts_images"]
            is None
        )


def test_a_side_chat_image_that_vanishes_before_the_save_leaves_no_exchange(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        async with side_context(tmp_path, FunctionModel(stream_function=idle)) as (
            service,
            _,
            session_id,
            _,
        ):
            checks = iter([True, False])
            held: list[bool] = []

            def vanishing(images, data_dir):
                held.append(service.images_lock.locked())
                return next(checks)

            monkeypatch.setattr(
                "verstehen.sidechat.service.image_blobs_exist", vanishing
            )
            refused = await service.ask(
                session_id, ask_input(images=[stored_image(tmp_path)])
            )
            assert isinstance(refused, SideChatRefused) and refused.status == 400
            assert refused.reason == {"error": "An attached image was not found"}
            assert held == [False, True]
            assert await service.side_chats_store.list(session_id) == []

    asyncio.run(scenario())


def test_incoming_image_tokens_are_part_of_the_compaction_cargo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=idle)
        ) as (
            service,
            session_id,
        ):
            cargos: list[list] = []
            original = service.compaction_service.ensure_compacted

            async def ensure(session_id, role, resolved, cargo, omitted, transcript):
                cargos.append(cargo)
                await original(session_id, role, resolved, cargo, omitted, transcript)

            monkeypatch.setattr(service.compaction_service, "ensure_compacted", ensure)
            images = [stored_image(tmp_path, color) for color in ("red", "blue")]
            result = await service.start(
                session_id, TurnInput(type="text", text="Look", images=images)
            )
            assert isinstance(result, TurnState) and result.run is not None
            await completed(result.run)
            (cargo,) = cargos
            (pending,) = cargo
            assert isinstance(pending, UserEntry) and pending.images == images

    asyncio.run(scenario())


def test_a_whitespace_only_title_becomes_untitled_session(tmp_path: Path):
    with client_for(tmp_path) as client:
        created = client.post("/api/sessions", json={"title": "   "})
        assert created.status_code == 200
        detail = client.get(f"/api/sessions/{created.json()['id']}").json()
        assert detail["title"] == "Untitled session"


def test_deleting_a_session_keeps_an_old_image_uploaded_again_for_a_draft(
    tmp_path: Path,
):
    buffer = BytesIO()
    Image.new("RGB", (8, 6), "green").save(buffer, format="PNG")
    with client_for(tmp_path) as client:
        deleted_id = client.post("/api/sessions", json={}).json()["id"]
        data = buffer.getvalue()
        state = cast(FastAPI, client.app).state
        now = 0.0
        state.upload_pins.clock = lambda: now
        uploaded = client.post("/api/images", content=data).json()
        image = UserImage.model_validate(uploaded)
        blob = tmp_path / "images" / f"{image.sha256}.{image.extension}"
        assert client.portal is not None
        client.portal.call(
            state.turn_service.entries_store.append,
            deleted_id,
            [UserEntry(text="", images=[image])],
        )

        now += UPLOAD_PIN_SECONDS
        assert client.portal.call(state.upload_pins.live_hashes) == set()
        os.utime(blob, (1, 1))
        assert client.post("/api/images", content=data).json() == uploaded
        assert list(blob.parent.iterdir()) == [blob]
        os.utime(blob, (1, 1))
        assert client.delete(f"/api/sessions/{deleted_id}").status_code == 200
        assert blob.is_file()


def test_reupload_renews_a_pin_for_its_full_window():
    now = 1000.0
    pins = UploadPins(lambda: now)
    pins.pin("a" * 64)
    assert pins.live_hashes() == {"a" * 64}
    now += UPLOAD_PIN_SECONDS - 1
    pins.pin("a" * 64)
    now += UPLOAD_PIN_SECONDS - 1
    assert pins.live_hashes() == {"a" * 64}
    now += 1
    assert pins.live_hashes() == set()
