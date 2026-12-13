import asyncio
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.tests.session.test_turns import (
    completed,
    scripted,
    start,
    turn_service_context,
)
from backend.tests.session.test_user_references import REFERENCE, client_for
from verstehen.session.turns import TurnInput
from verstehen.store.entries import (
    ENTRY,
    REFERENCES,
    AssistantEntry,
    FileReference,
    LessonReference,
    ToolCallPart,
    UserEntry,
    format_references,
    format_user_entry_text,
)
from verstehen.teaching.practice.state import new_thinking_message
from verstehen.teaching.questions.inputs import (
    QuestionAnswer,
    compact_answer_for_model,
    new_answer_result,
)
from verstehen.teaching.questions.pending import QuestionCall

QUOTE = {"entry_id": "tutor-1", "quote": " The prior is updated. "}
ANSWER = {
    "kind": "ask",
    "question_text": "Why?",
    "dont_know": False,
    "answers": [],
    "answered_at": "2026-12-11T10:00:00.000Z",
}


def test_saved_file_references_and_entries_without_references_still_parse():
    saved = json.dumps(
        {
            "kind": "user",
            "entry_id": "u",
            "created_at": "2026-01-01T00:00:00Z",
            "text": "Why?",
            "references": [REFERENCE],
        }
    )
    entry = ENTRY.validate_json(saved)
    assert isinstance(entry, UserEntry)
    assert entry.references == [FileReference(**REFERENCE)]
    plain = json.dumps({"kind": "user", "text": "Hi"})
    assert ENTRY.validate_json(plain).model_dump(mode="json").get("references") is None


def test_both_reference_kinds_round_trip_through_a_saved_entry():
    entry = UserEntry(
        text="Why?",
        references=[LessonReference(**QUOTE), FileReference(**REFERENCE)],
    )
    restored = ENTRY.validate_json(ENTRY.dump_json(entry))
    assert restored == entry
    assert isinstance(restored, UserEntry)
    assert restored.references[0] == LessonReference(
        entry_id="tutor-1", quote="The prior is updated."
    )


def test_a_lesson_quote_is_required_trimmed_and_limited_like_a_file_quote():
    for quote in ("", "   "):
        with pytest.raises(ValidationError):
            LessonReference(entry_id="e", quote=quote)
    with pytest.raises(ValidationError):
        LessonReference(entry_id="", quote="x")
    assert LessonReference(entry_id="e", quote="🧪" * 2_000)
    with pytest.raises(ValidationError):
        LessonReference(entry_id="e", quote="🧪" * 2_001)
    with pytest.raises(ValidationError):
        UserEntry(text="x", references=[LessonReference(**QUOTE)] * 6)


def test_references_are_told_apart_by_their_required_fields():
    parsed = REFERENCES.validate_python([QUOTE, REFERENCE])
    assert [type(item) for item in parsed] == [LessonReference, FileReference]


def test_formatting_writes_each_kind_above_the_learners_words():
    references = REFERENCES.validate_python([QUOTE, REFERENCE])
    assert format_references(references) == (
        '[Quoted from an earlier tutor message]\n"The prior is updated."\n\n'
        '[Referenced file: /books/a.pdf, p. 4]\n"Bayes"'
    )
    assert format_references([]) == ""
    entry = UserEntry(text="Why?", references=references)
    assert format_user_entry_text(entry).endswith("\n\nWhy?")


def test_an_answer_with_quotes_validates_from_the_api_and_from_saved_details():
    body = {**ANSWER, "references": [QUOTE, REFERENCE]}
    from_api = TurnInput.model_validate(
        {"type": "answer", "tool_call_id": "q1", "answer": body}
    ).answer
    assert from_api is not None
    assert [type(item) for item in from_api.references] == [
        LessonReference,
        FileReference,
    ]
    call = QuestionCall(
        message_id="a",
        content_index=0,
        part=ToolCallPart(
            tool_name="ask_user_question", tool_call_id="q1", arguments={}
        ),
        status="answerable",
    )
    saved = new_answer_result(call, from_api)
    assert isinstance(saved.details, dict)
    assert QuestionAnswer.model_validate(saved.details) == from_api
    assert QuestionAnswer.model_validate_json(from_api.model_dump_json()) == from_api
    with pytest.raises(ValidationError):
        QuestionAnswer.model_validate({**body, "references": [QUOTE] * 6})
    with pytest.raises(ValidationError):
        QuestionAnswer.model_validate({**body, "unknown": 1})


def test_the_model_reads_quotes_in_an_answer_unless_dismissed_and_not_otherwise():
    plain = QuestionAnswer.model_validate({**ANSWER, "text": "Because"})
    assert compact_answer_for_model(plain) == '{"kind":"ask","text":"Because"}'
    assert "references" not in plain.model_dump(mode="json", exclude_none=True)
    quoted = QuestionAnswer.model_validate(
        {**ANSWER, "text": "Because", "references": [QUOTE]}
    )
    assert json.loads(compact_answer_for_model(quoted)) == {
        "kind": "ask",
        "text": "Because",
        "quotes": '[Quoted from an earlier tutor message]\n"The prior is updated."',
    }
    dismissed = QuestionAnswer.model_validate(
        {**ANSWER, "dismissed": True, "references": [QUOTE]}
    )
    assert compact_answer_for_model(dismissed) == '{"kind":"ask","dismissed":true}'


def test_a_thinking_message_puts_quotes_before_the_notes_and_keeps_the_raw_references():
    plain = new_thinking_message("p1", "Maybe 2x")
    assert plain.content == "Your thinking:\nMaybe 2x"
    assert plain.details == {"problem_call_id": "p1", "text": "Maybe 2x"}
    quoted = new_thinking_message("p1", "Maybe 2x", [LessonReference(**QUOTE)])
    assert quoted.content == (
        'Your thinking:\n[Quoted from an earlier tutor message]\n"The prior is updated."\n\nMaybe 2x'
    )
    assert isinstance(quoted.details, dict)
    assert quoted.details["references"] == [
        {"entry_id": "tutor-1", "quote": "The prior is updated."}
    ]


def test_references_are_accepted_on_text_and_thinking_and_refused_elsewhere(
    tmp_path: Path,
):
    with client_for(tmp_path) as client:
        session_id = client.post("/api/sessions", json={}).json()["id"]
        refused = client.post(
            f"/api/sessions/{session_id}/input",
            json={"type": "next", "references": [QUOTE]},
        )
        assert refused.status_code == 400
        assert "text and thinking" in refused.json()["error"]
        too_many = client.post(
            f"/api/sessions/{session_id}/steer",
            json={"id": "s1", "text": "x", "references": [QUOTE] * 6},
        )
        assert too_many.status_code == 400
        no_turn = client.post(
            f"/api/sessions/{session_id}/steer",
            json={"id": "s1", "text": "x", "references": [QUOTE]},
        )
        assert no_turn.status_code == 409


def test_a_streaming_message_keeps_the_id_it_is_saved_under(tmp_path: Path):
    async def scenario():
        model = scripted(tmp_path, [{"text": "Priors update with evidence."}])
        async with turn_service_context(tmp_path, model) as (service, session_id):
            run = await start(service, session_id)
            await completed(run)
            saved = [
                entry
                for entry in await service.entries_store.list(session_id)
                if isinstance(entry, AssistantEntry)
            ]
            streamed = {
                event.message.entry_id for event in run.log if event.message is not None
            }
            assert streamed == {saved[0].entry_id}

    asyncio.run(scenario())
