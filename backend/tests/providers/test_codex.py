import asyncio
import json
from dataclasses import replace
from functools import partial

import pytest
from pydantic_ai import Agent, BinaryContent, RunContext
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    SystemPromptPart,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.native_tools import CodeExecutionTool, WebSearchTool
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.usage import RunUsage

from verstehen.providers.codex import conversations
from verstehen.providers.codex import model as codex_model
from verstehen.providers.codex.conversations import CodexConversationPool
from verstehen.providers.codex.errors import CodexError, CodexStopped
from verstehen.providers.images import OMITTED_IMAGE_NOTE, trim_images_to_budget

PNG = b"\x89PNG\r\n\x1a\n"
LOOK = ToolDefinition(
    name="look", parameters_json_schema={"type": "object", "properties": {}}
)
TOOLS = ModelRequestParameters(function_tools=[LOOK])
CALL = {"id": "call-1", "name": "look", "args": {"at": "x"}}


def user(text: str) -> ModelRequest:
    return ModelRequest(parts=[UserPromptPart(text)])


def opening(text: str = "Hello") -> ModelRequest:
    return ModelRequest(parts=[SystemPromptPart("Be a tutor."), UserPromptPart(text)])


def result(content="seen", call_id="call-1", **fields) -> ToolReturnPart:
    return ToolReturnPart("look", content, call_id, **fields)


def in_conversation(model, conversation_id: str) -> RunContext:
    return RunContext(
        deps=None, model=model, usage=RunUsage(), conversation_id=conversation_id
    )


async def ask(
    model, messages, conversation_id: str | None = "lesson", parameters=TOOLS
) -> ModelResponse:
    """One streamed request, as the teacher makes them."""
    context = in_conversation(model, conversation_id) if conversation_id else None
    async with model.request_stream(messages, None, parameters, context) as stream:
        async for _ in stream:
            pass
        return stream.get()


def run(fake_codex, scenario, **options):
    async def with_model():
        async with fake_codex.model(**options) as model:
            return await asyncio.wait_for(scenario(model), 20)

    return asyncio.run(with_model())


def called(message: ModelMessage) -> list[str]:
    return [
        part.tool_call_id for part in message.parts if isinstance(part, ToolCallPart)
    ]


def texts(request: dict) -> list[str]:
    """Every text the fake model was sent, without its instructions."""
    found = []
    for item in request["items"]:
        content = item.get("content") or item.get("output") or []
        found.extend(block["text"] for block in content if "text" in block)
    return found


def test_a_reply_has_its_text_thinking_usage_and_instructions(fake_codex):
    fake_codex.script(
        {"thinking": ["First", "Second"], "text": "Hi there", "signature": "enc"}
    )

    reply = run(fake_codex, lambda model: ask(model, [opening()]))

    thinking, text = reply.parts
    assert (thinking.content, thinking.signature) == ("First\n\nSecond", "enc")
    assert text.content == "Hi there"
    assert reply.finish_reason == "stop"
    assert reply.provider_name == "codex"
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (100, 20)
    assert reply.usage.cache_read_tokens == 60
    request = fake_codex.model_requests()[0]
    assert request["instructions"] == "Be a tutor."
    assert request["tools"] == ["look"]
    assert (request["model"], request["effort"]) == ("gpt-fake", "medium")
    assert request["web_search"] == "disabled"
    assert texts(request) == ["Hello"]


def test_a_question_is_held_and_its_answer_continues_the_same_turn(fake_codex):
    fake_codex.script({"text": "Look:", "calls": [CALL]}, {"text": "Right."})

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        reply = await ask(model, history)
        history.append(reply)
        assert reply.finish_reason == "tool_call"
        assert reply.tool_calls[0].args_as_dict() == {"at": "x"}
        await asyncio.sleep(0.3)
        assert len(fake_codex.model_requests()) == 1
        history.append(ModelRequest(parts=[result("the answer")]))
        return await ask(model, history)

    assert run(fake_codex, scenario).text == "Right."
    assert len(fake_codex.requests("thread/start")) == 1
    assert len(fake_codex.requests("turn/start")) == 1
    assert not fake_codex.requests("turn/steer")
    assert texts(fake_codex.model_requests()[-1]) == ["Hello", "Look:", "the answer"]


