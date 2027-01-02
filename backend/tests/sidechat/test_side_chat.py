import asyncio
import json
import re
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from pydantic_ai import Tool
from pydantic_ai.messages import ModelMessage, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from backend.tests.session.test_turns import (
    scripted,
    session_service_for,
    turn_service_context,
)
from verstehen.jobs.contracts import ResearchResult
from verstehen.providers.fake import FakeAccountAdapter, script_role
from verstehen.session.side_jobs import side_job_tools
from verstehen.sidechat.helper import (
    TEXT_COOLDOWN_SECONDS,
    CoalescedText,
    compose_side_chat_instructions,
)
from verstehen.sidechat.inputs import (
    SideAskInput,
    SideChatInputError,
    parse_side_ask_input,
)
from verstehen.sidechat.lesson import (
    displayed_options,
    seeded_shuffle,
    side_chat_lesson_document,
)
from verstehen.sidechat.segments import (
    side_entry_points,
    side_segment_id,
    side_segments,
)
from verstehen.sidechat.service import SIZE_ERROR, SideChatRefused, SideChatService
from verstehen.sidechat.turns import (
    side_chat_lesson_instructions,
    side_chat_model_turns,
)
from verstehen.store.entries import (
    AssistantEntry,
    MarkerEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.jobs import side_job_question
from verstehen.store.side_chats import (
    SideAnchor,
    SideChatsStore,
    SideExchange,
    SideThread,
)
from verstehen.teaching.compaction import new_compaction_marker
from verstehen.teaching.practice.schemas import (
    CONCLUDE_ACK_TEXT,
    PROBLEM_ACK_TEXT,
)
from verstehen.teaching.practice.state import (
    concluded_by_dismissal_pair,
    new_next_message,
    new_problem_dismissed_marker,
    new_thinking_message,
)
from verstehen.teaching.prompts import PROMPTS_DIR
from verstehen.teaching.questions.inputs import (
    OptionAnswer,
    OptionSnapshot,
    QuestionAnswer,
    new_answer_result,
)
from verstehen.teaching.questions.pending import question_calls_of


def prose(text="Teacher", id="first"):
    return AssistantEntry(entry_id=id, parts=[TextPart(text=text)])


def question(id="question", call_id="quiz-a"):
    return AssistantEntry(
        entry_id=id,
        parts=[
            ToolCallPart(
                tool_name="probe",
                tool_call_id=call_id,
                arguments={
                    "question": "Pick a number",
                    "options": [
                        {"label": str(i), "value": str(i)} for i in range(1, 7)
                    ],
                    "correctAnswer": "2",
                    "explanation": "secret explanation",
                },
            )
        ],
    )


def answered(entries):
    call = question_calls_of(entries)[0]
    return new_answer_result(
        call,
        QuestionAnswer(
            kind="quiz",
            question_text="Pick a number",
            dont_know=False,
            options=[
                OptionSnapshot(index=0, label="4"),
                OptionSnapshot(index=1, label="1"),
            ],
            answers=[OptionAnswer(index=0, label="4", value="4")],
            correct_indices=[1],
            correct=False,
            confidence=70,
            thinking="my thinking",
            explanation="secret explanation",
            committed="the key",
            answered_at="now",
        ),
    )


def test_user_message_and_successful_question_answer_split_segments_but_tool_traffic_does_not():
    first = prose()
    entries = [
        UserEntry(text="hello"),
        first,
        ToolResultEntry(tool_name="ls", tool_call_id="ls", text="files"),
        question(),
    ]
    assert side_segment_id(entries) == first.entry_id
    assert side_segment_id(entries, "question") == first.entry_id
    assert side_segment_id(entries, "missing") is None
    entries.append(
        ToolResultEntry(
            tool_name="probe", tool_call_id="quiz-a", text="failed", is_error=True
        )
    )
    assert side_segment_id(entries) == first.entry_id
    entries.extend([answered([question()]), prose(id="after-answer")])
    assert side_segment_id(entries) == "after-answer"
    entries.extend([UserEntry(text="new question"), prose(id="after-user")])
    assert side_segments(entries).by_entry == {
        "first": "first",
        "question": "first",
        "after-answer": "after-answer",
        "after-user": "after-user",
    }
    assert side_segment_id(entries) == "after-user"


def test_each_segment_boundary_inside_one_assistant_run_gets_an_entry_point():
    entries = [
        prose(),
        question(),
        answered([question()]),
        prose(id="reaction"),
        AssistantEntry(
            entry_id="tools",
            parts=[ToolCallPart(tool_name="ls", tool_call_id="ls", arguments={})],
        ),
    ]
    assert side_entry_points(entries) == {"question": "first", "reaction": "reaction"}
    assert side_entry_points([question()]) == {"question": "question"}


@pytest.mark.parametrize(
    ("seed", "expected"),
    [("call-1-0", "214536"), ("quiz-a", "412365"), ("λ🧪", "641532")],
)
def test_open_quiz_hides_its_key_explanation_and_marks_and_uses_the_card_shuffle(
    seed, expected
):
    document = side_chat_lesson_document([question(call_id=seed)])
    assert (
        "secret explanation" not in document
        and "correctAnswer" not in document
        and "*(correct" not in document
    )
    assert "answer key is hidden from you" in document
    assert "".join(seeded_shuffle(list("123456"), seed)) == expected
    for index, label in enumerate(expected):
        assert f"- {'ABCDEF'[index]}. {label}" in document


def open_call(tool: str, call_id: str = "q", **arguments) -> AssistantEntry:
    return AssistantEntry(
        entry_id="open",
        parts=[
            ToolCallPart(
                tool_name=tool,
                tool_call_id=call_id,
                arguments={
                    "question": "Pick",
                    "options": [{"label": "Mercury"}, {"label": "Venus"}],
                    **arguments,
                },
            )
        ],
    )


def test_open_ask_is_lettered_in_authored_order_and_multi_select_keeps_numbers():
    assert "- A. Mercury\n- B. Venus" in side_chat_lesson_document(
        [open_call("ask_user_question")]
    )
    for flag in (True, "true"):
        multi = side_chat_lesson_document(
            [open_call("ask_user_question", multiSelect=flag)]
        )
        assert "1. Mercury\n2. Venus" in multi and "A." not in multi


def test_open_question_with_more_than_26_options_stays_numbered():
    options = [{"label": f"Option {i}"} for i in range(27)]
    document = side_chat_lesson_document(
        [open_call("ask_user_question", options=options)]
    )
    assert "1. Option 0" in document and "27. Option 26" in document
    assert "A." not in document


ASK_ANSWER = QuestionAnswer(
    kind="ask",
    question_text="Pick",
    dont_know=False,
    options=[
        OptionSnapshot(index=1, label="Mercury"),
        OptionSnapshot(index=2, label="Venus"),
    ],
    answers=[OptionAnswer(index=2, label="Venus", value="Venus")],
    answered_at="now",
)


def lettered_answer(**changes: object) -> QuestionAnswer:
    return ASK_ANSWER.model_copy(update=changes)


def answered_document(call: AssistantEntry, answer: QuestionAnswer) -> str:
    result = new_answer_result(question_calls_of([call])[0], answer)
    return side_chat_lesson_document([call, result])


def test_answered_question_letters_come_from_the_saved_order():
    document = answered_document(
        open_call("ask_user_question"),
        lettered_answer(option_order={"A": 2, "B": 1}),
    )
    assert "- A. Mercury\n- B. Venus *(chosen by the learner)*" in document


def test_an_older_answer_is_lettered_only_for_a_matching_single_select_call():
    call = open_call("ask_user_question")
    assert "- A. Mercury\n- B. Venus" in answered_document(call, lettered_answer())
    for other in (
        open_call("ask_user_question", multiSelect=True),
        open_call("ask_user_question", options=[{"label": "Mercury"}] * 3),
        open_call("recall"),
    ):
        assert "- Mercury\n- Venus" in answered_document(other, lettered_answer())
    skipped = lettered_answer(dismissed=True, answers=[], options=None)
    assert "A." not in answered_document(call, skipped)
    shifted = lettered_answer(
        options=[
            OptionSnapshot(index=2, label="Mercury"),
            OptionSnapshot(index=1, label="Venus"),
        ]
    )
    assert "A." not in answered_document(call, shifted)


def posed_ask(when: str, multi: bool, call_id: str = "call_0") -> AssistantEntry:
    return AssistantEntry(
        parts=[
            ToolCallPart(
                tool_name="ask_user_question",
                tool_call_id=call_id,
                arguments={
                    "question": f"{when} question",
                    "options": [
                        {"label": f"{when} {n}"} for n in ("one", "two", "three")
                    ],
                    **({"multiSelect": "true"} if multi else {}),
                },
            )
        ]
    )


def answered_ask(when: str, tool: str = "ask_user_question") -> ToolResultEntry:
    answer = QuestionAnswer(
        kind="ask",
        question_text=f"{when} question",
        dont_know=False,
        options=[
            OptionSnapshot(index=i, label=f"{when} {n}")
            for i, n in enumerate(("one", "two", "three"), 1)
        ],
        answers=[],
        answered_at="now",
    )
    return ToolResultEntry(
        tool_call_id="call_0",
        tool_name=tool,
        text="answered",
        details=answer.model_dump(mode="json", exclude_none=True),
    )


@pytest.mark.parametrize("older_multi", [True, False])
def test_each_answer_pairs_with_the_question_call_before_it_when_an_id_is_reused(
    older_multi,
):
    older = answered_ask("Older")
    history = [
        posed_ask("Older", older_multi),
        older,
        posed_ask("Later", not older_multi),
        answered_ask("Later"),
    ]
    cut = new_compaction_marker("PRIVATE SUMMARY", older, history[0], 1, "fake")
    for entries in (history, [*history, cut]):
        lines = side_chat_lesson_document(entries).splitlines()
        assert ("- Older one" if older_multi else "- A. Older one") in lines
        assert ("- A. Later one" if older_multi else "- Later one") in lines


def test_an_answer_never_pairs_with_a_later_call_or_one_from_another_tool():
    later_call = side_chat_lesson_document(
        [answered_ask("Older"), posed_ask("Later", False)]
    )
    assert "- Older one" in later_call.splitlines()
    other_tool = side_chat_lesson_document(
        [posed_ask("Older", False), answered_ask("Older", tool="recall")]
    )
    assert "- Older one" in other_tool.splitlines()
    assert "A. Older one" not in other_tool


@pytest.mark.parametrize("tool", ["quiz", "probe", "ask_user_question"])
def test_encoded_multi_select_keeps_open_and_answered_options_numbered_like_the_dock(
    tool,
):
    options = [{"label": f"Option {n}", "value": str(n)} for n in range(1, 5)]
    call = ToolCallPart(
        tool_name=tool,
        tool_call_id=f"encoded-multi-{tool}",
        arguments={
            "question": "Pick all that apply",
            "options": json.dumps(options),
            "multiSelect": "true",
            "correctAnswer": ["1", "2"],
            "explanation": "SECRET-EXPLANATION",
        },
    )
    posed = AssistantEntry(parts=[call])
    displayed, order = displayed_options(call)
    assert order is None and sorted(displayed) == [o["label"] for o in options]
    open_document = side_chat_lesson_document([posed])
    assert not re.search(
        r"^- [A-Z]\. |SECRET-EXPLANATION|\*\(correct\)\*", open_document, re.M
    )
    assert (
        "\n".join(f"{i}. {label}" for i, label in enumerate(displayed, 1))
        in open_document
    )

    answer = QuestionAnswer(
        kind="ask" if tool == "ask_user_question" else "quiz",
        question_text="Pick all that apply",
        dont_know=False,
        options=[
            OptionSnapshot(index=i, label=label) for i, label in enumerate(displayed, 1)
        ],
        answers=[OptionAnswer(index=1, label=displayed[0], value=displayed[0])],
        answered_at="now",
    )
    answered_document = side_chat_lesson_document(
        [posed, new_answer_result(question_calls_of([posed])[0], answer)]
    )
    assert not re.search(r"^- [A-Z]\. ", answered_document, re.M)
    assert f"- {displayed[0]} *(chosen by the learner)*" in answered_document


def test_answered_question_includes_the_full_answer_verdict_and_confidence():
    entries = [question()]
    document = side_chat_lesson_document([*entries, answered(entries)])
    assert document == "\n\n".join(
        [
            "### Probe (answered)",
            "**Q:** Pick a number",
            "- 4 *(chosen by the learner)*\n- 1 *(correct)*",
            "Verdict: incorrect.",
            "The learner's stated confidence: 70%.",
            "*The learner's notes:* my thinking",
            "**Explanation shown to the learner:** secret explanation",
            "**The teacher's committed answer, shown to the learner:** the key",
        ]
    )
    assert "OPEN question" not in document


def test_compacted_lesson_omits_summary_starts_at_kept_entry_and_preserves_earlier_open_question():
    pending = question()
    kept = MarkerEntry(marker_type="plan-block", content="private plan")
    entries = [UserEntry(text="old learner"), prose("old teacher"), pending, kept]
    marker = new_compaction_marker(
        "PRIVATE SUMMARY WITH ANSWERS", kept, pending, 10000, "fake"
    )
    entries += [marker]
    document = side_chat_lesson_document(entries)
    assert document.startswith(
        "### Earlier session history\n\nEarlier history is omitted after compaction; its private summary is not supplied to the helper."
    )
    assert "Pick a number" in document
    for hidden in (
        "PRIVATE SUMMARY",
        "old learner",
        "old teacher",
        "private plan",
        "secret explanation",
    ):
        assert hidden not in document


def test_lesson_includes_delivered_send_to_user_prose_but_excludes_failed_outputs_and_tool_traffic():
    entries = [
        UserEntry(text="  "),
        prose("  ", id="empty"),
        prose(),
        AssistantEntry(
            parts=[
                ToolCallPart(
                    tool_name="send_to_user",
                    tool_call_id="sent",
                    arguments={"message": "Delivered"},
                ),
                ToolCallPart(
                    tool_name="send_to_user",
                    tool_call_id="failed",
                    arguments={"message": "Hidden"},
                ),
            ]
        ),
        ToolResultEntry(
            tool_call_id="failed",
            tool_name="send_to_user",
            text="Failure",
            is_error=True,
        ),
        ToolResultEntry(tool_call_id="files", tool_name="ls", text="secret files"),
        AssistantEntry(
            parts=[
                ToolCallPart(
                    tool_name="send_to_user",
                    tool_call_id="aborted",
                    arguments={"message": "Aborted output"},
                )
            ],
            stop_reason="aborted",
        ),
    ]
    assert (
        side_chat_lesson_document(entries)
        == "### Teacher\n\nTeacher\n\n### Teacher\n\nDelivered"
    )


def test_model_turns_replay_stopped_failed_and_per_exchange_extras():
    first_user = SideExchange(role="user", text="why", quotes=["highlight"])
    last_user = SideExchange(role="user", text="help")
    thread = SideThread(
        id="side_first",
        anchor=SideAnchor(entry_id="first", block_text="passage"),
        messages=[
            first_user,
            SideExchange(role="assistant", text="partial", stopped=True),
            SideExchange(role="user", text="again"),
            SideExchange(role="assistant", text="failed partial", error="failure"),
            last_user,
        ],
    )
    assert side_chat_lesson_instructions("base", "lesson") == (
        "base\n\n---\n\n<lesson>\nlesson\n</lesson>"
    )
    turns = side_chat_model_turns(
        thread,
        " draft ",
        exchange_extras={
            first_user.id: "Learner's current working (not submitted):\nold"
        },
    )
    assert (
        turns[0].text
        == "The learner opened this side question on the following passage of the lesson:\n\n<passage>\npassage\n</passage>\n\nThe learner highlighted:\n\n<quote>\nhighlight\n</quote>\n\nSide question: why\n\nLearner's current working (not submitted):\nold"
    )
    assert turns[1].text == "partial\n\n(The learner stopped this answer here.)"
    assert turns[3].text == "failed partial\n\n(This answer failed before it finished.)"
    assert (
        turns[-1].text
        == "Side question: help\n\nLearner's current working (not submitted):\ndraft"
    )
    assert all("<lesson>" not in turn.text for turn in turns)


@pytest.mark.parametrize(
    ("raw", "error"),
    [
        (None, "body must be an object"),
        ({"request_id": "!"}, "requestId is invalid"),
        ({"working": "x" * 8001}, "working is invalid or too long"),
        ({"working": None}, "working is invalid or too long"),
        ({"retry": True}, "retry needs a valid threadId"),
        ({"text": " "}, "text must be a non-empty string"),
        ({"text": "x" * 8001}, "text exceeds 8000 characters"),
        ({"text": "🧪" * 4001}, "text exceeds 8000 characters"),
        ({"text": "hi", "quotes": [2]}, "quotes must be an array of strings"),
        ({"text": "hi", "quotes": ["q"] * 6}, "at most 5 quotes per question"),
        ({"text": "hi", "thread_id": "!"}, "threadId is invalid"),
        ({"text": "hi"}, "either threadId or anchor is required"),
        (
            {"text": "hi", "share_with_tutor": "no"},
            "share_with_tutor must be a boolean",
        ),
        ({"text": "hi", "anchor": False}, "anchor must be an object"),
        ({"text": "hi", "anchor": {}}, "anchor.messageId is invalid"),
    ],
)
def test_input_limits_and_error_texts_match_learnharness(raw, error):
    with pytest.raises(SideChatInputError) as failure:
        parse_side_ask_input(raw)
    assert str(failure.value) == error


def test_input_clips_quotes_trims_empty_quotes_and_ignores_client_anchor_text():
    input = parse_side_ask_input(
        {
            "text": " hi ",
            "quotes": [" ", "x" * 4001],
            "anchor": {"entry_id": "first", "block_text": "untrusted"},
            "request_id": "req",
        }
    )
    assert input.quotes == ["x" * 4000 + "…"] and input.text == "hi"
    assert input.anchor == SideAnchor(entry_id="first")
    assert parse_side_ask_input(
        {"thread_id": "side_first", "retry": True, "text": 9, "quotes": False}
    ).retry


@asynccontextmanager
async def side_context(tmp_path: Path, model):
    async with turn_service_context(tmp_path, model) as (turns, session_id):
        notifications = []

        async def before_ask(session_id):
            if task := turns.runtimes.get(session_id).compaction:
                await asyncio.shield(task)

        service = SideChatService(
            turns.sessions_store,
            turns.entries_store,
            SideChatsStore(turns.sessions_store.database),
            turns.settings_store,
            turns.resolver_service,
            turns.provider_policy,
            tmp_path,
            before_ask,
            notifications.append,
            lambda sid: turns.runtimes.get(sid).lock,
        )
        await turns.entries_store.append(session_id, [prose()])
        try:
            yield service, turns, session_id, notifications
        finally:
            await service.close()


def ask_input(**kwargs):
    return SideAskInput(anchor=SideAnchor(entry_id="first"), text="Why?", **kwargs)


async def finish(service, session_id, thread):
    assert isinstance(thread, SideThread), thread
    await asyncio.wait_for(service.settled(session_id, thread.id), 3)
    return (await service.side_chats_store.list(session_id))[0]


def test_store_reads_threads_with_exchanges_in_one_query_keeping_empty_threads(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(tmp_path, scripted(tmp_path, [])) as (
            service,
            _,
            session_id,
            _,
        ):
            store = service.side_chats_store
            first = SideThread(id="a", anchor=SideAnchor(entry_id="first"))
            empty = SideThread(id="b", anchor=SideAnchor(entry_id="second"))
            await store.append(session_id, first, SideExchange(role="user", text="Q"))
            await store.append(session_id, empty, None)
            await store.append(
                session_id, first, SideExchange(role="assistant", text="A", error="x")
            )
            statements = []
            async with store.database.read() as connection:
                await connection.set_trace_callback(statements.append)
            threads = await store.list(session_id)
            empty_thread = await store.get(session_id, "b")
            missing = [await store.get("other", "a"), await store.get(session_id, "c")]
            assert len(statements) == 4
            assert [t.id for t in threads] == ["a", "b"]
            assert [(m.role, m.text, m.error) for m in threads[0].messages] == [
                ("user", "Q", None),
                ("assistant", "A", "x"),
            ]
            assert threads[1].messages == [] and empty_thread == threads[1]
            assert missing == [None, None]
            imported = SideThread(id="imported", anchor=SideAnchor(entry_id="first"))
            await store.append(session_id, imported, None)
            by_segment = [
                await store.for_segment(session_id, "first"),
                await store.for_segment(session_id, "second"),
            ]
            assert [thread and thread.id for thread in by_segment] == ["a", "b"]
            assert await store.for_segment("other", "first") is None
            async with store.database.read() as connection:
                async with connection.execute(
                    "SELECT payload FROM sync_log WHERE entity = 'side_exchange' "
                    "ORDER BY change_seq"
                ) as cursor:
                    row = await cursor.fetchone()
                    assert row is not None
                    payload = json.loads(row[0])
            question = threads[0].messages[0]
            assert payload == {
                "id": question.id,
                "thread_id": "a",
                "session_id": session_id,
                "role": "user",
                "text": "Q",
                "quotes": [],
                "images": [],
                "model": None,
                "request_id": None,
                "stopped": False,
                "error": None,
                "created_at": question.created_at.isoformat(),
            }

    asyncio.run(scenario())


def test_ask_creates_one_thread_per_segment_and_followup_joins_it(tmp_path: Path):
    async def scenario():
        model = scripted(
            tmp_path,
            [
                {"role": "sideQuestion", "text": "one"},
                {"role": "sideQuestion", "text": "two"},
            ],
        )
        async with side_context(tmp_path, model) as (
            service,
            turns,
            session_id,
            notifications,
        ):
            thread = await finish(
                service, session_id, await service.ask(session_id, ask_input())
            )
            assert thread.id == "side_first" and thread.anchor.block_text == "Teacher"
            thread = await finish(
                service, session_id, await service.ask(session_id, ask_input())
            )
            assert [m.text for m in thread.messages] == ["Why?", "one", "Why?", "two"]
            assert len(await service.side_chats_store.list(session_id)) == 1
            usage = await turns.usage_store.list(session_id)
            assert len(usage) == 2 and all(row.role == "sideQuestion" for row in usage)
            usage_ids = {row.request_id for row in usage}
            assert len(usage_ids) == 2
            assert usage_ids.isdisjoint(message.id for message in thread.messages)
            assert len(notifications) == 4

    asyncio.run(scenario())


def test_send_to_main_is_set_by_the_first_ask_and_changed_only_by_the_toggle(
    tmp_path: Path,
):
    async def scenario():
        gate = asyncio.Event()

        async def stream(messages, info):
            yield "answer"
            await gate.wait()

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            _,
            session_id,
            notifications,
        ):
            thread = await service.ask(session_id, ask_input(share_with_tutor=False))
            assert isinstance(thread, SideThread) and not thread.share_with_tutor
            notifications.clear()
            updated = await service.set_share_with_tutor(session_id, thread.id, True)
            assert isinstance(updated, SideThread) and updated.share_with_tutor
            assert notifications == [session_id]
            await service.set_share_with_tutor(session_id, thread.id, False)
            gate.set()
            thread = await finish(service, session_id, thread)
            assert not thread.share_with_tutor and len(thread.messages) == 2
            thread = await finish(
                service, session_id, await service.ask(session_id, ask_input())
            )
            assert not thread.share_with_tutor and len(thread.messages) == 4
            assert not (await service.snapshot(session_id))[0].share_with_tutor
            for missing in (("missing", thread.id), (session_id, "missing")):
                refused = await service.set_share_with_tutor(*missing, True)
                assert isinstance(refused, SideChatRefused) and refused.status == 404

    asyncio.run(scenario())


def test_repeated_request_id_reattaches_without_answering_twice_and_concurrent_ask_gets_409(
    tmp_path: Path,
):
    async def scenario():
        gate = asyncio.Event()
        calls = []

        async def stream(messages, info):
            calls.append(messages)
            await gate.wait()
            yield "done"

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            _,
            session_id,
            _,
        ):
            thread = await service.ask(session_id, ask_input(request_id="request"))
            duplicate = await service.ask(session_id, ask_input(request_id="request"))
            assert isinstance(duplicate, SideThread) and len(duplicate.messages) == 1
            conflict = await service.ask(session_id, ask_input())
            assert isinstance(conflict, SideChatRefused) and conflict.status == 409
            gate.set()
            await finish(service, session_id, thread)
            duplicate = await service.ask(session_id, ask_input(request_id="request"))
            assert (
                isinstance(duplicate, SideThread)
                and len(duplicate.messages) == 2
                and len(calls) == 1
            )

    asyncio.run(scenario())


