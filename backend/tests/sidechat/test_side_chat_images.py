import asyncio
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.tests.session.test_composer_images import (
    NOTE,
    fake_adapter,
    idle,
    stored_image,
)
from backend.tests.session.test_sessions_api import client_for
from backend.tests.sidechat.test_side_chat import ask_input, finish, prose, side_context
from verstehen.api.side_chats import ASK_SCHEMA
from verstehen.providers.resolve import NO_IMAGES_ERROR
from verstehen.session.projection import to_llm_messages
from verstehen.sidechat.delivery import side_conversation_entries
from verstehen.sidechat.helper import side_model_message
from verstehen.sidechat.inputs import SideChatInputError, parse_side_ask_input
from verstehen.sidechat.lesson import side_chat_lesson_document
from verstehen.sidechat.service import SIZE_ERROR, SideChatRefused, request_tokens
from verstehen.sidechat.turns import (
    SideModelTurn,
    side_chat_lesson_instructions,
    side_chat_model_turns,
)
from verstehen.store.entries import UserEntry, UserImage
from verstehen.store.settings import Settings
from verstehen.store.side_chats import SideAnchor, SideExchange, SideThread
from verstehen.teaching.compaction import (
    COMPACTION_RESERVE_TOKENS,
    IMAGE_TOKEN_ESTIMATE,
)

ANCHOR = {"anchor": {"entry_id": "first"}}


def side_thread(*messages: SideExchange) -> SideThread:
    anchor = SideAnchor(entry_id="first", block_text="passage")
    return SideThread(id="side_first", anchor=anchor, messages=list(messages))


def test_input_accepts_an_image_only_question_and_validates_the_images():
    image = UserImage(sha256="a" * 64, extension="png", width=2, height=2)
    raw = {**ANCHOR, "text": " ", "images": [image.model_dump()]}
    parsed = parse_side_ask_input(raw)
    assert (parsed.text, parsed.images) == ("", [image])
    for images, message in (
        ("x", "images must be an array of objects"),
        ([image.model_dump()] * 6, "at most 5 images per question"),
        ([{"sha256": "bad"}], "images contains an invalid image"),
        ([], "text must be a non-empty string"),
    ):
        with pytest.raises(SideChatInputError, match=message):
            parse_side_ask_input({**ANCHOR, "text": " ", "images": images})


def test_model_turns_carry_images_or_name_them_for_a_text_only_model():
    image = UserImage(sha256="a" * 64, extension="png", width=2, height=2)
    thread = side_thread(
        SideExchange(role="user", text="", images=[image]),
        SideExchange(role="assistant", text="A cat"),
        SideExchange(role="user", text="And now?", images=[image, image]),
    )
    sent = side_chat_model_turns(thread)
    assert sent[0].text.endswith("Side question: [Attached image]")
    assert [len(turn.images) for turn in sent] == [1, 0, 2]
    assert sent[2].text == "Side question: And now?"
    omitted = side_chat_model_turns(thread, accepts_images=False)
    assert [len(turn.images) for turn in omitted] == [0, 0, 0]
    assert NOTE in omitted[0].text
    assert "[2 attached images omitted: current model" in omitted[2].text


def test_helper_messages_hold_image_bytes_and_name_missing_files(tmp_path: Path):
    image = stored_image(tmp_path)
    gone = UserImage(sha256="d" * 64, extension="png", width=1, height=1)
    sent = side_model_message(SideModelTurn("user", "Q", [image]), tmp_path)
    assert isinstance(sent, ModelRequest)
    sent_part = sent.parts[0]
    assert isinstance(sent_part, UserPromptPart)
    assert isinstance(sent_part.content, list)
    bytes_part = sent_part.content[1]
    assert isinstance(bytes_part, BinaryContent)
    message = side_model_message(SideModelTurn("user", "Q", [gone]), tmp_path)
    assert isinstance(message, ModelRequest)
    part = message.parts[0]
    assert isinstance(part, UserPromptPart)
    assert part.content == "[Attached image omitted: file not found.]\n\nQ"


def test_the_helper_receives_the_images_but_the_tutor_marker_only_a_note(
    tmp_path: Path,
):
    async def scenario():
        seen: list[ModelMessage] = []

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            seen.extend(messages)
            yield "A cat."

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            turns,
            session_id,
            _,
        ):
            image = stored_image(tmp_path)
            thread = await service.ask(session_id, ask_input(images=[image]))
            finished = await finish(service, session_id, thread)
            assert [message.images for message in finished.messages] == [[image], []]
            contents = [
                part.content
                for message in seen
                if isinstance(message, ModelRequest)
                for part in message.parts
                if isinstance(part, UserPromptPart)
            ]
            assert any(
                isinstance(content, list)
                and any(isinstance(item, BinaryContent) for item in content)
                for content in contents
            )
            entries = await turns.entries_store.list(session_id)
            markers = side_conversation_entries(entries, [finished])
            assert "Learner:\nWhy?\n[Attached image]" in markers[0].content
            for message in to_llm_messages(markers):
                (part,) = message.parts
                assert isinstance(part, UserPromptPart)
                assert isinstance(part.content, str)

    asyncio.run(scenario())