def test_a_late_answer_to_a_lost_question_adds_no_filler_text(fake_codex):
    fake_codex.script({"calls": [CALL]}, {"text": "Right."})

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        await model.pool.close()
        history.append(ModelRequest(parts=[result("the answer")]))
        return await ask(model, history)

    assert run(fake_codex, scenario).text == "Right."
    assert fake_codex.requests("turn/start")[-1]["input"] == []
    assert texts(fake_codex.model_requests()[-1]) == ["Hello", "the answer"]


def test_new_text_beside_an_answer_is_steered_in_before_the_call_is_answered(
    fake_codex,
):
    fake_codex.script({"calls": [CALL]}, {"text": "Right."})

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        history.append(ModelRequest(parts=[result(), UserPromptPart("And this")]))
        await ask(model, history)

    run(fake_codex, scenario)
    assert fake_codex.requests("turn/steer")[0]["input"] == [
        {"type": "text", "text": "And this"}
    ]
    assert texts(fake_codex.model_requests()[-1]) == ["Hello", "seen", "And this"]


def test_parallel_calls_are_all_held_and_answered(fake_codex):
    second = {**CALL, "id": "call-2"}
    fake_codex.script({"calls": [CALL, second]}, {"text": "Both."})

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        assert called(history[-1]) == [
            "call-1",
            "call-2",
        ]
        history.append(
            ModelRequest(parts=[result("a"), result("b", "call-2", outcome="failed")])
        )
        return await ask(model, history)

    assert run(fake_codex, scenario).text == "Both."
    answers = [line["reply"]["result"] for line in fake_codex.logged("client_reply")]
    assert [answer["success"] for answer in answers] == [True, False]
    assert len(fake_codex.requests("thread/start")) == 1


def test_the_next_message_reuses_the_thread(fake_codex):
    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        history.append(user("More"))
        await ask(model, history)

    run(fake_codex, scenario)
    assert len(fake_codex.requests("thread/start")) == 1
    assert not fake_codex.requests("thread/inject_items")
    assert fake_codex.requests("turn/start")[1]["input"] == [
        {"type": "text", "text": "More"}
    ]


def changed_text(history):
    history[1] = replace(history[1], parts=[TextPart("Edited")])


def other_model_replied(history):
    history[2:2] = [user("Meanwhile"), ModelResponse(parts=[TextPart("From Claude")])]


def changed_instructions(history):
    history[0] = ModelRequest(
        parts=[SystemPromptPart("New rules."), UserPromptPart("Hello")]
    )


@pytest.mark.parametrize(
    "change", [changed_text, other_model_replied, changed_instructions]
)
def test_history_codex_never_saw_starts_a_new_thread(fake_codex, change):
    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        history.append(user("More"))
        change(history)
        await ask(model, history)
        return history

    history = run(fake_codex, scenario)
    assert len(fake_codex.requests("thread/start")) == 2
    assert len(fake_codex.requests("thread/unsubscribe")) >= 2
    sent = texts(fake_codex.model_requests()[-1])
    assert sent == ["Hello", *(message.parts[0].content for message in history[1:])]


def test_the_learners_answer_replaces_a_placeholder_already_sent(fake_codex):
    fake_codex.script({"calls": [CALL]}, {"text": "Waiting."}, {"text": "Right."})

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        placeholder = ModelRequest(parts=[result("Question shown.")])
        history.append(await ask(model, [*history, placeholder]))
        answered = ModelRequest(parts=[result("B")])
        return await ask(model, [*history[:2], answered, history[2], user("Next")])

    run(fake_codex, scenario)
    assert texts(fake_codex.model_requests()[-1]) == ["Hello", "B", "Waiting.", "Next"]


