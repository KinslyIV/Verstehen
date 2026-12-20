from backend.tests.sidechat.test_side_chat import prose
from verstehen.sidechat.lesson import side_chat_lesson_document
from verstehen.store.entries import AssistantEntry, ToolCallPart, UserImage
from verstehen.teaching.practice.state import new_thinking_message
from verstehen.teaching.questions.inputs import QuestionAnswer, new_answer_result
from verstehen.teaching.questions.pending import QuestionCall

IMAGE = UserImage(sha256="a" * 64, extension="png", width=1, height=1)


def test_the_lesson_document_names_answer_and_thinking_images_without_bytes():
    call = ToolCallPart(
        tool_name="explain", tool_call_id="q1", arguments={"question": "Why?"}
    )
    answer = QuestionAnswer(
        kind="explain",
        tool="explain",
        question_text="Why?",
        options=[],
        dont_know=False,
        answers=[],
        images=[IMAGE, IMAGE],
        answered_at="2026-12-17T00:00:00.000Z",
    )
    result = new_answer_result(QuestionCall("m1", 0, call, "answerable"), answer)
    entries = [
        prose(),
        AssistantEntry(parts=[call]),
        result,
        new_thinking_message("p1", "", images=[IMAGE]),
    ]
    document = side_chat_lesson_document(entries)
    assert "**Q:** Why?\n\n[2 attached images]" in document
    assert "### Learner (notes on the problem)\n\n[Attached image]" in document
    assert IMAGE.sha256 not in document
