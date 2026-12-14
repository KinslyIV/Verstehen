from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from verstehen.store.entries import UserImage, image_count_note, omitted_images_note
from verstehen.store.side_chats import SideThread


@dataclass
class SideModelTurn:
    role: Literal["user", "assistant"]
    text: str
    images: list[UserImage] = field(default_factory=list)


def side_chat_lesson_instructions(instructions: str, lesson_document: str) -> str:
    """Attach the frozen lesson snapshot to the helper instructions so it stays in the cached prefix."""
    body = lesson_document or "(The session has no teaching content yet.)"
    return f"{instructions}\n\n---\n\n<lesson>\n{body}\n</lesson>"


def side_chat_turn_extra(lesson_delta: str, working: str | None) -> str:
    """Per-turn appendix for new lesson content and unsubmitted working, kept append-only."""
    parts = []
    if lesson_delta.strip():
        parts.append(f"<lesson-update>\n{lesson_delta.strip()}\n</lesson-update>")
    if working and working.strip():
        parts.append(f"Learner's current working (not submitted):\n{working.strip()}")
    return "\n\n".join(parts)


def side_chat_model_turns(
    thread: SideThread,
    working: str | None = None,
    *,
    accepts_images: bool = True,
    exchange_extras: Mapping[str, str] | None = None,
) -> list[SideModelTurn]:
    """Model turns for a thread; images ride along only for models that accept them."""
    turns = []
    for index, message in enumerate(thread.messages):
        if message.role == "user":
            parts = []
            if index == 0:
                parts.append(
                    f"The learner opened this side question on the following passage of the lesson:\n\n<passage>\n{thread.anchor.block_text}\n</passage>"
                )
            quotes = "\n\n".join(
                f"<quote>\n{quote}\n</quote>" for quote in message.quotes
            )
            if quotes:
                parts.append(f"The learner highlighted:\n\n{quotes}")
            if message.images and not accepts_images:
                parts.append(omitted_images_note(len(message.images)))
            question = message.text or image_count_note(len(message.images))
            parts.append(f"Side question: {question}")
            if exchange_extras and (extra := exchange_extras.get(message.id)):
                parts.append(extra)
            turns.append(
                SideModelTurn(
                    "user",
                    "\n\n".join(parts),
                    message.images if accepts_images else [],
                )
            )
        else:
            parts = [message.text.strip()]
            if message.stopped:
                parts.append("(The learner stopped this answer here.)")
            if message.error:
                parts.append("(This answer failed before it finished.)")
            turns.append(
                SideModelTurn(
                    "assistant",
                    "\n\n".join(filter(None, parts)) or "(No answer was produced.)",
                )
            )
    if (
        working
        and working.strip()
        and turns
        and (exchange_extras is None or thread.messages[-1].id not in exchange_extras)
    ):
        turns[
            -1
        ].text += f"\n\nLearner's current working (not submitted):\n{working.strip()}"
    return turns
