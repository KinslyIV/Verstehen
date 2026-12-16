import asyncio
from pathlib import Path

from pydantic_ai.models.function import FunctionModel

from backend.tests.session.test_turns import completed, turn_service_context
from backend.tests.teaching.test_practice import (
    CONCLUDE,
    PROBLEM,
    practice_session,
    run_turn,
    text_input,
)
from backend.tests.teaching.test_questions import (
    INVALID,
    PROBE,
    answer_input,
    dismissal,
)
from verstehen.providers.fake import FakeAccountAdapter
from verstehen.session.projection import INTERRUPTED_TEXT
from verstehen.session.turns import TurnInput, TurnState
from verstehen.store.entries import AssistantEntry, Entry, TextPart
from verstehen.teaching.practice.state import active_problem_of
from verstehen.teaching.questions.inputs import DismissInput


def call(name: str, args: dict, call_id: str = "call-1") -> dict:
    return {"id": call_id, "name": name, "args": args}


def last_text(entries: list[Entry]) -> str:
    reply = entries[-1]
    assert isinstance(reply, AssistantEntry) and isinstance(reply.parts[-1], TextPart)
    return reply.parts[-1].text


def sent_text(request: dict) -> str:
    return str(request["items"])


def test_a_question_answer_and_follow_up_stay_on_one_thread(tmp_path: Path, fake_codex):
    fake_codex.script(
        {"thinking": ["Hm"], "calls": [call("probe", PROBE)]},
        {"text": "Right."},
        {"text": "Sure."},
    )

    async def scenario():
        async with (
            fake_codex.model() as model,
            turn_service_context(tmp_path, model) as (service, session_id),
        ):
            await run_turn(service, session_id, text_input("Teach me"))
            await asyncio.sleep(0.3)
            assert len(fake_codex.model_requests()) == 1
            assert list(model.pool.conversations) == [session_id]
            await run_turn(service, session_id, answer_input("call-1"))
            await run_turn(service, session_id, text_input("And then?"))
            entries = await service.entries_store.list(session_id)
            replies = [entry for entry in entries if isinstance(entry, AssistantEntry)]
            assert [reply.stop_reason for reply in replies] == ["stop"] * 3
            assert last_text(entries) == "Sure."

    asyncio.run(scenario())
    assert len(fake_codex.requests("thread/start")) == 1
    last = sent_text(fake_codex.model_requests()[-1])
    assert "Mercury" in last and "Continue." not in last


def test_a_retried_question_continues_the_turn_beside_a_posed_one(
    tmp_path: Path, fake_codex
):
    fake_codex.script(
        {"calls": [call("probe", INVALID, "bad"), call("probe", PROBE, "good")]},
        {"text": "Pick one."},
        {"text": "Right."},
    )

    async def scenario():
        async with (
            fake_codex.model() as model,
            turn_service_context(tmp_path, model) as (service, session_id),
        ):
            await run_turn(service, session_id, text_input("Teach me"))
            await run_turn(service, session_id, text_input("Next"))

    asyncio.run(scenario())
    answers = [line["reply"]["result"] for line in fake_codex.logged("client_reply")]
    assert [answer["success"] for answer in answers] == [False, True]
    assert INTERRUPTED_TEXT in sent_text(fake_codex.model_requests()[-1])
    assert len(fake_codex.requests("thread/start")) == 2


def test_file_tools_and_the_next_message_stay_on_one_thread(tmp_path: Path, fake_codex):
    fake_codex.script(
        {"text": "Looking.", "calls": [call("ls", {"path": "."})]}, {"text": "Done."}
    )

    async def scenario():
        async with (
            fake_codex.model() as model,
            turn_service_context(tmp_path, model) as (service, session_id),
        ):
            await run_turn(service, session_id, text_input("Look"))
            await run_turn(service, session_id, text_input("Thanks"))

    asyncio.run(scenario())
    assert len(fake_codex.model_requests()) == 3
    assert len(fake_codex.requests("thread/start")) == 1


def test_dismissing_a_question_sends_its_outcome_to_codex(tmp_path: Path, fake_codex):
    fake_codex.script({"calls": [call("probe", PROBE)]}, {"text": "Fine."})

    async def scenario():
        async with (
            fake_codex.model() as model,
            turn_service_context(tmp_path, model) as (service, session_id),
        ):
            await run_turn(service, session_id, text_input("Teach me"))
            assert await service.dismiss(session_id, dismissal("call-1")) is False
            await run_turn(service, session_id, text_input("Something else"))

    asyncio.run(scenario())
    assert len(fake_codex.model_requests()) == 2
    assert "Something else" in sent_text(fake_codex.model_requests()[-1])


