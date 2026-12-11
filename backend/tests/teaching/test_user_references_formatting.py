from verstehen.sidechat.lesson import side_chat_lesson_document
from verstehen.store.entries import (
    AssistantEntry,
    FileReference,
    LessonReference,
    TextPart,
    ToolCallPart,
    UserEntry,
)
from verstehen.teaching.chat.transcript import format_session_transcript
from verstehen.teaching.compaction import estimate_entry_tokens, serialize_for_summary
from verstehen.teaching.practice.state import new_thinking_message
from verstehen.teaching.questions.inputs import QuestionAnswer, new_answer_result
from verstehen.teaching.questions.pending import question_calls_of

REFERENCED = UserEntry(
    text="Why?",
    references=[
        FileReference(path="/books/a.pdf", name="a.pdf", page=4, quote="Bayes rule")
    ],
)
PLAIN = UserEntry(text="Why?")
MARK = '[Referenced file: /books/a.pdf, p. 4]\n"Bayes rule"'


def test_compaction_counts_and_summarizes_the_references():
    assert estimate_entry_tokens(REFERENCED) > estimate_entry_tokens(PLAIN)
    assert serialize_for_summary([REFERENCED]) == f"[LEARNER] {MARK}\n\nWhy?"
    assert serialize_for_summary([PLAIN]) == "[LEARNER] Why?"


def test_side_chat_lesson_document_shows_the_references():
    assert f"### Learner\n\n{MARK}\n\nWhy?" in side_chat_lesson_document([REFERENCED])


def test_chat_transcript_shows_the_references():
    transcript = format_session_transcript([REFERENCED], session_id="s1")
    assert "Referenced file: /books/a.pdf, p. 4" in transcript
    assert "Bayes rule" in transcript


LESSON_QUOTE = LessonReference(entry_id="tutor-1", quote="Priors update")
QUOTED = '[Quoted from an earlier tutor message]\n"Priors update"'


def quoted_answer_entries():
    asked = AssistantEntry(
        parts=[
            TextPart(text="Think."),
            ToolCallPart(
                tool_name="ask_user_question",
                tool_call_id="q1",
                arguments={"question": "Why?"},
            ),
        ]
    )
    answer = QuestionAnswer(
        kind="ask",
        question_text="Why?",
        dont_know=False,
        answers=[],
        text="Because",
        references=[LESSON_QUOTE],
        answered_at="2026-12-11T10:00:00.000Z",
    )
    return [asked, new_answer_result(question_calls_of([asked])[0], answer)]


def test_every_reader_of_a_quoted_message_shows_the_lesson_quote():
    entry = UserEntry(text="Why?", references=[LESSON_QUOTE])
    assert serialize_for_summary([entry]) == f"[LEARNER] {QUOTED}\n\nWhy?"
    assert f"### Learner\n\n{QUOTED}\n\nWhy?" in side_chat_lesson_document([entry])
    assert "Priors update" in format_session_transcript([entry], session_id="s1")


def test_readers_of_a_quoted_answer_show_the_quotes():
    entries = quoted_answer_entries()
    assert QUOTED.replace("\n", "\\n").replace('"', '\\"') in serialize_for_summary(
        entries
    )
    assert QUOTED in side_chat_lesson_document(entries)
    assert "Priors update" in format_session_transcript(entries, session_id="s1")


def test_readers_of_quoted_practice_notes_show_the_quotes():
    marker = new_thinking_message("p1", "Maybe 2x", [LESSON_QUOTE])
    assert serialize_for_summary([marker]).endswith(f"{QUOTED}\n\nMaybe 2x")
    assert (
        f"notes on the problem)\n\n{QUOTED}\n\nMaybe 2x"
        in side_chat_lesson_document([marker])
    )
    assert "Priors update" in format_session_transcript([marker], session_id="s1")
    plain = new_thinking_message("p1", "Maybe 2x")
    assert "notes on the problem)\n\nMaybe 2x" in side_chat_lesson_document([plain])