def test_a_dismissed_question_with_a_synthetic_call_starts_a_new_thread(fake_codex):
    """Practice adds a `conclude` call the model never made when the learner dismisses a problem."""
    fake_codex.script({"calls": [CALL]}, {"text": "Bye."})

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        history += [
            ModelRequest(parts=[result("Dismissed", outcome="failed")]),
            ModelResponse(parts=[ToolCallPart("look", {}, "synthetic")]),
            ModelRequest(parts=[result("Concluded", "synthetic")]),
        ]
        return await ask(model, history)

    assert run(fake_codex, scenario).text == "Bye."
    assert len(fake_codex.requests("turn/interrupt")) == 1
    items = fake_codex.model_requests()[-1]["items"]
    assert [item.get("call_id") for item in items] == [
        None,
        "call-1",
        "call-1",
        "synthetic",
        "synthetic",
    ]


def test_concurrent_conversations_never_share_a_thread(fake_codex):
    fake_codex.script(
        {"when": "alpha", "calls": [CALL]},
        {"when": "beta", "calls": [CALL]},
        {"when": "answer for beta", "text": "beta done"},
        {"when": "answer for alpha", "text": "alpha done"},
    )

    async def lesson(model, name):
        history: list[ModelMessage] = [opening(name)]
        history.append(await ask(model, history, name))
        history.append(ModelRequest(parts=[result(f"answer for {name}")]))
        return (await ask(model, history, name)).text

    async def scenario(model):
        return await asyncio.gather(lesson(model, "alpha"), lesson(model, "beta"))

    assert run(fake_codex, scenario) == ["alpha done", "beta done"]
    assert len(fake_codex.requests("thread/start")) == 2
    for request in fake_codex.model_requests():
        assert not ("alpha" in str(request) and "beta" in str(request))


def test_requests_without_a_conversation_close_their_thread(fake_codex):
    async def scenario(model):
        reply = await model.request([opening()], None, TOOLS)
        assert not model.pool.conversations
        return reply

    assert run(fake_codex, scenario).text == "Fake Codex reply."
    assert len(fake_codex.requests("thread/unsubscribe")) == 2


def test_a_run_that_enters_the_model_owns_and_closes_its_thread(fake_codex):
    fake_codex.script({"calls": [CALL]}, {"text": "Done."}, {"calls": [CALL]})

    async def scenario(model):
        async with model:
            history: list[ModelMessage] = [opening()]
            history.append(await ask(model, history, None))
            history.append(ModelRequest(parts=[result()]))
            assert (await ask(model, history, None)).text == "Done."
            await ask(model, [opening("Other")], None)
        assert model.run_pool is None
        assert not model.pool.conversations

    run(fake_codex, scenario)
    assert len(fake_codex.requests("thread/start")) == 2
    assert len(fake_codex.requests("turn/interrupt")) == 1
    assert len(fake_codex.requests("thread/unsubscribe")) == 3


async def cancel(task: asyncio.Task) -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def until(condition) -> None:
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.01)


def test_stop_interrupts_the_turn_and_drops_the_thread(fake_codex):
    fake_codex.script({"hang": True})

    async def scenario(model):
        task = asyncio.create_task(ask(model, [opening()]))
        await until(fake_codex.model_requests)
        await cancel(task)
        assert not model.pool.conversations
        assert (await ask(model, [opening()])).text == "Fake Codex reply."

    run(fake_codex, scenario)
    assert len(fake_codex.requests("turn/interrupt")) == 1
    assert len(fake_codex.requests("thread/start")) == 2


