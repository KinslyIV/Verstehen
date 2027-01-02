from collections.abc import Sequence
from dataclasses import dataclass

from verstehen.sidechat.inputs import clip
from verstehen.sidechat.lesson import side_chat_lesson_blocks
from verstehen.store.entries import Entry
from verstehen.store.side_chats import SideAnchor, SideThread
from verstehen.teaching.compaction import text_chars

LIVE_CONTEXT_CHARS = 12_000
LIVE_OMITTED_NOTE = (
    "### Earlier lesson history\n\nOlder lesson history is omitted from this call."
)
LIVE_NO_LESSON = "This lesson is not available."
LIVE_NO_SEGMENT = "There is no teaching segment to talk about yet."
LIVE_BEING_REVERTED = "This side conversation is being reverted."
LIVE_REWOUND = "Live ended because the lesson or a side conversation was rewound."


@dataclass(frozen=True)
class LiveLesson:
    """What a live call needs: the segment it hangs from and the redacted lesson text the voice reads."""

    session_id: str
    anchor: SideAnchor
    context: str
    revision: int = 0


def live_context_bytes(text: str, maximum: int) -> str:
    encoded = text.encode("utf-8", errors="replace")
    return encoded[-maximum:].decode("utf-8", errors="ignore")


def recent_side_context(threads: Sequence[SideThread], segment: str) -> str:
    current = [thread for thread in threads if thread.anchor.entry_id == segment]
    earlier = [thread for thread in threads if thread.anchor.entry_id != segment]
    sections = []
    for label, group, limit, width in (
        ("Earlier Side Chat", earlier, 4, 400),
        ("Current Side Chat", current, 12, 750),
    ):
        messages = sorted(
            (message for thread in group for message in thread.messages),
            key=lambda message: message.created_at,
        )
        lines = [
            f"{'Learner' if message.role == 'user' else 'Helper'}: {clip(message.text, width)}"
            for message in messages[-limit:]
            if message.text.strip()
        ]
        if lines:
            sections.append(f"### {label}\n\n" + "\n".join(lines))
    return "\n\n".join(sections)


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
