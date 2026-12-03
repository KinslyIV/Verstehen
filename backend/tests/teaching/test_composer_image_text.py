from verstehen.store.entries import UserEntry, UserImage
from verstehen.teaching.chat.transcript import format_session_transcript
from verstehen.teaching.compaction import (
    IMAGE_TOKEN_ESTIMATE,
    estimate_entry_tokens,
    serialize_for_summary,
)

IMAGE = UserImage(sha256="a" * 64, extension="png", width=4, height=4)


def test_each_attached_image_adds_1200_estimated_tokens():
    plain = UserEntry(text="x" * 40)
    pictured = UserEntry(text="x" * 40, images=[IMAGE, IMAGE])
    assert IMAGE_TOKEN_ESTIMATE == 1200
    assert estimate_entry_tokens(pictured) - estimate_entry_tokens(plain) == 2400
    assert estimate_entry_tokens(UserEntry(text="", images=[IMAGE])) == 1200


def test_the_compaction_summary_names_attached_images_in_text():
    entries = [
        UserEntry(text="", images=[IMAGE]),
        UserEntry(text="Here", images=[IMAGE, IMAGE]),
    ]
    assert serialize_for_summary(entries) == (
        "[LEARNER] [Attached image]\n\n[LEARNER] [2 attached images]\n\nHere"
    )


def test_the_chat_transcript_shows_image_only_learner_messages():
    entries = [
        UserEntry(text="", images=[IMAGE]),
        UserEntry(text="Why?", images=[IMAGE] * 3),
    ]
    transcript = format_session_transcript(entries)
    assert "[USER] [Attached image]" in transcript
    assert "[USER] [3 attached images]\\n\\nWhy?" in transcript