@pytest.mark.parametrize("method", ["inject", "start_turn"])
def test_stop_while_a_thread_is_being_prepared_leaves_nothing_running(
    fake_codex, monkeypatch, method
):
    """Stop arrives after Codex has the request but before Verstehen reads the reply."""
    sent = asyncio.Event()
    original = getattr(conversations.CodexThread, method)

    async def slow(self, *args):
        answer = await original(self, *args)
        sent.set()
        await asyncio.sleep(0.2)
        return answer

    monkeypatch.setattr(conversations.CodexThread, method, slow)
    fake_codex.script({"hang": True})

    async def scenario(model):
        history = [opening(), ModelResponse(parts=[TextPart("Hi")]), user("More")]
        task = asyncio.create_task(ask(model, history))
        await sent.wait()
        await cancel(task)
        assert not model.client.current.threads

    run(fake_codex, scenario)
    assert len(fake_codex.requests("thread/unsubscribe")) == 2
    interrupts = fake_codex.requests("turn/interrupt")
    assert len(interrupts) == (1 if method == "start_turn" else 0)


def test_cleanup_gives_up_on_a_codex_that_does_not_answer(fake_codex, monkeypatch):
    monkeypatch.setattr(conversations, "CLEANUP_SECONDS", 0.05)
    fake_codex.script({"hang": True})

    async def never(self, turn_id):
        await asyncio.Event().wait()

    monkeypatch.setattr(conversations.CodexThread, "interrupt", never)

    async def scenario(model):
        task = asyncio.create_task(ask(model, [opening()]))
        await until(fake_codex.model_requests)
        async with asyncio.timeout(2):
            await cancel(task)
        assert not model.client.current.threads

    run(fake_codex, scenario)


def test_refused_reasoning_is_dropped_once_and_the_request_repeated(fake_codex):
    refusal = {"message": "invalid_encrypted_content", "codexErrorInfo": "other"}
    fake_codex.script({"error": refusal}, {"text": "Recovered."})
    history = [
        opening(),
        ModelResponse(
            parts=[
                ThinkingPart("Hm", id="rs", signature="enc", provider_name="codex"),
                ThinkingPart("No", id="x", signature="x", provider_name="anthropic"),
                TextPart("Hi"),
            ]
        ),
        user("More"),
    ]

    assert run(fake_codex, lambda model: ask(model, history)).text == "Recovered."
    first, second = fake_codex.model_requests()
    reasoning = [item for item in first["items"] if item["type"] == "reasoning"]
    assert [item["encrypted_content"] for item in reasoning] == ["enc"]
    assert not [item for item in second["items"] if item["type"] == "reasoning"]


def test_reasoning_refused_again_fails(fake_codex):
    refusal = {"message": "invalid_encrypted_content", "codexErrorInfo": "other"}
    fake_codex.script({"error": refusal}, {"error": refusal})
    with pytest.raises(CodexError, match="invalid_encrypted_content"):
        run(fake_codex, lambda model: ask(model, [opening()]))
    assert len(fake_codex.model_requests()) == 2


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (
            {"calls": [{"id": "c", "name": "shell"}]},
            "a tool Verstehen did not give it: shell",
        ),
        (
            {"calls": [{"id": "c", "name": "look", "namespace": "mcp"}]},
            "a tool Verstehen did not give it: look",
        ),
        ({"item": "commandExecution"}, "does not allow: commandExecution"),
        ({"item": "webSearch"}, "does not allow: webSearch"),
        ({"item": "contextCompaction"}, "context window"),
        ({"raw_items": [{"type": "compaction"}]}, "context window"),
        (
            {"request": "item/commandExecution/requestApproval"},
            "asked for something Verstehen does not allow",
        ),
        ({"text": "Hi", "omit_raw": True}, "version is not supported"),
        (
            {
                "error": {
                    "message": '{"error": {"message": "Plain words"}}',
                    "codexErrorInfo": {"usageLimitExceeded": {}},
                }
            },
            "^Plain words$",
        ),
    ],
)
@pytest.mark.parametrize("streamed", [True, False])
def test_codex_acting_beyond_our_tools_or_failing_ends_the_request(
    fake_codex, reply, message, streamed
):
    fake_codex.script(reply)

    async def scenario(model):
        with pytest.raises(CodexError, match=message):
            if streamed:
                await ask(model, [opening()])
            else:
                await model.request([opening()], None, TOOLS)
        assert not model.pool.conversations
        assert not model.client.current.threads

    run(fake_codex, scenario)