def test_stop_keeps_partial_text_and_live_snapshot_and_stream_reattach(tmp_path: Path):
    async def scenario():
        sent = asyncio.Event()

        async def stream(messages, info):
            yield "partial"
            yield " answer"
            sent.set()
            await asyncio.Event().wait()

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            _,
            session_id,
            _,
        ):
            thread = await service.ask(session_id, ask_input())
            assert isinstance(thread, SideThread)
            events = await service.stream(session_id, thread.id)
            assert not isinstance(events, SideChatRefused)
            assert (await anext(events)).type == "thread"
            while True:
                event = await asyncio.wait_for(anext(events), 2)
                if event.text:
                    break
            await sent.wait()
            snapshots = await service.snapshot(session_id)
            assert snapshots[0].messages[-1].pending and snapshots[0].messages[-1].text
            await events.aclose()
            replay = await service.stream(session_id, thread.id)
            assert not isinstance(replay, SideChatRefused)
            assert (await anext(replay)).type == "thread"
            assert (await anext(replay)).text
            assert service.stop(session_id, thread.id)
            saved = await finish(service, session_id, thread)
            assert saved.messages[-1].stopped and saved.messages[-1].text.startswith(
                "partial"
            )
            assert [event.type async for event in replay][-1] == "done"
            assert not service.stop(session_id, thread.id)

    asyncio.run(scenario())


