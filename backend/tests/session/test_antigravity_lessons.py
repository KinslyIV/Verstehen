import asyncio
import json
from pathlib import Path

import pytest

from backend.tests.session.test_antigravity_turn import (
    PICK,
    conversations_started,
    entries,
    eventually,
    logged,
    running_app,
    say,
)
from backend.tests.teaching.test_questions import (
    INVALID,
    PROBE,
    answer_input,
    dismissal,
)
from verstehen.session.turns import TurnInput, TurnState
from verstehen.store.entries import AssistantEntry, TextPart, ToolCallPart
from verstehen.teaching.practice.schemas import PROBLEM_ACK_TEXT
from verstehen.teaching.questions.pending import question_calls_of
from verstehen.teaching.questions.tools import QUESTION_PLACEHOLDER

QUESTION = "CALL probe " + json.dumps(PROBE)
PROBLEM = {
    "statement": "Differentiate x squared.",
    "mode": "recall",
    "modelSolution": "2x",
    "target": [],
}


async def lesson(app, kind="teach"):
    return (await app.state.session_service.create("Lesson", PICK, kind=kind)).id


async def complete(app, session_id, input):
    result = await app.state.turn_service.start(session_id, input)
    assert isinstance(result, TurnState)
    if result.run:
        assert result.run.task is not None
        await asyncio.wait_for(asyncio.shield(result.run.task), 20)
    return result


