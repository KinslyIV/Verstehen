from verstehen.store.entries import (
    AssistantEntry,
    ToolCallPart,
    ToolResultEntry,
    UserImage,
    learner_images,
)
from verstehen.teaching.chat.transcript import format_session_transcript
from verstehen.teaching.compaction import estimate_entry_tokens, serialize_for_summary
from verstehen.teaching.practice.state import new_thinking_message, thinking_notes
from verstehen.teaching.questions.inputs import (
    OptionAnswer,
    OptionSnapshot,
    QuestionAnswer,
    new_answer_result,
)
from verstehen.teaching.questions.pending import QuestionCall

IMAGE = UserImage(sha256="a" * 64, extension="png", width=4, height=4)
ANSWER = QuestionAnswer(
    kind="quiz",
    tool="probe",
    question_text="Which?",
    options=[OptionSnapshot(index=1, label="A")],
    dont_know=False,
    answers=[OptionAnswer(index=1, label="A", value="a")],
    answered_at="2026-12-17T00:00:00.000Z",
)
CALL = ToolCallPart(tool_name="probe", tool_call_id="q1", arguments={})


def answered(images: list[UserImage]) -> ToolResultEntry:
    answer = ANSWER.model_copy(update={"images": images})
    return new_answer_result(
        QuestionCall(
            part=CALL,
            message_id="m1",
            content_index=0,
            status="answerable",
        ),
        answer,
    )


def test_answer_images_are_saved_in_the_details_but_not_in_the_model_json():
    result = answered([IMAGE])
    assert learner_images(result) == [IMAGE]
    assert "images" not in result.text
    assert "images" not in answered([]).details  # type: ignore[operator]


def test_unreadable_detail_images_are_ignored():
    result = ToolResultEntry(
        tool_call_id="q1", tool_name="probe", text="", details={"images": [{}]}
    )
    assert learner_images(result) == []


def test_answer_and_thinking_images_count_1200_estimated_tokens_each():
    pictured, plain_answer = answered([IMAGE, IMAGE]), answered([])
    assert estimate_entry_tokens(pictured) - estimate_entry_tokens(plain_answer) == 2400
    thinking = new_thinking_message("p1", "x", images=[IMAGE])
    plain = new_thinking_message("p1", "x")
    assert estimate_entry_tokens(thinking) - estimate_entry_tokens(plain) == 1200


def test_the_compaction_summary_names_answer_and_thinking_images():
    summary = serialize_for_summary(
        [
            AssistantEntry(parts=[CALL]),
            answered([IMAGE]),
            new_thinking_message("p1", "", images=[IMAGE, IMAGE]),
        ]
    )
    assert summary.splitlines()[2].startswith("[RESULT for probe] {")
    assert "\n[Attached image]" in summary
    assert summary.endswith("[SYSTEM NOTE] Your thinking:\n\n[2 attached images]")


def test_thinking_notes_name_images_and_cover_image_only_thinking():
    assert thinking_notes(new_thinking_message("p1", "Hm", images=[IMAGE])) == (
        "Hm\n\n[Attached image]"
    )
    assert thinking_notes(new_thinking_message("p1", " ", images=[IMAGE])) == (
        "[Attached image]"
    )
    assert thinking_notes(new_thinking_message("p1", " ")) is None


def test_the_chat_transcript_names_answer_images():
    transcript = format_session_transcript(
        [AssistantEntry(parts=[CALL]), answered([IMAGE])]
    )
    assert "[Attached image]" in transcript