def test_configuration_update_raw_item_is_ignored_without_blocking_retry(fake_codex):
    fake_codex.script(
        {
            "raw_items": [
                {"type": "configuration_update", "reasoning": {"effort": "high"}}
            ],
            "retry": True,
            "text": "Updated.",
        }
    )

    reply = run(fake_codex, lambda model: ask(model, [opening()]))

    assert reply.text == "Updated."


def test_a_call_without_its_raw_event_fails_within_seconds(fake_codex, monkeypatch):
    monkeypatch.setattr(codex_model, "UNMATCHED_CALL_SECONDS", 0.05)
    fake_codex.script({"calls": [CALL], "omit_raw": True})
    with pytest.raises(CodexError, match="version is not supported"):
        run(fake_codex, lambda model: ask(model, [opening()]))


def test_a_silent_codex_times_out(fake_codex, monkeypatch):
    monkeypatch.setattr(codex_model, "IDLE_SECONDS", 0.3)
    fake_codex.script({"hang": True})
    with pytest.raises(CodexError, match="stopped responding"):
        run(fake_codex, lambda model: ask(model, [opening()]))


def test_a_crash_fails_the_request_and_the_next_one_recovers(fake_codex):
    fake_codex.script({"text": "par", "crash": True}, {"text": "Back."})

    async def scenario(model):
        with pytest.raises(CodexStopped):
            await ask(model, [opening()])
        return await ask(model, [opening()])

    assert run(fake_codex, scenario).text == "Back."


def test_a_crash_between_steps_continues_from_the_saved_history(fake_codex):
    fake_codex.script({"calls": [CALL]}, {"text": "Right."})

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        process = model.client.current
        process.process.kill()
        await until(lambda: not process.alive)
        history.append(ModelRequest(parts=[result("the answer")]))
        return await ask(model, history)

    assert run(fake_codex, scenario).text == "Right."
    assert texts(fake_codex.model_requests()[-1]) == ["Hello", "the answer"]


def test_a_dropped_connection_before_any_output_is_retried_by_codex(fake_codex):
    fake_codex.script({"retry": True, "text": "Whole reply"})
    reply = run(fake_codex, lambda model: ask(model, [opening()]))
    assert reply.text == "Whole reply"


def test_a_connection_dropped_after_shown_text_fails(fake_codex):
    fake_codex.script({"dropped": "Half a", "text": "Whole reply"})
    with pytest.raises(CodexError, match="dropped during the reply"):
        run(fake_codex, lambda model: ask(model, [opening()]))


def test_an_unstreamed_reply_keeps_only_the_repeated_text(fake_codex):
    fake_codex.script({"dropped": "Half a", "text": "Whole reply"})
    reply = run(fake_codex, lambda model: model.request([opening()], None, TOOLS))
    assert reply.text == "Whole reply"


def test_a_reply_cut_short_reports_its_length_and_is_not_continued(fake_codex):
    cut = {"message": "Incomplete response returned, reason: max_output_tokens"}
    fake_codex.script({"error": cut})

    async def scenario(model):
        reply = await ask(model, [opening()])
        assert not model.pool.conversations
        return reply

    assert run(fake_codex, scenario).finish_reason == "length"


def test_images_failures_and_system_notes_reach_a_new_thread(fake_codex):
    picture = BinaryContent(PNG, media_type="image/png")
    history = [
        opening(),
        ModelResponse(
            parts=[ToolCallPart("look", {}, name) for name in ("a", "b", "c")]
        ),
        ModelRequest(
            parts=[
                result(["A picture", picture], "a"),
                result("Try again", "b", outcome="retried"),
                result("Not now", "c", outcome="failed"),
                SystemPromptPart("A later note"),
                UserPromptPart(["What is it?", picture]),
            ]
        ),
    ]

    run(fake_codex, lambda model: ask(model, history))
    items = fake_codex.model_requests()[0]["items"]
    outputs = [item for item in items if item["type"] == "function_call_output"]
    assert [block["type"] for block in outputs[0]["output"]].count("input_image") == 1
    assert "A picture" in str(outputs[0])
    assert "Try again" in str(outputs[1])
    assert "Not now" in str(outputs[2])
    assert [block["type"] for block in items[-1]["content"]] == [
        "input_text",
        "input_text",
        "input_image",
    ]
    assert items[-1]["content"][0]["text"] == "A later note"