def test_a_question_stops_and_its_answer_continues_the_same_process(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            await say(app, session_id, QUESTION + "\nSAY Must not appear")
            saved = await entries(app, session_id)
            assert [entry.kind for entry in saved] == ["user", "assistant"]
            reply = saved[-1]
            assert reply.stop_reason == "stop"
            assert len(reply.parts) == 1 and reply.parts[0].tool_name == "probe"
            assert logged(tmp_path, "hook")[-1]["result"] == {
                "terminationBehavior": "terminate"
            }
            await complete(app, session_id, answer_input("call_1"))
            prompts = logged(tmp_path, "prompt")
            assert len(conversations_started(tmp_path)) == 1
            assert len(prompts) == 2
            assert prompts[-1]["text"].startswith("Result of probe (success):\n")
            assert "Mercury" in prompts[-1]["text"]
            assert "interrupted" not in prompts[-1]["text"]
            assert "Earlier in this conversation" not in prompts[-1]["text"]
            conversation = app.state.antigravity_service.conversations[session_id]
            assert not (
                conversation.agy.directory / "workspace/.agents/turn-ending"
            ).exists()

    asyncio.run(scenario())


@pytest.mark.parametrize("verb", ["PCALL", "SCALL"])
@pytest.mark.parametrize("invalid_at", [None, 0, 1])
def test_stop_is_decided_for_the_whole_reply_across_hosted_batches(
    tmp_path: Path, fake_agy, verb, invalid_at
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            script = "\n".join(
                f"{verb} probe {json.dumps(INVALID if index == invalid_at else PROBE)}"
                for index in range(2)
            )
            await say(app, session_id, script + "\nSAY Continued")
            saved = await entries(app, session_id)
            replies = [entry for entry in saved if entry.kind == "assistant"]
            results = [entry for entry in saved if entry.kind == "tool_result"]
            assert all(reply.stop_reason == "stop" for reply in replies)
            assert (
                len(
                    [
                        part
                        for part in replies[0].parts
                        if isinstance(part, ToolCallPart)
                    ]
                )
                == 2
            )
            if invalid_at is None:
                assert len(replies) == 1 and not results
                await complete(app, session_id, answer_input("call_1"))
                assert len(logged(tmp_path, "prompt")) == 1
                await complete(app, session_id, answer_input("call_2"))
                prompt = logged(tmp_path, "prompt")[-1]["text"]
                assert prompt.count("Result of probe (success):") == 2
                assert len(conversations_started(tmp_path)) == 1
            else:
                assert len(replies) == 2 and len(results) == 2
                assert sum(result.is_error for result in results) == 1
                assert any(result.details == QUESTION_PLACEHOLDER for result in results)
                assert "Continued" in replies[-1].parts[-1].text

    asyncio.run(scenario())


def test_invalid_then_fixed_keeps_the_hosted_run_alive(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            await say(
                app,
                session_id,
                f"CALL probe {json.dumps(INVALID)}\n{QUESTION}\nSAY Forbidden",
            )
            saved = await entries(app, session_id)
            assert [entry.kind for entry in saved] == [
                "user",
                "assistant",
                "tool_result",
                "assistant",
            ]
            assert saved[-1].stop_reason == "stop"
            assert len(question_calls_of(saved)) == 1

    asyncio.run(scenario())


def test_a_question_beside_an_ordinary_tool_does_not_repeat_its_result_on_answer(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            await say(
                app,
                session_id,
                "SCALL probe " + json.dumps(PROBE) + "\nSCALL list_sessions {}",
            )
            saved = await entries(app, session_id)
            result = next(entry for entry in saved if entry.kind == "tool_result")
            assert result.tool_name == "list_sessions" and not result.is_error
            await complete(app, session_id, answer_input("call_1"))
            prompt = logged(tmp_path, "prompt")[-1]["text"]
            assert prompt.startswith("Result of probe (success):")
            assert "Result of list_sessions" not in prompt
            assert len(conversations_started(tmp_path)) == 1

    asyncio.run(scenario())


def test_hook_failure_drops_extra_output_cancels_and_keeps_the_process(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy("--hook-fails")) as app:
            session_id = await lesson(app)
            await say(
                app,
                session_id,
                QUESTION + "\nTHINK Forbidden\nCALL list_sessions {}\nSAY Forbidden",
            )
            saved = await entries(app, session_id)
            assert [entry.kind for entry in saved] == ["user", "assistant"]
            assert saved[-1].stop_reason == "stop"
            assert len(saved[-1].parts) == 1
            assert len(logged(tmp_path, "tool_result")) == 1
            await complete(app, session_id, answer_input("call_1"))
            assert len(conversations_started(tmp_path)) == 1
            assert logged(tmp_path, "cancel")

    asyncio.run(scenario())


def test_probe_done_stops_and_shared_settlement_starts_the_teacher(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            await say(
                app,
                session_id,
                'CALL probe_done {"assessment":{"strands":[{"strand":"orbits","assessment":"Knows Mercury"}]}}\nSAY Forbidden',
            )
            runtime = app.state.turn_service.runtimes.get(session_id)
            assert runtime.run is not None and runtime.run.task is not None
            await asyncio.wait_for(asyncio.shield(runtime.run.task), 20)
            saved = await entries(app, session_id)
            assert any(
                entry.kind == "marker" and entry.marker_type == "probe-handoff"
                for entry in saved
            )
            assert len(conversations_started(tmp_path)) == 2
            discovered = logged(tmp_path, "discovered")
            assert "probe" in discovered[0]["tools"]
            assert "plan_init" in discovered[-1]["tools"]
            assert (
                "Earlier in this conversation" in logged(tmp_path, "prompt")[-1]["text"]
            )
            assert all(
                entry.stop_reason == "stop"
                for entry in saved
                if isinstance(entry, AssistantEntry)
            )

    asyncio.run(scenario())


def test_problem_saves_normalized_arguments_and_ack_then_conclude_and_next_continue(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app, "practice")
            await say(
                app,
                session_id,
                "CALL problem " + json.dumps(PROBLEM) + "\nSAY Forbidden",
            )
            saved = await entries(app, session_id)
            assert [entry.kind for entry in saved] == [
                "user",
                "assistant",
                "tool_result",
            ]
            assert saved[-1].text == PROBLEM_ACK_TEXT
            assert "target" not in saved[-2].parts[0].arguments
            await complete(
                app,
                session_id,
                TurnInput(
                    type="thinking",
                    text="The derivative is 2x.",
                    problem_call_id="call_1",
                ),
            )
            assert "The derivative is 2x." in logged(tmp_path, "prompt")[-1]["text"]
            assert len(conversations_started(tmp_path)) == 1
            conclude = {
                "outcome": "solved",
                "verdict": "Right",
                "rung": None,
                "missClass": None,
                "retest": "false",
            }
            await say(
                app,
                session_id,
                "CALL conclude " + json.dumps(conclude) + "\nSAY Closing words",
            )
            saved = await entries(app, session_id)
            call = next(
                part
                for entry in saved
                if isinstance(entry, AssistantEntry)
                for part in entry.parts
                if isinstance(part, ToolCallPart) and part.tool_name == "conclude"
            )
            assert (
                isinstance(call.arguments, dict) and call.arguments["retest"] is False
            )
            assert "Closing words" in saved[-1].parts[-1].text
            await complete(app, session_id, TurnInput(type="next"))
            assert len(conversations_started(tmp_path)) == 1
            assert "[NEXT PROBLEM]" in logged(tmp_path, "prompt")[-1]["text"]

    asyncio.run(scenario())


def test_dismissal_continues_with_only_the_labelled_result(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            await say(app, session_id, QUESTION)
            await app.state.turn_service.dismiss(session_id, dismissal("call_1"))
            await say(app, session_id, "SAY After dismissal")
            assert len(conversations_started(tmp_path)) == 1
            assert "dismissed" in logged(tmp_path, "prompt")[-1]["text"]

    asyncio.run(scenario())


def test_steers_wait_while_a_question_is_ending_and_stop_leaves_no_placeholder(
    tmp_path: Path, fake_agy, monkeypatch
):
    from verstehen.session.antigravity_turn import AgyTurn

    posed = asyncio.Event()
    release = asyncio.Event()
    after_step = AgyTurn.after_step

    async def pause_at_question(self):
        if self.ending:
            posed.set()
            await release.wait()
        await after_step(self)

    monkeypatch.setattr(AgyTurn, "after_step", pause_at_question)

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            result = await app.state.turn_service.start(
                session_id, TurnInput(type="text", text=QUESTION)
            )
            assert isinstance(result, TurnState) and result.run is not None
            await asyncio.wait_for(posed.wait(), 10)
            await app.state.turn_service.delivery_service.steer(
                session_id, "held-steer", "SAY Held"
            )
            assert len(logged(tmp_path, "prompt")) == 1
            await app.state.session_service.abort(session_id)
            assert result.run.task is not None
            await asyncio.wait_for(asyncio.shield(result.run.task), 10)
            saved = await entries(app, session_id)
            assert [entry.kind for entry in saved] == ["user", "assistant"]
            assert saved[-1].stop_reason == "aborted"
            assert session_id not in app.state.antigravity_service.conversations
            assert result.runtime.delivery.pending_markers() == []
            assert len(logged(tmp_path, "prompt")) == 1

    asyncio.run(scenario())


def test_a_queued_steer_is_delivered_after_the_answer_not_after_the_question(
    tmp_path: Path, fake_agy, monkeypatch
):
    from verstehen.session.antigravity_turn import AgyTurn

    after_step = AgyTurn.after_step
    queued = False

    async def queue_before_result(self):
        nonlocal queued
        if self.ending and not queued:
            queued = True
            await self.turns.delivery_service.steer(
                self.state.session_id, "held-steer", "SAY Held"
            )
        await after_step(self)

    monkeypatch.setattr(AgyTurn, "after_step", queue_before_result)

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            await say(app, session_id, QUESTION)
            assert len(logged(tmp_path, "prompt")) == 1
            await complete(app, session_id, answer_input("call_1"))
            assert len(conversations_started(tmp_path)) == 1
            prompt = logged(tmp_path, "prompt")[-1]["text"]
            assert (
                prompt.startswith("Result of probe (success):") and "SAY Held" in prompt
            )

    asyncio.run(scenario())


@pytest.mark.parametrize("restart", ["idle", "app"])
def test_an_answer_reseeds_answered_history_after_losing_the_live_process(
    tmp_path: Path, fake_agy, restart
):
    async def scenario():
        command = fake_agy()
        async with running_app(tmp_path, command) as app:
            session_id = await lesson(app)
            await say(app, session_id, QUESTION)
            if restart == "idle":
                service = app.state.antigravity_service
                conversation = service.conversations[session_id]
                service.close_later(session_id, conversation)
                await eventually(
                    lambda: asyncio.sleep(0, session_id not in service.conversations)
                )
                await complete(app, session_id, answer_input("call_1"))
                prompt = logged(tmp_path, "prompt")[-1]["text"]
                assert prompt.startswith("Earlier in this conversation")
                assert "Mercury" in prompt and "interrupted" not in prompt
                return
        async with running_app(tmp_path, command) as app:
            await complete(app, session_id, answer_input("call_1"))
            prompt = logged(tmp_path, "prompt")[-1]["text"]
            assert prompt.startswith("Earlier in this conversation")
            assert "Mercury" in prompt and "interrupted" not in prompt

    asyncio.run(scenario())


def test_retry_reseeds_a_failed_lesson_turn(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            await say(app, session_id, "SAY Failed\nCRASH")
            await complete(app, session_id, TurnInput(type="retry"))
            assert len(conversations_started(tmp_path)) == 2
            assert logged(tmp_path, "prompt")[-1]["text"] == "SAY Failed\nCRASH"
            assert (await entries(app, session_id))[-1].stop_reason == "error"

    asyncio.run(scenario())


def test_invalid_question_retries_are_bounded_across_hosted_batches(
    tmp_path: Path, fake_agy
):
    from verstehen.teaching.questions.tools import QUESTION_RETRY_LIMIT

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            await say(
                app,
                session_id,
                "\n".join(
                    "CALL probe " + json.dumps(INVALID)
                    for _ in range(QUESTION_RETRY_LIMIT + 1)
                ),
            )
            saved = await entries(app, session_id)
            assert saved[-2].kind == "assistant" and saved[-2].stop_reason == "error"
            assert "exceeded max retries" in saved[-2].error_text
            assert len(logged(tmp_path, "tool_result")) <= QUESTION_RETRY_LIMIT + 1

    asyncio.run(scenario())


@pytest.mark.parametrize("question_first", [True, False])
def test_probe_done_is_refused_when_the_same_reply_has_a_question(
    tmp_path: Path, fake_agy, question_first
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            calls = [
                "SCALL probe " + json.dumps(PROBE),
                'SCALL probe_done {"assessment":{"strands":[{"strand":"orbits","assessment":"untested"}]}}',
            ]
            await say(
                app, session_id, "\n".join(calls if question_first else calls[::-1])
            )
            saved = await entries(app, session_id)
            result = next(entry for entry in saved if entry.kind == "tool_result")
            assert result.tool_name == "probe_done" and result.is_error
            assert len(conversations_started(tmp_path)) == 1

    asyncio.run(scenario())


def test_a_new_reply_after_ordinary_results_is_cut_before_its_question(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy("--tool-result-only")) as app:
            session_id = await lesson(app)
            await say(app, session_id, "CALL list_sessions {}\n" + QUESTION)
            saved = await entries(app, session_id)
            assert [entry.kind for entry in saved] == [
                "user",
                "assistant",
                "tool_result",
                "assistant",
            ]
            assert saved[-1].parts[0].tool_name == "probe"
            assert len(saved[-1].parts) == 1

    asyncio.run(scenario())


def test_stop_after_a_question_with_another_tool_running_keeps_it_dangling(
    tmp_path: Path, fake_agy, monkeypatch
):
    from pydantic_ai import Tool

    import verstehen.session.turns as turns

    running = asyncio.Event()
    build = turns.build_prober

    async def hold():
        running.set()
        await asyncio.Event().wait()

    def with_hold(*args, **kwargs):
        kwargs["extra_tools"] = (*kwargs.get("extra_tools", ()), Tool(hold))
        return build(*args, **kwargs)

    monkeypatch.setattr(turns, "build_prober", with_hold)

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            result = await app.state.turn_service.start(
                session_id,
                TurnInput(
                    type="text",
                    text="SCALL probe " + json.dumps(PROBE) + "\nSCALL hold {}",
                ),
            )
            assert isinstance(result, TurnState) and result.run is not None
            await asyncio.wait_for(running.wait(), 10)
            await app.state.session_service.abort(session_id)
            assert result.run.task is not None
            await asyncio.wait_for(asyncio.shield(result.run.task), 10)
            saved = await entries(app, session_id)
            assert [entry.kind for entry in saved] == [
                "user",
                "assistant",
                "tool_result",
            ]
            assert saved[1].stop_reason == "aborted" and saved[1].error_text is None
            assert saved[-1].tool_name == "hold" and saved[-1].is_error
            assert session_id not in app.state.antigravity_service.conversations

    asyncio.run(scenario())


@pytest.mark.parametrize("invalid_second", [False, True])
def test_a_sibling_announced_after_the_first_question_returned_joins_its_reply(
    tmp_path: Path, fake_agy, invalid_second
):
    async def scenario():
        async with running_app(tmp_path, fake_agy("--late-announce")) as app:
            session_id = await lesson(app)
            second = INVALID if invalid_second else PROBE
            await say(
                app,
                session_id,
                f"SCALL probe {json.dumps(PROBE)}\nSCALL probe {json.dumps(second)}\nSAY Continued",
            )
            saved = await entries(app, session_id)
            replies = [entry for entry in saved if isinstance(entry, AssistantEntry)]
            calls = [
                part for part in replies[0].parts if isinstance(part, ToolCallPart)
            ]
            assert len(calls) == 2
            if invalid_second:
                last = replies[-1].parts[-1]
                assert isinstance(last, TextPart) and "Continued" in last.text
            else:
                assert [entry.kind for entry in saved] == ["user", "assistant"]
            assert not logged(tmp_path, "cancel")

    asyncio.run(scenario())


def test_a_late_question_after_an_invalid_one_does_not_end_the_turn(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy("--late-announce")) as app:
            session_id = await lesson(app)
            calls = [
                f"SCALL probe {json.dumps(args)}" for args in (PROBE, INVALID, PROBE)
            ]
            await say(app, session_id, "\n".join([*calls, "SAY Continued"]))
            saved = await entries(app, session_id)
            replies = [entry for entry in saved if isinstance(entry, AssistantEntry)]
            assert len(replies) == 2 and len(replies[0].parts) == 3
            last = replies[-1].parts[-1]
            assert isinstance(last, TextPart) and "Continued" in last.text

    asyncio.run(scenario())


@pytest.mark.parametrize("cancel", ["--ignore-cancel", "--cancel-error"])
def test_a_question_stays_answerable_when_the_fallback_cancel_fails(
    tmp_path: Path, fake_agy, monkeypatch, cancel
):
    import verstehen.session.antigravity_turn as antigravity_turn

    monkeypatch.setattr(antigravity_turn, "CANCEL_GRACE_SECONDS", 0.2)

    async def scenario():
        command = fake_agy("--hook-fails", cancel)
        async with running_app(tmp_path, command) as app:
            session_id = await lesson(app)
            await say(app, session_id, QUESTION + "\nSAY Forbidden\nSLEEP 30")
            saved = await entries(app, session_id)
            assert [entry.kind for entry in saved] == ["user", "assistant"]
            assert saved[-1].stop_reason == "stop" and len(saved[-1].parts) == 1
            assert session_id not in app.state.antigravity_service.conversations
            await complete(app, session_id, answer_input("call_1"))
            assert len(conversations_started(tmp_path)) == 2
            saved = await entries(app, session_id)
            assert saved[-1].kind == "assistant" and saved[-1].stop_reason == "stop"

    asyncio.run(scenario())


def test_withdrawing_a_verdict_starts_fresh_provider_history(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await lesson(app)
            await say(app, session_id, QUESTION)
            await complete(app, session_id, answer_input("call_1"))
            correction = {
                "question": PROBE["question"],
                "reason": "A test key error",
                "correction": "Use the corrected key.",
            }
            await say(
                app, session_id, "CALL invalidate_assessment " + json.dumps(correction)
            )
            assert session_id not in app.state.antigravity_service.conversations
            _, evidence = await app.state.turn_service.entries_store.coverage_entries(
                session_id
            )
            assert any(
                item.kind == "tool_result" and item.tool_name == "invalidate_assessment"
                for item in evidence
            )
            await say(app, session_id, "SAY Next")
            assert len(conversations_started(tmp_path)) == 2
            replay = logged(tmp_path, "prompt")[-1]["text"]
            assert "withdrawn" in replay and "Use the corrected key." in replay

    asyncio.run(scenario())
