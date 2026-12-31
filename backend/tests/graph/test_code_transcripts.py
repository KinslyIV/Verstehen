import json
from pathlib import Path

import pytest

from verstehen.graph.code_transcripts import (
    TranscriptMessage,
    TranscriptUnreadable,
    jsonl_objects,
    read_claude_transcript,
    read_codex_transcript,
    read_pi_transcript,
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


def test_pi_reader_keeps_user_and_assistant_text_of_every_branch_in_file_order():
    messages = read_pi_transcript(FIXTURES / "pi.jsonl", "pi-1")

    assert messages == [
        TranscriptMessage(
            "pi-1:u1", "learner", "Why does a Python generator not run when I call it?"
        ),
        TranscriptMessage(
            "pi-1:a1", "agent", "Calling it only builds the generator object."
        ),
        TranscriptMessage("pi-1:u2", "learner", "Show me with a for loop."),
        TranscriptMessage(
            "pi-1:a2", "agent", "A for loop calls next() until StopIteration."
        ),
        TranscriptMessage("pi-1:u3", "learner", "So next() is what starts it?"),
        TranscriptMessage(
            "pi-1:a3",
            "agent",
            "Yes. Each next() runs the body up to the following yield.",
        ),
    ]


def test_an_omp_title_line_before_the_session_header_is_skipped(tmp_path: Path):
    title = json.dumps({"type": "title", "v": 1, "title": "Generators"}) + "\n"
    session = (FIXTURES / "pi.jsonl").read_text()
    path = tmp_path / "omp.jsonl"
    path.write_text(title + session)
    assert read_pi_transcript(path, "pi-1") == read_pi_transcript(
        FIXTURES / "pi.jsonl", "pi-1"
    )

    path.write_text(title + session.split("\n", 1)[1])
    with pytest.raises(TranscriptUnreadable, match="version 3 pi session"):
        read_pi_transcript(path, "pi-1")


def test_a_pi_file_that_is_not_a_version_3_session_is_unreadable(tmp_path: Path):
    path = tmp_path / "old.jsonl"
    path.write_text(json.dumps({"type": "session", "version": 2, "id": "x"}) + "\n")
    with pytest.raises(TranscriptUnreadable, match="version 3 pi session"):
        read_pi_transcript(path, "x")


def test_a_pi_message_without_an_id_is_unreadable(tmp_path: Path):
    path = tmp_path / "pi.jsonl"
    lines = [
        {"type": "session", "version": 3, "id": "x"},
        {"type": "message", "message": {"role": "user", "content": "Hi"}},
    ]
    path.write_text("".join(json.dumps(line) + "\n" for line in lines))
    with pytest.raises(TranscriptUnreadable, match="Line 2"):
        read_pi_transcript(path, "x")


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


def test_a_claude_prose_record_without_a_uuid_is_unreadable_but_metadata_and_tool_records_are_skipped(
    tmp_path: Path,
):
    path = tmp_path / "t.jsonl"
    skipped = [
        {"type": "summary", "summary": "x"},
        {"type": "user", "isMeta": True, "message": {"content": "meta"}},
        {"type": "user", "toolUseResult": {}, "message": {"content": "result"}},
        {
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "name": "Bash"}]},
        },
    ]
    path.write_text("".join(json.dumps(line) + "\n" for line in skipped))
    assert read_claude_transcript(path) == []

    prose = {
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": "Hi"}]},
    }
    path.write_text(json.dumps(skipped[0]) + "\n" + json.dumps(prose) + "\n")
    with pytest.raises(
        TranscriptUnreadable, match="Line 2 is a message without a uuid"
    ):
        read_claude_transcript(path)


def test_a_codex_message_without_a_role_or_content_is_unreadable_but_other_records_are_skipped(
    tmp_path: Path,
):
    path = tmp_path / "t.jsonl"
    call = {"type": "response_item", "payload": {"type": "function_call", "name": "sh"}}
    path.write_text(json.dumps(call) + "\n")
    assert read_codex_transcript(path, "thread-1") == []

    broken = {"type": "response_item", "payload": {"type": "message", "role": "user"}}
    path.write_text(json.dumps(call) + "\n" + json.dumps(broken) + "\n")
    with pytest.raises(
        TranscriptUnreadable, match="Line 2 is a message without a role"
    ):
        read_codex_transcript(path, "thread-1")