def test_a_held_call_gets_its_result_images_and_its_failure(fake_codex):
    second = {**CALL, "id": "call-2"}
    fake_codex.script({"calls": [CALL, second]})

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        picture = BinaryContent(PNG, media_type="image/png")
        parts = [result(["Here", picture]), result("no", "call-2", outcome="retried")]
        await ask(model, [*history, ModelRequest(parts=parts)])

    run(fake_codex, scenario)
    shown, failed = [
        line["reply"]["result"] for line in fake_codex.logged("client_reply")
    ]
    kinds = [item["type"] for item in shown["contentItems"]]
    assert kinds.count("inputImage") == 1
    assert shown["success"] and not failed["success"]


def test_images_beyond_the_budget_start_a_trimmed_thread(fake_codex, monkeypatch):
    monkeypatch.setattr(conversations, "IMAGE_BYTE_BUDGET", 250)
    monkeypatch.setattr(
        codex_model,
        "trim_images_to_budget",
        partial(trim_images_to_budget, max_bytes=250),
    )

    def with_picture(text):
        picture = BinaryContent(text.encode() * 30, media_type="image/png")
        return ModelRequest(parts=[UserPromptPart([text, picture])])

    async def scenario(model):
        history: list[ModelMessage] = [with_picture("one")]
        history.append(await ask(model, history))
        history.append(with_picture("two"))
        history.append(await ask(model, history))
        assert len(fake_codex.requests("thread/start")) == 1
        history.append(with_picture("new"))
        await ask(model, history)

    run(fake_codex, scenario)
    assert len(fake_codex.requests("thread/start")) == 2
    sent = texts(fake_codex.model_requests()[-1])
    assert sent.count(OMITTED_IMAGE_NOTE) == 1
    assert (
        json.dumps(fake_codex.model_requests()[-1]["items"]).count("input_image") == 2
    )


def test_native_search_is_offered_only_when_asked_and_its_replies_are_summed(
    fake_codex,
):
    fake_codex.script(
        {
            "item": "webSearch",
            "calls": [{"id": "search", "name": "run", "namespace": "web"}],
        },
        {"text": "Found it."},
    )
    searching = ModelRequestParameters(
        function_tools=[LOOK], native_tools=[WebSearchTool()]
    )

    async def scenario(model):
        reply = await ask(model, [opening()], parameters=searching)
        with pytest.raises(UserError):
            await ask(
                model,
                [opening()],
                parameters=ModelRequestParameters(native_tools=[CodeExecutionTool()]),
            )
        return reply

    reply = run(fake_codex, scenario)
    assert reply.text == "Found it."
    assert not reply.tool_calls
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (200, 40)
    assert fake_codex.model_requests()[0]["web_search"] == "live"


def test_audio_is_refused_before_a_thread_starts(fake_codex):
    audio = BinaryContent(b"x", media_type="audio/wav")
    history = [ModelRequest(parts=[UserPromptPart(["Listen", audio])])]
    with pytest.raises(UserError, match="only text and inline images"):
        run(fake_codex, lambda model: ask(model, history))


def test_the_pool_drops_its_oldest_thread_beyond_the_limit(fake_codex):
    async def scenario(model):
        model.pool = CodexConversationPool(limit=1)
        await ask(model, [opening("a")], "a")
        await ask(model, [opening("b")], "b")
        assert list(model.pool.conversations) == ["b"]
        await model.pool.close()

    run(fake_codex, scenario)
    assert len(fake_codex.requests("thread/unsubscribe")) == 3