def test_retry_reanswers_failed_answer_and_preserves_failure_evidence(tmp_path: Path):
    async def scenario():
        requests = []

        async def stream(messages, info):
            requests.append(messages)
            if len(requests) == 1:
                yield "failed partial"
                raise RuntimeError("failure")
            yield "success"

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            _,
            session_id,
            _,
        ):
            thread = await finish(
                service, session_id, await service.ask(session_id, ask_input())
            )
            assert thread.messages[-1].error == "failure"
            thread = await finish(
                service,
                session_id,
                await service.ask(
                    session_id, SideAskInput(thread_id=thread.id, retry=True)
                ),
            )
            assert [m.text for m in thread.messages] == [
                "Why?",
                "failed partial",
                "success",
            ]
            assert not any("failed partial" in str(message) for message in requests[1])
            refused = await service.ask(
                session_id, SideAskInput(thread_id=thread.id, retry=True)
            )
            assert isinstance(refused, SideChatRefused) and refused.reason == {
                "error": "Nothing to retry"
            }

    asyncio.run(scenario())


def test_oversized_lesson_is_refused_and_unknown_context_limit_skips_check(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(
            tmp_path, scripted(tmp_path, [{"text": "fine", "role": "sideQuestion"}])
        ) as (service, _, session_id, _):
            resolve = service.resolver_service.resolve

            async def limited(role, session=None):
                resolved = await resolve(role, session)
                resolved.context_limit = 128
                return resolved

            service.resolver_service.resolve = limited
            refusal = await service.ask(session_id, ask_input())
            assert (
                isinstance(refusal, SideChatRefused)
                and refusal.status == 400
                and refusal.reason == {"error": SIZE_ERROR}
            )
            assert await service.side_chats_store.list(session_id) == []
            service.resolver_service.resolve = resolve
            await finish(
                service, session_id, await service.ask(session_id, ask_input())
            )

    asyncio.run(scenario())


def test_helper_has_lesson_tools_and_uses_the_session_model_and_side_question_role(
    tmp_path: Path,
):
    async def scenario():
        seen = []

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            assert {tool.name for tool in info.function_tools} == {
                "read_lesson",
                "read_side_history",
            }
            assert info.output_tools == []
            assert info.model_request_parameters.native_tools == []
            assert script_role.get() == "sideQuestion"
            assert info.model_request_parameters.thinking == "medium"
            seen.extend(messages)
            yield "answer"

        async with side_context(
            tmp_path,
            FunctionModel(stream_function=stream, profile={"supports_thinking": True}),
        ) as (
            service,
            turns,
            session_id,
            _,
        ):
            from verstehen.store.settings import ModelPick

            found = await turns.resolver_service.accounts_service.find("fake")
            assert found is not None and isinstance(found[1], FakeAccountAdapter)
            found[1].models_by_id["fake-claude"] = found[1].models_by_id["fake"]

            async def wrong_model(messages, info):
                raise AssertionError(
                    "Used the global model instead of the session model"
                )
                yield ""

            found[1].models_by_id["fake"] = FunctionModel(stream_function=wrong_model)
            await turns.sessions_store.update(
                session_id,
                pick=ModelPick(
                    account="fake", model="fake-claude", thinking_level="medium"
                ),
            )
            finished = await finish(
                service,
                session_id,
                await service.ask(session_id, ask_input(working="my draft")),
            )
            assert finished.messages[-1].error is None, finished.messages[-1].error
            assert any(
                isinstance(part, UserPromptPart)
                and "Learner's current working (not submitted):\nmy draft"
                in str(part.content)
                for message in seen
                for part in message.parts
            )

    asyncio.run(scenario())


def test_deleting_session_stops_live_side_answers_and_removes_threads(tmp_path: Path):
    async def scenario():
        running = asyncio.Event()

        async def stream(messages, info):
            running.set()
            yield "partial"
            await asyncio.Event().wait()

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            turns,
            session_id,
            _,
        ):
            thread = await service.ask(session_id, ask_input())
            assert isinstance(thread, SideThread)
            await running.wait()
            sessions = session_service_for(turns)
            sessions.side_chat_service = service
            assert await sessions.delete(session_id) is None
            await service.settled(session_id, thread.id)
            assert not service.runs
            assert await service.side_chats_store.list(session_id) == []
            assert await turns.usage_store.list(session_id) == []

    asyncio.run(scenario())


