import asyncio
from pathlib import Path

from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.tests.session.test_composer_images import (
    NOTE,
    fake_adapter,
    parts_of,
    stored_image,
)
from backend.tests.session.test_turns import completed, scripted, turn_service_context
from backend.tests.teaching.test_practice import (
    PROBLEM,
    calls,
    practice_session,
    run_turn,
    scripted_stream,
    text_input,
)
from backend.tests.teaching.test_questions import (
    ANSWER,
    PROBE,
    PROBE_REPLY,
    posed,
    result_parts,
)
from verstehen.providers.resolve import NO_IMAGES_ERROR
from verstehen.session.projection import tool_returns, user_message
from verstehen.session.results import Refused
from verstehen.session.turns import TurnInput, TurnService, TurnState
from verstehen.store.entries import (
    MarkerEntry,
    ToolResultEntry,
    UserImage,
    learner_images,
)
from verstehen.store.settings import Settings
from verstehen.teaching.practice.state import new_thinking_message
from verstehen.teaching.questions.inputs import (
    DismissInput,
    OptionSnapshot,
    dismissed_answer,
)


async def use_text_only_model(service: TurnService) -> None:
    adapter = fake_adapter(service)
    adapter.models_by_id["fake-title"] = adapter.models_by_id["fake"]
    await service.settings_store.write(
        Settings.model_validate(
            {"models": {"strong": {"account": "fake", "model": "fake-title"}}}
        )
    )


def answer_with(images: list[UserImage], call_id: str = "probe-1") -> TurnInput:
    answer = ANSWER.model_copy(update={"images": images})
    return TurnInput(type="answer", tool_call_id=call_id, answer=answer)


def answer_result(images: list[UserImage], **update) -> ToolResultEntry:
    answer = ANSWER.model_copy(update={"images": images, **update})
    return ToolResultEntry(
        tool_call_id="probe-1",
        tool_name="probe",
        text="{}",
        details=answer.model_dump(mode="json", exclude_none=True),
    )


def returned_content(result: ToolResultEntry, data_dir: Path, accepts_images=True):
    response = ModelResponse(parts=[ToolCallPart("probe", {}, "probe-1")])
    (returned,) = tool_returns(
        response, [result], data_dir, accepts_images=accepts_images
    )
    return returned.content


def test_answer_images_follow_the_compact_answer_under_a_label(tmp_path: Path):
    image = stored_image(tmp_path)
    choice = answer_result([image], options=[OptionSnapshot(index=1, label="A")])
    content = returned_content(choice, tmp_path)
    assert isinstance(content, list)
    assert content[:2] == ["{}", "Question thinking images:"]
    assert isinstance(content[2], BinaryContent)
    free = returned_content(answer_result([image], options=[]), tmp_path)
    assert isinstance(free, list) and free[1] == "Answer images:"


def test_answer_images_become_a_note_for_text_only_models_or_missing_files(
    tmp_path: Path,
):
    image = stored_image(tmp_path)
    assert returned_content(answer_result([image]), tmp_path, False) == f"{{}}\n{NOTE}"
    gone = UserImage(sha256="c" * 64, extension="png", width=1, height=1)
    assert (
        returned_content(answer_result([gone]), tmp_path)
        == "{}\n[Attached image omitted: file not found.]"
    )
    assert returned_content(answer_result([]), tmp_path) == "{}"


def test_practice_thinking_images_reach_the_model_after_the_thinking_text(
    tmp_path: Path,
):
    image = stored_image(tmp_path)
    marker = new_thinking_message("p1", "Maybe 2x", images=[image])
    assert learner_images(marker) == [image]
    parts = parts_of(user_message(marker, tmp_path))
    assert parts[0] == "Your thinking:\nMaybe 2x"
    assert isinstance(parts[1], BinaryContent)
    assert parts_of(user_message(marker, tmp_path, accepts_images=False)) == [
        f"{NOTE}\n\nYour thinking:\nMaybe 2x"
    ]
    plain = new_thinking_message("p1", "Maybe 2x")
    assert "images" not in plain.details  # type: ignore[operator]