def test_a_question_keeps_its_old_process_until_it_is_answered(fake_codex):
    fake_codex.script({"text": "Hi"}, {"calls": [CALL]}, {"text": "Right."})

    async def scenario(model):
        await ask(model, [opening("idle")], "idle")
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        old = model.client.current
        await model.client.retire()
        assert list(model.pool.conversations) == ["lesson"]
        assert old.alive
        history.append(ModelRequest(parts=[result()]))
        assert (await ask(model, history)).text == "Right."
        await until(lambda: not old.alive)

    run(fake_codex, scenario)
    assert len(fake_codex.requests("thread/start")) == 2


def test_releasing_idle_threads_keeps_one_a_question_waits_on(fake_codex):
    fake_codex.script({"text": "Hi"}, {"calls": [CALL]}, {"text": "Right."})

    async def scenario(model):
        await ask(model, [opening("idle")], "idle")
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history))
        process = model.client.current
        await model.pool.close_unheld()
        await model.client.stop_if_unused()
        assert list(model.pool.conversations) == ["lesson"]
        assert process.alive
        history.append(ModelRequest(parts=[result()]))
        assert (await ask(model, history)).text == "Right."
        # Nothing waits any more, so Codex stops, and the next request starts it again.
        await model.pool.close_unheld()
        await model.client.stop_if_unused()
        await until(lambda: not process.alive)
        assert model.client.current is None

    run(fake_codex, scenario)


def test_an_agent_runs_its_tools_on_one_thread(fake_codex):
    fake_codex.script({"calls": [{**CALL, "args": {}}]}, {"text": "Finished."})

    async def scenario(model):
        agent = Agent(model, system_prompt="Use the tool.")

        @agent.tool_plain
        def look() -> str:
            return "tool ran"

        async with model:
            return (await agent.run("Go")).output

    assert run(fake_codex, scenario) == "Finished."
    assert len(fake_codex.requests("thread/start")) == 1
    assert texts(fake_codex.model_requests()[-1]) == ["Go", "tool ran"]


def test_side_chat_does_not_enter_the_shared_lesson_pool(fake_codex, tmp_path):
    from verstehen.providers.accounts import Account
    from verstehen.providers.resolve import ResolvedModel
    from verstehen.sidechat.helper import stream_side_answer
    from verstehen.sidechat.turns import SideModelTurn
    from verstehen.store.settings import ModelPick

    fake_codex.script({"text": "one"}, {"text": "two"}, {"text": "three"})

    async def scenario(model):
        resolved = ResolvedModel(
            model=model,
            account=Account(id="codex", kind="codex", label="Codex", state="ready"),
            pick=ModelPick(account="codex", model="gpt-fake"),
            priced=False,
            context_limit=258_400,
        )
        replies = []
        for question in ("q1", "q2", "q3"):
            result = await stream_side_answer(
                resolved,
                "Be brief.",
                [SideModelTurn(role="user", text=question)],
                lambda _: None,
                tmp_path,
            )
            assert result.outcome == "done"
            replies.append(result.text)
        assert not model.pool.conversations
        return replies

    assert run(fake_codex, scenario) == ["one", "two", "three"]


def test_entered_streaming_extraction_retries_dropped_connections(fake_codex):
    fake_codex.script({"dropped": "partial ", "text": "Recovered cleanly."})

    async def scenario(model):
        async with model:
            async with model.request_stream(
                [opening("Extract")], None, ModelRequestParameters()
            ) as stream:
                async for _ in stream:
                    pass
                return stream.get().text

    assert run(fake_codex, scenario) == "Recovered cleanly."


def test_unauthorized_turn_error_points_to_accounts_and_matches_extraction_auth(
    fake_codex,
):
    from verstehen.graph.extraction_service import format_extraction_error

    fake_codex.script(
        {
            "error": {
                "message": "Your refresh token was revoked.",
                "codexErrorInfo": "unauthorized",
            }
        }
    )

    with pytest.raises(CodexError, match="Settings → Accounts") as caught:
        run(fake_codex, lambda model: ask(model, [opening()]))
    assert caught.value.code == "unauthorized"
    assert "authentication" in format_extraction_error(caught.value).lower()