def test_ask_waits_for_running_compaction_before_reading_lesson(tmp_path: Path):
    async def scenario():
        gate = asyncio.Event()
        async with side_context(
            tmp_path, scripted(tmp_path, [{"text": "done", "role": "sideQuestion"}])
        ) as (service, turns, session_id, _):
            runtime = turns.runtimes.get(session_id)

            async def compact():
                await gate.wait()

            runtime.compaction = asyncio.create_task(compact())
            asking = asyncio.create_task(service.ask(session_id, ask_input()))
            await asyncio.sleep(0)
            assert not asking.done() and not service.runs
            gate.set()
            await finish(service, session_id, await asking)

    asyncio.run(scenario())


def test_side_instructions_use_exact_fragments_and_only_shared_enabled_overrides(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(tmp_path, scripted(tmp_path, [])) as (service, _, _, _):
            keys = (
                "side-chat/00-base.md",
                "shared/10-voice.md",
                "shared/15-accuracy.md",
                "shared/40-formatting.md",
                "side-chat/90-style.md",
            )
            assert await compose_side_chat_instructions(
                service.settings_store, tmp_path
            ) == "\n\n---\n\n".join(
                (PROMPTS_DIR / key).read_text().strip() for key in keys
            )
            for key, text in ((keys[0], "SIDE OVERRIDE"), (keys[1], "SHARED OVERRIDE")):
                path = tmp_path / "prompts" / key
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            secret = tmp_path / "secret.md"
            secret.write_text("SECRET SYMLINK")
            (tmp_path / "prompts" / keys[4]).symlink_to(secret)
            await service.settings_store.set(
                "agent.prompts",
                {keys[0]: True, keys[1]: True, keys[4]: True},
            )
            instructions = await compose_side_chat_instructions(
                service.settings_store, tmp_path, service.prompt_edit_lock
            )
            assert instructions.startswith("SIDE OVERRIDE\n\n---\n\nSHARED OVERRIDE")
            assert "SECRET SYMLINK" not in instructions
            assert instructions.endswith((PROMPTS_DIR / keys[4]).read_text().strip())

            await service.settings_store.set("agent.prompts", {keys[1]: True})
            disabled_side = await compose_side_chat_instructions(
                service.settings_store, tmp_path, service.prompt_edit_lock
            )
            assert disabled_side.startswith((PROMPTS_DIR / keys[0]).read_text().strip())
            assert "SHARED OVERRIDE" in disabled_side

    asyncio.run(scenario())


def test_stop_before_helper_starts_saves_an_empty_stopped_answer_without_usage(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(tmp_path, scripted(tmp_path, [])) as (
            service,
            turns,
            session_id,
            _,
        ):
            thread = await service.ask(session_id, ask_input())
            assert isinstance(thread, SideThread)
            service.stop(session_id, thread.id)
            service.stop(session_id, thread.id)
            saved = await finish(service, session_id, thread)
            assert saved.messages[-1].stopped and saved.messages[-1].text == ""
            assert await turns.usage_store.list(session_id) == []

    asyncio.run(scenario())


def test_unadmitted_helper_answer_records_no_usage_and_can_be_retried(tmp_path: Path):
    async def scenario():
        async with side_context(tmp_path, scripted(tmp_path, [])) as (
            service,
            turns,
            session_id,
            _,
        ):

            async def refuse(purpose, account):
                assert purpose == "foreground"
                return False

            service.provider_policy.admit = refuse
            saved = await finish(
                service, session_id, await service.ask(session_id, ask_input())
            )
            assert (
                saved.messages[-1].error
                == "Provider policy does not allow side questions"
            )
            assert await turns.usage_store.list(session_id) == []

    asyncio.run(scenario())


def test_side_answers_do_not_consume_the_teachers_fake_script(tmp_path: Path):
    async def scenario():
        from pydantic_ai import Agent

        model = scripted(
            tmp_path,
            [
                {"role": "teacher", "text": "teacher"},
                {"role": "sideQuestion", "text": "helper"},
            ],
        )
        async with side_context(tmp_path, model) as (service, _, session_id, _):
            saved = await finish(
                service, session_id, await service.ask(session_id, ask_input())
            )
            assert saved.messages[-1].text == "helper"
            async with Agent(model).run_stream("lesson") as result:
                assert await result.get_output() == "teacher"

    asyncio.run(scenario())


def test_quote_and_anchor_clipping_drop_an_incomplete_surrogate_pair():
    from verstehen.sidechat.inputs import clip

    text = "x" * 3999 + "🧪"
    input = parse_side_ask_input(
        {"text": "why", "thread_id": "side_first", "quotes": [text]}
    )
    assert input.quotes == ["x" * 3999 + "…"]
    assert clip(text, 4000, ellipsis=False) == "x" * 3999
    assert "🧪" in clip("x" * 3998 + "🧪", 4000)


def test_request_id_is_scoped_to_its_thread_across_teaching_segments(tmp_path: Path):
    async def scenario():
        model = scripted(
            tmp_path,
            [
                {"role": "sideQuestion", "text": "first answer"},
                {"role": "sideQuestion", "text": "second answer"},
            ],
        )
        async with side_context(tmp_path, model) as (service, turns, session_id, _):
            await finish(
                service,
                session_id,
                await service.ask(session_id, ask_input(request_id="same-request")),
            )
            await turns.entries_store.append(
                session_id, [UserEntry(text="next"), prose(id="second")]
            )
            thread = await service.ask(
                session_id,
                SideAskInput(
                    anchor=SideAnchor(entry_id="second"),
                    text="Second question",
                    request_id="same-request",
                ),
            )
            assert isinstance(thread, SideThread)
            await service.settled(session_id, thread.id)
            threads = await service.side_chats_store.list(session_id)
            assert len(threads) == 2 and all(
                len(item.messages) == 2 for item in threads
            )
            assert threads[1].messages[0].text == "Second question"
            assert threads[1].messages[-1].text == "second answer"

    asyncio.run(scenario())


def test_practice_markers_and_problem_calls_define_side_segments():
    entries = [
        UserEntry(entry_id="u1", text="Start practice."),
        AssistantEntry(
            entry_id="a1",
            parts=[
                ToolCallPart(
                    tool_call_id="prob_1",
                    tool_name="problem",
                    arguments={
                        "mode": "recall",
                        "statement": "Differentiate $x^3$.",
                        "modelSolution": "$3x^2$",
                    },
                )
            ],
        ),
        ToolResultEntry(
            entry_id="r1",
            tool_call_id="prob_1",
            tool_name="problem",
            text=PROBLEM_ACK_TEXT,
        ),
        new_thinking_message("prob_1", "Power rule gives $3x^2$."),
        AssistantEntry(
            entry_id="a2",
            parts=[
                ToolCallPart(
                    tool_call_id="conc_1",
                    tool_name="conclude",
                    arguments={"outcome": "solved", "verdict": "Spot on."},
                ),
                TextPart(text="Nice work on the power rule."),
            ],
        ),
        ToolResultEntry(
            entry_id="r2",
            tool_call_id="conc_1",
            tool_name="conclude",
            text=CONCLUDE_ACK_TEXT,
        ),
        new_next_message(),
        AssistantEntry(
            entry_id="a3",
            parts=[
                ToolCallPart(
                    tool_call_id="prob_2",
                    tool_name="problem",
                    arguments={
                        "mode": "recall",
                        "statement": "Differentiate $e^{2x}$.",
                        "modelSolution": "$2e^{2x}$",
                    },
                )
            ],
        ),
        ToolResultEntry(
            entry_id="r3",
            tool_call_id="prob_2",
            tool_name="problem",
            text=PROBLEM_ACK_TEXT,
        ),
    ]
    segments = side_segments(entries)
    assert segments.by_entry == {"a1": "a1", "a2": "a2", "a3": "a3"}
    assert segments.entry_points == {"a1": "a1", "a2": "a2", "a3": "a3"}
    assert segments.current == "a3"


def test_side_chat_lesson_document_redacts_open_problem_and_reveals_on_conclude():
    entries = [
        UserEntry(entry_id="u1", text="Give me a problem."),
        AssistantEntry(
            entry_id="a1",
            parts=[
                ToolCallPart(
                    tool_call_id="prob_1",
                    tool_name="problem",
                    arguments={
                        "mode": "recall",
                        "statement": "Compute $\\frac{d}{dx}(x^2 + 5x)$.",
                        "modelSolution": "SECRET_SOLUTION_2X_PLUS_5",
                    },
                )
            ],
        ),
        ToolResultEntry(
            entry_id="r1",
            tool_call_id="prob_1",
            tool_name="problem",
            text=PROBLEM_ACK_TEXT,
        ),
    ]
    open_doc = side_chat_lesson_document(entries)
    assert (
        "### OPEN problem — the learner is working on it now (its solution is hidden from you)\n\n"
        "Compute $\\frac{d}{dx}(x^2 + 5x)$."
    ) in open_doc
    assert "SECRET_SOLUTION_2X_PLUS_5" not in open_doc

    thinking = new_thinking_message("prob_1", "Is the derivative of $x^2$ just $2x$?")
    compacted = [
        *entries,
        thinking,
        new_compaction_marker(
            "Summary mentioning SECRET_SOLUTION_2X_PLUS_5.",
            thinking,
            entries[-1],
            100,
            "m",
        ),
    ]
    compacted_doc = side_chat_lesson_document(compacted)
    assert compacted_doc.index("### Earlier session history") < compacted_doc.index(
        "### OPEN problem"
    )
    assert "SECRET_SOLUTION_2X_PLUS_5" not in compacted_doc
    assert (
        "### Learner (notes on the problem)\n\nIs the derivative of $x^2$ just $2x$?"
        in compacted_doc
    )

    concluded = [
        *entries,
        new_thinking_message("prob_1", "It is $2x + 5$."),
        AssistantEntry(
            entry_id="a2",
            parts=[
                ToolCallPart(
                    tool_call_id="conc_1",
                    tool_name="conclude",
                    arguments={
                        "outcome": "solvedWithHints",
                        "verdict": "Clean application of linearity and power rule.",
                    },
                )
            ],
        ),
        ToolResultEntry(
            entry_id="r2",
            tool_call_id="conc_1",
            tool_name="conclude",
            text=CONCLUDE_ACK_TEXT,
        ),
    ]
    concluded_doc = side_chat_lesson_document(concluded)
    assert "### OPEN problem" not in concluded_doc
    assert "### Problem\n\nCompute $\\frac{d}{dx}(x^2 + 5x)$." in concluded_doc
    assert (
        "### Concluded\n\n"
        "**Solved with hints.** Clean application of linearity and power rule.\n\n"
        "> **Model solution**\n>\n"
        "> SECRET_SOLUTION_2X_PLUS_5"
    ) in concluded_doc

    dismissed = [
        *entries,
        new_problem_dismissed_marker("prob_1"),
        *concluded_by_dismissal_pair("prob_1"),
    ]
    dismissed_doc = side_chat_lesson_document(dismissed)
    assert "### Concluded\n\nThe learner skipped this problem." in dismissed_doc
    assert "SECRET_SOLUTION_2X_PLUS_5" not in dismissed_doc


def test_side_entry_points_scan_failed_outputs_once_however_long_the_session(
    monkeypatch: pytest.MonkeyPatch,
):
    from verstehen.sidechat import segments

    calls = []
    real = segments.failed_output_call_ids
    monkeypatch.setattr(
        segments,
        "failed_output_call_ids",
        lambda entries: calls.append(1) or real(entries),
    )
    entries = [
        item
        for number in range(50)
        for item in (
            UserEntry(text=f"question {number}"),
            AssistantEntry(parts=[TextPart(text=f"answer {number}")]),
        )
    ]
    points = segments.side_entry_points(entries)
    assert len(points) == 50
    assert len(calls) == 1


def test_open_question_with_json_string_arguments_is_shown_and_lettered():
    call = AssistantEntry(
        entry_id="open",
        parts=[
            ToolCallPart(
                tool_name="ask_user_question",
                tool_call_id="q",
                arguments=json.dumps(
                    {
                        "question": "Pick",
                        "options": [{"label": "Mercury"}, {"label": "Venus"}],
                    }
                ),
            )
        ],
    )
    document = side_chat_lesson_document([call])
    assert "**Q:** Pick" in document and "- A. Mercury\n- B. Venus" in document


def test_helper_sends_the_first_text_at_once_then_coalesces_every_25_ms(
    tmp_path: Path,
):
    async def scenario():
        async def stream(messages: list[ModelMessage], info: AgentInfo):
            for chunk in ("Hel", "lo ", "there"):
                yield chunk

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            _,
            session_id,
            _,
        ):
            finished = await finish(
                service,
                session_id,
                await service.ask(session_id, ask_input()),
            )
            assert finished.messages[-1].error is None, finished.messages[-1].error
            assert finished.messages[-1].text == "Hello there"

    asyncio.run(scenario())


def test_coalesced_text_flushes_first_update_now_and_the_rest_after_the_cooldown():
    async def scenario():
        sent: list[str] = []
        coalesced = CoalescedText(sent.append)
        coalesced.push("a")
        assert sent == ["a"]
        coalesced.push("ab")
        coalesced.push("abc")
        assert sent == ["a"]
        await asyncio.sleep(TEXT_COOLDOWN_SECONDS * 3)
        assert sent == ["a", "abc"]
        coalesced.push("abcd")
        assert sent == ["a", "abc", "abcd"]
        coalesced.push("abcde")
        coalesced.flush()
        assert sent[-1] == "abcde" and coalesced.timer is None
        await asyncio.sleep(TEXT_COOLDOWN_SECONDS * 3)
        assert sent == ["a", "abc", "abcd", "abcde"]

    asyncio.run(scenario())


def test_side_chat_freezes_lesson_in_instructions_and_appends_deltas_and_working(
    tmp_path: Path,
):
    async def scenario():
        calls: list[tuple[str, list[str]]] = []

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            texts = [
                str(part.content)
                for message in messages
                for part in message.parts
                if isinstance(part, UserPromptPart)
            ]
            calls.append((info.instructions or "", texts))
            yield f"answer {len(calls)}"

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            turns,
            session_id,
            _,
        ):
            thread = await finish(
                service,
                session_id,
                await service.ask(session_id, ask_input(working="first draft")),
            )
            await turns.entries_store.append(
                session_id,
                [
                    UserEntry(text="New learner input"),
                    prose("Second teacher paragraph", "second"),
                ],
            )
            await finish(
                service,
                session_id,
                await service.ask(
                    session_id,
                    SideAskInput(
                        thread_id=thread.id, text="Follow-up?", working="second draft"
                    ),
                ),
            )
            compacted = new_compaction_marker(
                "summary",
                prose("Teacher", "first"),
                prose("Second teacher paragraph", "second"),
                100,
                "fake",
            )
            await turns.entries_store.append(session_id, [compacted])
            await finish(
                service,
                session_id,
                await service.ask(
                    session_id,
                    SideAskInput(thread_id=thread.id, text="After compaction?"),
                ),
            )

        first_instructions, first_users = calls[0]
        second_instructions, second_users = calls[1]
        third_instructions, third_users = calls[2]
        assert "<lesson>\n### Teacher\n\nTeacher\n</lesson>" in first_instructions
        assert second_instructions == first_instructions
        assert len(first_users) == 1 and "<lesson>" not in first_users[0]
        assert "first draft" in first_users[0]
        assert second_users[0] == first_users[0]
        assert "<lesson-update>" in second_users[1]
        assert "Second teacher paragraph" in second_users[1]
        assert "second draft" in second_users[1]
        assert third_instructions != second_instructions
        assert "Second teacher paragraph" in third_instructions
        assert "<lesson-update>" not in third_users[-1]

    asyncio.run(scenario())


