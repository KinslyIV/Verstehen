import asyncio

import pytest
from pydantic_ai import ModelRetry

from verstehen.graph.coverage import message_view_lines
from verstehen.session.projection import to_llm_messages
from verstehen.sidechat.lesson import side_chat_lesson_document
from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.teaching.chat.transcript import format_session_transcript
from verstehen.teaching.compaction import serialize_for_summary
from verstehen.teaching.questions.corrections import (
    assessment_corrections,
    correction_tool,
)
from verstehen.teaching.session_evidence.projection import project_entries


def answered(tool: str = "probe", **fields) -> ToolResultEntry:
    return ToolResultEntry(
        tool_call_id="q",
        tool_name=tool,
        text='{"correct":false,"text":"Zero","thinking":"Height is fixed"}',
        details={
            "kind": "quiz" if tool in ("probe", "quiz") else "explain",
            "question_text": "Horizontal slope?",
            "answered_at": "2026-12-01T09:31:00.000Z",
            "answers": [],
            "text": "Zero",
            "thinking": "Height is fixed",
            "dont_know": False,
            "correct": False,
            "explanation": "Faulty key",
            **fields,
        },
    )


def call(name: str, call_id: str) -> AssistantEntry:
    return AssistantEntry(
        parts=[ToolCallPart(tool_call_id=call_id, tool_name=name, arguments={})]
    )


@pytest.mark.parametrize("tool", ["probe", "quiz", "recall", "explain"])
def test_later_correction_removes_verdict_from_evidence_and_rewind_restores_it(
    tool: str,
):
    original = answered(tool)
    entries: list[Entry] = [
        call(tool, "q"),
        original,
        call("quiz", "q"),
        answered("quiz", question_text="Another question?"),
    ]
    invalidate = correction_tool(entries).function
    result = asyncio.run(
        invalidate("Horizontal slope?", "The height is constant.", "Zero slope.")
    )
    entries.extend(
        [
            call("invalidate_assessment", "c"),
            ToolResultEntry(
                tool_name="invalidate_assessment",
                tool_call_id="c",
                text=result.return_value,
                details=result.metadata,
            ),
        ]
    )
    summary_input = serialize_for_summary(entries[:2], lesson=entries)
    assert "Zero slope." in summary_input and "withdrawn question" in summary_input
    assert '"correct":false' not in summary_input
    assert "Zero slope." in message_view_lines(entries[-1])[0]
    assert assessment_corrections(entries) == {original.entry_id: result.return_value}
    answers = [event for event in project_entries(entries) if event.kind == "answer"]
    assert answers[0].correct is None and "Zero slope." in (
        answers[0].reveal_text or ""
    )
    assert answers[1].correct is False
    for document in (
        format_session_transcript(entries),
        side_chat_lesson_document(entries),
    ):
        assert "Zero slope." in document
        assert "Height is fixed" in document
    stopped = [
        *entries[:2],
        call("invalidate_assessment", "c").model_copy(
            update={"stop_reason": "aborted"}
        ),
        entries[-1],
    ]
    replay = str(to_llm_messages(stopped))
    assert "Zero slope." in replay
    assert "Height is fixed" in replay
    assert '"correct":false' not in replay
    assert '"correct":false' in original.text
    kept = UserEntry(text="Continue")
    summary = MarkerEntry(
        marker_type="compaction",
        content="Earlier discussion",
        details={"first_kept_entry_id": kept.entry_id},
    )
    projected = to_llm_messages([*entries, kept, summary])
    assert "Zero slope." in str(projected)
    assert "Zero slope." in side_chat_lesson_document([*entries, kept, summary])
    assert not assessment_corrections(entries[:-2])
    if tool in ("probe", "quiz"):
        assert project_entries(entries[:-2])[1].correct is False
    with pytest.raises(ModelRetry, match="already invalid"):
        asyncio.run(
            correction_tool(entries).function(
                "Horizontal slope?", "reason", "correction"
            )
        )


def test_only_answered_graded_questions_in_this_lesson_can_be_invalidated():
    for history in ([], [answered("ask_user_question")], [answered(dismissed=True)]):
        with pytest.raises(ModelRetry, match="answered graded"):
            asyncio.run(
                correction_tool(history).function(
                    "Horizontal slope?", "reason", "correction"
                )
            )
    first, second = answered(), answered()
    invalidate = correction_tool([first, second]).function
    with pytest.raises(ModelRetry, match="occurrence"):
        asyncio.run(invalidate("Horizontal slope?", "reason", "correction"))
    with pytest.raises(ModelRetry, match="why"):
        asyncio.run(invalidate("Horizontal slope?", " ", "correction", 2))
    result = asyncio.run(invalidate("Horizontal slope?", "reason", "correction", 2))
    assert result.metadata["answer_id"] == second.entry_id