def test_an_answer_with_images_is_saved_and_the_model_sees_the_bytes(tmp_path: Path):
    async def scenario():
        seen: list[list[ModelMessage]] = []

        async def stream(messages: list, info: AgentInfo):
            seen.append(messages)
            yield posed(PROBE) if len(seen) == 1 else "Nice sketch."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session):
            await completed(await run_text(service, session))
            image = stored_image(tmp_path)
            state = await service.start(session, answer_with([image]))
            assert isinstance(state, TurnState) and state.run is not None
            await completed(state.run)
            entries = await service.entries_store.list(session)
            result = entries[-2]
            assert isinstance(result, ToolResultEntry)
            assert learner_images(result) == [image]
            (returned,) = result_parts(seen[1][-1])
            assert isinstance(returned.content, list)
            assert isinstance(returned.content[-1], BinaryContent)

    asyncio.run(scenario())


async def run_text(service: TurnService, session: str):
    state = await service.start(session, TurnInput(type="text", text="Teach me"))
    assert isinstance(state, TurnState) and state.run is not None
    return state.run


def test_answer_images_are_refused_when_missing_or_unreadable_and_nothing_saves(
    tmp_path: Path,
):
    async def scenario():
        model = scripted(tmp_path, [{"tool_calls": PROBE_REPLY["tool_calls"] * 2}])
        async with turn_service_context(tmp_path, model) as (service, session):
            await completed(await run_text(service, session))
            before = await service.entries_store.list(session)
            gone = UserImage(sha256="d" * 64, extension="png", width=1, height=1)
            missing = await service.start(session, answer_with([gone], "call-1-0"))
            assert missing == Refused(400, {"error": "An attached image was not found"})
            image = stored_image(tmp_path)
            top_level = TurnInput(
                type="answer", tool_call_id="call-1-0", answer=ANSWER, images=[image]
            )
            refused = await service.start(session, top_level)
            assert isinstance(refused, Refused) and refused.status == 400
            await use_text_only_model(service)
            sibling = answer_with([image], "call-1-0")
            assert await service.start(session, sibling) == Refused(
                400, {"error": NO_IMAGES_ERROR}
            )
            assert await service.entries_store.list(session) == before

    asyncio.run(scenario())


def test_a_dismissal_carries_no_images(tmp_path: Path):
    async def scenario():
        model = scripted(tmp_path, [PROBE_REPLY])
        async with turn_service_context(tmp_path, model) as (service, session):
            await completed(await run_text(service, session))
            entries = await service.entries_store.list(session)
            call = next(
                part.tool_call_id
                for part in entries[-1].parts  # type: ignore[union-attr]
                if part.type == "tool_call"
            )
            answer = dismissed_answer("quiz", PROBE["question"]).model_copy(
                update={"images": [stored_image(tmp_path)]}
            )
            refused = await service.dismiss(
                session, DismissInput(tool_call_id=call, answer=answer)
            )
            assert refused == Refused(
                400, {"error": "dismiss input's answer carries no images"}
            )

    asyncio.run(scenario())


def test_image_only_practice_thinking_is_saved_and_reaches_the_model(tmp_path: Path):
    async def scenario():
        model, requests = scripted_stream(calls(("problem", PROBLEM, "p1")), "Okay.")
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            image = stored_image(tmp_path)
            await run_turn(
                service,
                session_id,
                TurnInput(type="thinking", problem_call_id="p1", images=[image]),
            )
            marker = (await service.entries_store.list(session_id))[-2]
            assert isinstance(marker, MarkerEntry)
            assert marker.marker_type == "practice-thinking"
            assert learner_images(marker) == [image]
            last = requests[1][-1]
            assert isinstance(last, ModelRequest)
            part = last.parts[-1]
            assert isinstance(part, UserPromptPart) and isinstance(part.content, list)
            assert isinstance(part.content[-1], BinaryContent)

    asyncio.run(scenario())


def test_practice_thinking_images_are_refused_on_a_text_only_model(tmp_path: Path):
    async def scenario():
        model, _ = scripted_stream(calls(("problem", PROBLEM, "p1")))
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            before = await service.entries_store.list(session_id)
            await use_text_only_model(service)
            thinking = TurnInput(
                type="thinking",
                problem_call_id="p1",
                text="see",
                images=[stored_image(tmp_path)],
            )
            assert await service.start(session_id, thinking) == Refused(
                400, {"error": NO_IMAGES_ERROR}
            )
            assert await service.entries_store.list(session_id) == before

    asyncio.run(scenario())