def test_side_chat_streams_the_preamble_then_executes_the_tool_and_saves_the_final_answer(
    tmp_path: Path,
):
    async def scenario():
        requests = []
        working = asyncio.Event()
        release = asyncio.Event()

        async def research() -> str:
            working.set()
            await release.wait()
            return "Research evidence."

        async def stream(messages, info):
            requests.append(messages)
            if len(requests) == 1:
                yield "I'll check that."
                yield {
                    0: DeltaToolCall(
                        name="research", json_args="{}", tool_call_id="read"
                    )
                }
            else:
                assert any(
                    isinstance(part, ToolReturnPart)
                    and part.content == "Research evidence."
                    for message in messages
                    for part in message.parts
                )
                yield "Here is "
                yield "the explanation."

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            _,
            sid,
            _,
        ):
            service.job_tools = lambda *_: (Tool[None](research),)
            thread = await service.ask(sid, ask_input())
            assert isinstance(thread, SideThread)
            await asyncio.wait_for(working.wait(), 3)
            events = await service.stream(sid, thread.id)
            assert not isinstance(events, SideChatRefused)
            assert (await anext(events)).type == "thread"
            assert (await anext(events)).text == "I'll check that."
            release.set()
            updates = [event async for event in events]
            assert updates[-1].type == "done"
            assert "Here is the explanation." in [event.text for event in updates]
            saved = await finish(service, sid, thread)
            assert (
                len(requests) == 2
                and saved.messages[-1].text == "Here is the explanation."
            )

    asyncio.run(scenario())