def test_an_attached_image_is_refused_for_a_text_only_model_or_a_missing_file(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(tmp_path, FunctionModel(stream_function=idle)) as (
            service,
            turns,
            session_id,
            _,
        ):
            gone = UserImage(sha256="e" * 64, extension="png", width=1, height=1)
            missing = await service.ask(session_id, ask_input(images=[gone]))
            assert isinstance(missing, SideChatRefused)
            assert (missing.status, missing.reason) == (
                400,
                {"error": "An attached image was not found"},
            )
            adapter = fake_adapter(turns)
            adapter.models_by_id["fake-title"] = adapter.models_by_id["fake"]
            await turns.settings_store.write(
                Settings.model_validate(
                    {"models": {"strong": {"account": "fake", "model": "fake-title"}}}
                )
            )
            refused = await service.ask(
                session_id, ask_input(images=[stored_image(tmp_path)])
            )
            assert isinstance(refused, SideChatRefused)
            assert (refused.status, refused.reason) == (400, {"error": NO_IMAGES_ERROR})
            assert await service.side_chats_store.list(session_id) == []

    asyncio.run(scenario())


def test_each_image_counts_1200_tokens_against_the_helper_budget(tmp_path: Path):
    plain = SideModelTurn("user", "Why?")
    pictured = SideModelTurn("user", "Why?", [stored_image(tmp_path)] * 2)
    assert request_tokens("", [pictured]) - request_tokens("", [plain]) == (
        2 * IMAGE_TOKEN_ESTIMATE
    )

    async def scenario():
        async with side_context(
            tmp_path / "ask", FunctionModel(stream_function=idle)
        ) as (service, turns, session_id, _):
            entries = await turns.entries_store.list(session_id)
            instructions = await _instructions(service)
            question = SideThread(
                id="side_first",
                anchor=SideAnchor(entry_id="first", block_text="Teacher"),
                messages=[SideExchange(role="user", text="Why?")],
            )
            base = request_tokens(
                side_chat_lesson_instructions(
                    instructions, side_chat_lesson_document(entries)
                ),
                side_chat_model_turns(question),
            )
            resolve = service.resolver_service.resolve

            async def limited(role, session=None):
                resolved = await resolve(role, session)
                resolved.context_limit = COMPACTION_RESERVE_TOKENS + base + 600
                return resolved

            service.resolver_service.resolve = limited
            refused = await service.ask(
                session_id, ask_input(images=[stored_image(tmp_path / "ask")])
            )
            assert isinstance(refused, SideChatRefused)
            assert refused.reason == {"error": SIZE_ERROR}
            await finish(
                service, session_id, await service.ask(session_id, ask_input())
            )

    (tmp_path / "ask").mkdir()
    asyncio.run(scenario())


async def _instructions(service) -> str:
    from verstehen.sidechat.helper import compose_side_chat_instructions

    return await compose_side_chat_instructions(
        service.settings_store, service.data_dir, service.prompt_edit_lock
    )


def test_the_lesson_document_names_learner_images_without_their_bytes():
    entries = [
        prose(),
        UserEntry(
            text="",
            images=[UserImage(sha256="a" * 64, extension="png", width=1, height=1)],
        ),
        UserEntry(
            text="Here",
            images=[UserImage(sha256="a" * 64, extension="png", width=1, height=1)] * 2,
        ),
    ]
    document = side_chat_lesson_document(entries)
    assert "### Learner\n\n[Attached image]" in document
    assert "### Learner\n\n[2 attached images]\n\nHere" in document


def test_the_ask_schema_inlines_every_definition():
    schema = cast(dict[str, Any], ASK_SCHEMA)
    assert "$ref" not in str(schema) and "$defs" not in schema
    assert schema["properties"]["images"]["items"]["title"] == "UserImage"
    assert schema["properties"]["images"]["maxItems"] == 5


def test_the_api_saves_an_image_only_side_question(tmp_path: Path):
    image = stored_image(tmp_path).model_dump(mode="json")
    with client_for(
        tmp_path,
        [
            {"role": "teacher", "text": "Lesson", "title": "Title"},
            {"role": "sideQuestion", "text": "A picture"},
        ],
    ) as client:
        session_id = client.post("/api/sessions", json={}).json()["id"]
        root = f"/api/sessions/{session_id}"
        client.post(root + "/input", json={"type": "text", "text": "Teach"})
        client.get(root + "/stream")
        entry_id = next(
            entry["entry_id"]
            for entry in client.get(root).json()["entries"]
            if entry["kind"] == "assistant"
        )
        response = client.post(
            root + "/side-chats",
            json={"anchor": {"entry_id": entry_id}, "text": "", "images": [image]},
        )
        assert response.status_code == 200
        assert response.json()["messages"][0]["images"] == [image]
        too_many = client.post(
            root + "/side-chats",
            json={"anchor": {"entry_id": entry_id}, "images": [image] * 6},
        )
        assert too_many.status_code == 400
