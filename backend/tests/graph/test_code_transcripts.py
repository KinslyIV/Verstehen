import json
from pathlib import Path

import pytest

from verstehen.graph.code_transcripts import (
    TranscriptMessage,
    TranscriptUnreadable,
    jsonl_objects,
    read_claude_transcript,
    read_codex_transcript,
)

FIXTURES = Path(__file__).parents[1] / "fixtures" / "code_transcripts"


def test_claude_reader_keeps_typed_learner_messages_and_agent_text_only():
    messages = read_claude_transcript(FIXTURES / "claude.jsonl")

    assert messages == [
        TranscriptMessage(
            "c-u1", "learner", "Why does a Python generator not run when I call it?"
        ),
        TranscriptMessage(
            "c-a1",
            "agent",
            "Calling a generator function only builds the generator object; the body runs when something asks for the next value.",
        ),
        TranscriptMessage("c-u2", "learner", "So next() is what starts it?"),
        TranscriptMessage(
            "c-a3",
            "agent",
            "Yes. Each next() runs the body up to the following yield.\n\nA for loop calls next() for you.",
        ),
    ]


def test_codex_reader_keeps_both_agent_phases_and_only_the_learners_own_messages():
    messages = read_codex_transcript(FIXTURES / "codex.jsonl", "thread-1")

    assert messages == [
        TranscriptMessage("msg_u1", "learner", "What is a closure?"),
        TranscriptMessage(
            "msg_a1", "agent", "Let me look at how the project uses callbacks."
        ),
        TranscriptMessage(
            "msg_a2",
            "agent",
            "A closure is a function together with the variables it captured from its defining scope.",
        ),
    ]


def codex(path: Path):
    return read_codex_transcript(path, "thread-1")


READERS = [read_claude_transcript, codex]


@pytest.mark.parametrize("reader", READERS)
def test_a_missing_transcript_is_unreadable(tmp_path: Path, reader):
    with pytest.raises(TranscriptUnreadable, match="cannot be read"):
        reader(tmp_path / "gone.jsonl")


def codex(path: Path):
    return read_codex_transcript(path, "thread-1")


READERS = [read_claude_transcript, codex]


@pytest.mark.parametrize("reader", READERS)
def test_a_line_that_is_not_json_is_unreadable_unless_it_is_the_half_written_last(
    tmp_path: Path, reader
):
    path = tmp_path / "t.jsonl"
    path.write_text('{"type": "session_meta"}\nnot json\n{"type": "user"}\n')
    with pytest.raises(TranscriptUnreadable, match="Line 2 is not JSON"):
        reader(path)

    path.write_text('{"type": "session_meta"}\n{"type": "user", "mess')
    assert reader(path) == []


@pytest.mark.parametrize("reader", READERS)
def test_a_malformed_last_record_that_ends_in_a_newline_is_unreadable(
    tmp_path: Path, reader
):
    path = tmp_path / "t.jsonl"
    path.write_text('{"type": "session_meta"}\n{"type": "user", "mess\n')
    with pytest.raises(TranscriptUnreadable, match="Line 2 is not JSON"):
        reader(path)


def test_records_are_read_as_a_stream_one_line_at_a_time(tmp_path: Path):
    path = tmp_path / "t.jsonl"
    path.write_text('{"first": 1}\nnot json\n')
    records = jsonl_objects(path)
    assert next(records) == (1, {"first": 1})
    with pytest.raises(TranscriptUnreadable, match="Line 2 is not JSON"):
        next(records)


def test_a_unicode_line_separator_inside_a_record_does_not_split_it(tmp_path: Path):
    path = tmp_path / "t.jsonl"
    text = "one\u2028two\u2029three\x85four"
    path.write_text(
        json.dumps(
            {"type": "assistant", "uuid": "a", "message": {"content": text}},
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    assert read_claude_transcript(path) == [TranscriptMessage("a", "agent", text)]


def test_a_codex_message_without_an_id_is_named_after_its_conversation_and_line(
    tmp_path: Path,
):
    path = tmp_path / "t.jsonl"
    line = {
        "type": "response_item",
        "payload": {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "Hello"}],
        },
    }
    path.write_text(json.dumps(line) + "\n")
    first = read_codex_transcript(path, "thread-a")
    other = read_codex_transcript(path, "thread-b")
    assert [m.id for m in first] == ["thread-a:line-1"]
    assert [m.id for m in other] == ["thread-b:line-1"]


def test_a_claude_message_line_without_a_message_is_unreadable(tmp_path: Path):
    path = tmp_path / "t.jsonl"
    path.write_text('{"type": "user", "uuid": "u"}\n')
    with pytest.raises(TranscriptUnreadable, match="no message object"):
        read_claude_transcript(path)