def test_retry_keeps_the_typed_question_and_its_worker_owner_after_live_speech(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    async def scenario():
        typed = asyncio.Event()
        release = asyncio.Event()
        requests = 0

        async def research(*args, **kwargs) -> ResearchResult:
            return ResearchResult(brief="Research evidence.")

        monkeypatch.setattr("verstehen.jobs.runner.run_researcher", research)

        async def stream(messages, info):
            nonlocal requests
            requests += 1
            if requests == 1:
                typed.set()
                await release.wait()
                raise RuntimeError("Typed answer failed")
            if requests == 2:
                prompt = str(messages[-1])
                assert "Why?" in prompt and "Unrelated speech" not in prompt
                yield {
                    0: DeltaToolCall(
                        name="research",
                        json_args='{"question":"Explain the concept"}',
                        tool_call_id="read",
                    )
                }
            else:
                assert any(
                    isinstance(part, ToolReturnPart) and part.tool_name == "research"
                    for message in messages
                    for part in message.parts
                )
                yield "Retry completed"

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            turns,
            sid,
            _,
        ):
            runner = turns.job_runner
            settings = await runner.settings_store.read()
            settings.tools.research = True
            settings.models.cheap = settings.models.strong
            await runner.settings_store.write(settings)
            service.job_tools = lambda session_id, question_id, accepts_images: (
                side_job_tools(
                    runner,
                    service.side_chats_store,
                    session_id,
                    question_id,
                    accepts_images,
                )
            )
            thread = await service.ask(sid, ask_input())
            assert isinstance(thread, SideThread)
            original = thread.messages[0].id
            await asyncio.wait_for(typed.wait(), 3)
            await service.save_live(
                await service.prepare_live(sid), [("user", "Unrelated speech")]
            )
            release.set()
            failed = await finish(service, sid, thread)
            assert failed.messages[-1].request_id == original
            assert failed.messages[-1].error == "Typed answer failed"
            retried = await finish(
                service,
                sid,
                await service.ask(sid, SideAskInput(thread_id=thread.id, retry=True)),
            )
            assert retried.messages[-1].text == "Retry completed"
            [job] = await runner.jobs_store.list(sid)
            assert job.status == "done"
            assert side_job_question(job.tool_call_id) == original

    asyncio.run(scenario())