def test_a_practice_problem_is_posed_solved_and_concluded(tmp_path: Path, fake_codex):
    fake_codex.script(
        {"calls": [call("problem", PROBLEM, "p1")]},
        {"calls": [call("conclude", CONCLUDE, "c1")]},
        {"text": "Well done."},
    )

    async def scenario():
        async with (
            fake_codex.model() as model,
            turn_service_context(tmp_path, model) as (service, _),
        ):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            thinking = TurnInput(type="thinking", problem_call_id="p1", text="2x")
            await run_turn(service, session_id, thinking)
            entries = await service.entries_store.list(session_id)
            assert active_problem_of(entries) is None
            assert last_text(entries) == "Well done."
            await run_turn(service, session_id, text_input("More"))

    asyncio.run(scenario())
    assert len(fake_codex.requests("thread/start")) == 1
    assert "2x" in sent_text(fake_codex.model_requests()[1])


def test_a_dismissed_practice_problem_shows_codex_its_synthetic_conclusion(
    tmp_path: Path, fake_codex
):
    fake_codex.script({"calls": [call("problem", PROBLEM, "p1")]}, {"text": "Next."})

    async def scenario():
        async with (
            fake_codex.model() as model,
            turn_service_context(tmp_path, model) as (service, _),
        ):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            assert (
                await service.dismiss(session_id, DismissInput(problem_call_id="p1"))
                is False
            )
            await run_turn(service, session_id, text_input("Another one"))

    asyncio.run(scenario())
    request = fake_codex.model_requests()[-1]
    called = [item["name"] for item in request["items"] if "arguments" in item]
    assert called == ["problem", "conclude"]
    assert len(fake_codex.requests("thread/start")) == 2


def test_a_turn_on_another_model_is_replayed_to_codex(tmp_path: Path, fake_codex):
    fake_codex.script({"text": "From Codex."}, {"text": "Back on Codex."})

    async def other(messages, info):
        yield "From elsewhere."

    async def scenario():
        async with (
            fake_codex.model() as model,
            turn_service_context(tmp_path, model) as (service, session_id),
        ):
            adapter = service.resolver_service.accounts_service.adapters[0]
            assert isinstance(adapter, FakeAccountAdapter)
            models = adapter.models_by_id
            await run_turn(service, session_id, text_input("One"))
            models["fake"] = FunctionModel(stream_function=other)
            await run_turn(service, session_id, text_input("Two"))
            models["fake"] = model
            await run_turn(service, session_id, text_input("Three"))

    asyncio.run(scenario())
    assert len(fake_codex.requests("thread/start")) == 2
    last = sent_text(fake_codex.model_requests()[-1])
    for text in ("One", "From Codex.", "Two", "From elsewhere.", "Three"):
        assert last.count(text) == 1


def test_two_lessons_on_codex_stay_apart(tmp_path: Path, fake_codex):
    fake_codex.script(
        {"when": "alpha", "text": "About alpha", "delay": 0.1},
        {"when": "beta", "text": "About beta"},
    )

    async def scenario():
        async with (
            fake_codex.model() as model,
            turn_service_context(tmp_path, model) as (service, first),
        ):
            second = (await service.sessions_store.create("Second")).id
            await asyncio.gather(
                run_turn(service, first, text_input("alpha")),
                run_turn(service, second, text_input("beta")),
            )
            for session_id, reply in ((first, "About alpha"), (second, "About beta")):
                entries = await service.entries_store.list(session_id)
                assert last_text(entries) == reply

    asyncio.run(scenario())


def test_stopping_a_turn_interrupts_codex_and_the_next_turn_works(
    tmp_path: Path, fake_codex
):
    fake_codex.script({"hang": True}, {"text": "Here."})

    async def scenario():
        async with (
            fake_codex.model() as model,
            turn_service_context(tmp_path, model) as (service, session_id),
        ):
            started = await service.start(session_id, text_input("Teach me"))
            assert isinstance(started, TurnState) and started.run is not None
            async with asyncio.timeout(5):
                while not fake_codex.model_requests():
                    await asyncio.sleep(0.01)
            started.run.abort()
            await completed(started.run)
            assert not model.pool.conversations
            await run_turn(service, session_id, text_input("Again"))
            entries = await service.entries_store.list(session_id)
            assert last_text(entries) == "Here."

    asyncio.run(scenario())
    assert len(fake_codex.requests("turn/interrupt")) == 1
