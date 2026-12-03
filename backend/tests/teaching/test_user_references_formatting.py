from verstehen.sidechat.lesson import side_chat_lesson_document
from verstehen.store.entries import FileReference, UserEntry
from verstehen.teaching.chat.transcript import format_session_transcript
from verstehen.teaching.compaction import estimate_entry_tokens, serialize_for_summary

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