@pytest.mark.parametrize("legacy_link", [False, True])
def test_retry_keeps_the_live_question_across_failures_and_deduplicates_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, legacy_link: bool
):
    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()
        retry_release = asyncio.Event()
        requests = 0

        async def research(*args, **kwargs):
            return ResearchResult(brief="Research evidence.")

        monkeypatch.setattr("verstehen.jobs.runner.run_researcher", research)

        async def stream(messages, info):
            nonlocal requests
            requests += 1
            if requests == 1:
                yield "An earlier typed answer"
                return
            if requests <= 5:
                prompt = str(messages[-1])
                assert (
                    "Live consultation" in prompt and "Unrelated speech" not in prompt
                )
            if requests == 2:
                started.set()
                await release.wait()
            if requests <= 4:
                raise RuntimeError("Consultation failed")
            if requests == 5:
                yield {
                    0: DeltaToolCall(
                        name="research",
                        json_args='{"question":"Explain the concept"}',
                        tool_call_id="read",
                    )
                }
            else:
                yield "Live consultation answered"

        async with side_context(tmp_path, FunctionModel(stream_function=stream)) as (
            service,
            turns,
            sid,
            _,
        ):
            runner = turns.job_runner
            settings = await runner.settings_store.read()
            settings.tools.research = True
            settings.models.cheap = settings.models.strong
            await runner.settings_store.write(settings)
            service.job_tools = lambda session_id, question_id, accepts_images: (
                side_job_tools(
                    runner,
                    service.side_chats_store,
                    session_id,
                    question_id,
                    accepts_images,
                )
            )
            answer = service.answer

            async def hold_first_retry(session_id, thread, run, *args, **kwargs):
                if run.request_id == "retry_1":
                    await retry_release.wait()
                await answer(session_id, thread, run, *args, **kwargs)

            monkeypatch.setattr(service, "answer", hold_first_retry)
            typed = await service.ask(sid, ask_input(request_id="typed"))
            assert isinstance(typed, SideThread)
            await finish(service, sid, typed)
            lesson = await service.prepare_live(sid)
            await service.save_live(lesson, [("user", "Earlier caption")])
            refused = await service.ask(
                sid, SideAskInput(thread_id=typed.id, retry=True)
            )
            assert isinstance(refused, SideChatRefused)
            assert refused.status == 409 and refused.reason == {
                "error": "Nothing to retry"
            }

            ask = SideAskInput(
                anchor=lesson.anchor, text="Live consultation", request_id="live_hint"
            )
            live = await service.ask(sid, ask, live_revision=lesson.revision)
            assert isinstance(live, SideThread)
            await asyncio.wait_for(started.wait(), 3)
            await service.save_live(lesson, [("user", "Unrelated speech")])
            release.set()
            failed = await finish(service, sid, live)
            assert failed.messages[-1].error == "Consultation failed"
            assert failed.messages[-1].request_id == "live_hint"
            duplicate = await service.ask(sid, ask, live_revision=lesson.revision)
            assert duplicate == failed
            if legacy_link:
                stored = service.side_chats_store.get

                async def old_link(*args):
                    thread = await stored(*args)
                    if thread and thread.messages[-1].id == failed.messages[-1].id:
                        thread.messages[-1].request_id = "old_retry_request"
                    return thread

                monkeypatch.setattr(service.side_chats_store, "get", old_link)

            for number in range(1, 4):
                retry_id = f"retry_{number}"
                retry = SideAskInput(thread_id=live.id, retry=True, request_id=retry_id)
                retried = await service.ask(sid, retry)
                assert isinstance(retried, SideThread)
                if number == 1:
                    try:
                        [snapshot] = await service.snapshot(sid)
                        pending = snapshot.messages[-1]
                        assert pending.pending and pending.id == retry_id
                        assert pending.request_id == "live_hint"
                        assert isinstance(await service.ask(sid, retry), SideThread)
                    finally:
                        retry_release.set()
                saved = await finish(service, sid, retried)
                last = saved.messages[-1]
                assert last.id == retry_id and last.request_id == "live_hint"
                assert last.error == ("Consultation failed" if number < 3 else None)
                assert await service.ask(sid, retry) == saved
                if number == 3:
                    assert last.text == "Live consultation answered"
            assert requests == 6
            [job] = await runner.jobs_store.list(sid)
            assert job.status == "done"
            assert side_job_question(job.tool_call_id) == "live_hint"

    asyncio.run(scenario())