@pytest.mark.parametrize("reader", READERS)
def test_a_partial_character_in_the_last_record_is_ignored_but_elsewhere_is_unreadable(
    tmp_path: Path, reader
):
    path = tmp_path / "t.jsonl"
    path.write_bytes(b'{"type": "summary"}\n{"type": "user", "text": "\xe2\x82')
    assert reader(path) == []

    path.write_bytes(b'{"type": "summary", "text": "\xe2\x82"}\n{"type": "summary"}\n')
    with pytest.raises(TranscriptUnreadable, match="Line 1 is not valid UTF-8"):
        reader(path)


def test_a_claude_compaction_summary_is_not_a_learner_message():
    messages = read_claude_transcript(FIXTURES / "claude.jsonl")
    assert all("SUMMARY_TEXT" not in message.text for message in messages)
    assert [m.id for m in messages] == ["c-u1", "c-a1", "c-u2", "c-a3"]


@pytest.mark.parametrize(
    "message",
    [
        {"role": "assistant"},
        {"role": "assistant", "content": None},
        {"role": "assistant", "content": {"type": "text", "text": "Hi"}},
        {"role": "assistant", "content": [{"type": "text"}]},
        {"role": "assistant", "content": [{"type": "text", "text": 3}]},
    ],
)
def test_a_claude_prose_record_missing_its_content_or_text_is_unreadable(
    tmp_path: Path, message
):
    path = tmp_path / "t.jsonl"
    path.write_text(
        json.dumps({"type": "assistant", "uuid": "a", "message": message}) + "\n"
    )
    with pytest.raises(TranscriptUnreadable, match="Line 1"):
        read_claude_transcript(path)


def test_claude_blocks_that_are_not_prose_need_no_text(tmp_path: Path):
    path = tmp_path / "t.jsonl"
    blocks = [{"type": "thinking"}, {"type": "tool_use", "name": "Bash"}, "stray"]
    path.write_text(
        json.dumps({"type": "assistant", "uuid": "a", "message": {"content": blocks}})
        + "\n"
    )
    assert read_claude_transcript(path) == []


@pytest.mark.parametrize("block_type", ["input_text", "output_text"])
def test_a_codex_prose_block_without_text_is_unreadable_but_other_blocks_are_skipped(
    tmp_path: Path, block_type
):
    def record(blocks):
        payload = {"type": "message", "role": "assistant", "content": blocks}
        return json.dumps({"type": "response_item", "payload": payload}) + "\n"

    path = tmp_path / "t.jsonl"
    path.write_text(record([{"type": "input_image"}, {"type": "refusal"}]))
    assert read_codex_transcript(path, "thread-1") == []

    path.write_text(record([{"type": block_type}]))
    with pytest.raises(TranscriptUnreadable, match="Line 1 has a text block"):
        read_codex_transcript(path, "thread-1")


def test_claude_cli_and_generated_envelopes_and_interruption_markers_are_not_learner_messages():
    messages = read_claude_transcript(FIXTURES / "claude_cli.jsonl")
    assert messages == [
        TranscriptMessage(
            "c-u3",
            "learner",
            "What does the <command-name> tag in these logs mean? "
            "Also, [Request interrupted by user] showed up.",
        ),
        TranscriptMessage(
            "c-u4",
            "learner",
            "Why does a <tick> record show up, and what is a <session-start-hook>?",
        ),
    ]


def test_a_codex_rollout_without_provenance_skips_injected_instructions_and_keeps_typed_messages():
    messages = read_codex_transcript(FIXTURES / "codex_legacy.jsonl", "legacy")
    assert messages == [
        TranscriptMessage(
            "l-u1", "learner", "Why use tabs? My <user_instructions> file says so."
        ),
        TranscriptMessage(
            "l-a1", "agent", "Tabs let each reader choose their indentation width."
        ),
    ]
