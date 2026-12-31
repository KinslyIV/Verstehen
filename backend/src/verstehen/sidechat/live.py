from collections.abc import Sequence
from dataclasses import dataclass

from verstehen.sidechat.inputs import clip
from verstehen.sidechat.lesson import side_chat_lesson_blocks
from verstehen.store.entries import Entry
from verstehen.store.side_chats import SideAnchor
from verstehen.teaching.compaction import text_chars

LIVE_CONTEXT_CHARS = 12_000
LIVE_OMITTED_NOTE = (
    "### Earlier lesson history\n\nOlder lesson history is omitted from this call."
)
LIVE_NO_LESSON = "This lesson is not available."
LIVE_NO_SEGMENT = "There is no teaching segment to talk about yet."
LIVE_BEING_REVERTED = "This side conversation is being reverted."


@dataclass(frozen=True)
class LiveLesson:
    """What a live call needs: the segment it hangs from and the redacted lesson text the voice reads."""

    session_id: str
    anchor: SideAnchor
    context: str


def live_lesson_context(entries: Sequence[Entry]) -> str:
    """The newest redacted lesson blocks that fit LIVE_CONTEXT_CHARS, ending at the current segment."""
    blocks = side_chat_lesson_blocks(entries)
    kept: list[str] = []
    used = text_chars(LIVE_OMITTED_NOTE)
    for block in reversed(blocks):
        size = text_chars(block) + 2
        if used + size > LIVE_CONTEXT_CHARS and kept:
            break
        kept.append(clip(block, LIVE_CONTEXT_CHARS - used - 2))
        used += size
    kept.reverse()
    return "\n\n".join(kept if len(kept) == len(blocks) else [LIVE_OMITTED_NOTE, *kept])
