import hashlib
import json
import math
from collections.abc import Set
from dataclasses import dataclass

from pydantic import BaseModel

from verstehen.graph.code_transcripts import TranscriptMessage
from verstehen.store.entries import AssistantEntry, Entry
from verstehen.store.graph import CoverageEntry
from verstehen.teaching.prose import failed_output_call_ids, teacher_prose


def message_view_lines(entry: Entry, failed: set[str] | None = None) -> list[str]:
    if (
        entry.kind == "tool_result"
        and entry.tool_name == "invalidate_assessment"
        and not entry.is_error
    ):
        return [f"TEACHER [{entry.entry_id}] {entry.text.strip()}"]
    if not isinstance(entry, AssistantEntry):
        return []
    return [
        f"TEACHER [{entry.entry_id}] {text.strip()}"
        for text in teacher_prose(entry, [], failed)
    ]


def code_message_view_lines(message: TranscriptMessage) -> list[str]:
    return [f"{message.role.upper()} [{message.id}] {message.text.strip()}"]


@dataclass
class CoverageSlot:
    message_id: str
    fp: str
    tokens: int
    lines: list[str]


@dataclass
class Coverage:
    slots: list[CoverageSlot]
    uncovered: list[int]
    covered_tokens: int
    uncovered_tokens: int
    covered_count: int
    uncovered_count: int


class SessionCoverage(BaseModel):
    total_messages: int
    covered_count: int
    uncovered_count: int
    covered_tokens: int
    uncovered_tokens: int
    running: bool
    last_folded_at: str | None
    failure_reason: str | None = None
    unreadable_reason: str | None = None


def coverage_of(
    messages: list[Entry], entries: list[CoverageEntry], session_id: str
) -> Coverage:
    failed = failed_output_call_ids(messages)
    roles = {
        "assistant": "assistant",
        "user": "user",
        "tool_result": "toolResult",
        "marker": "custom",
    }
    return coverage_of_slots(
        [
            slot_of(
                message.entry_id,
                roles[message.kind],
                message_view_lines(message, failed),
            )
            for message in messages
        ],
        entries,
        session_id,
    )


def code_coverage_of(
    messages: list[TranscriptMessage],
    entries: list[CoverageEntry],
    session_id: str,
    inherited: Set[str] = frozenset(),
) -> Coverage:
    return coverage_of_slots(
        [code_message_slot(message) for message in messages],
        entries,
        session_id,
        inherited,
    )


def code_message_slot(message: TranscriptMessage) -> CoverageSlot:
    return slot_of(message.id, message.role, code_message_view_lines(message))


def slot_of(message_id: str, role: str, lines: list[str]) -> CoverageSlot:
    payload = json.dumps([role, lines], ensure_ascii=False, separators=(",", ":"))
    return CoverageSlot(
        message_id,
        hashlib.sha256(payload.encode()).hexdigest(),
        math.ceil(len("\n".join(lines).encode("utf-16-le")) / 8),
        lines,
    )


def coverage_of_slots(
    slots: list[CoverageSlot],
    entries: list[CoverageEntry],
    session_id: str,
    inherited: Set[str] = frozenset(),
) -> Coverage:
    covered = {e.fp for e in entries if e.session_id == session_id} | inherited
    uncovered = [i for i, s in enumerate(slots) if s.tokens and s.fp not in covered]
    return Coverage(
        slots,
        uncovered,
        sum(s.tokens for s in slots if s.fp in covered),
        sum(slots[i].tokens for i in uncovered),
        sum(bool(s.tokens) and s.fp in covered for s in slots),
        len(uncovered),
    )


def batch_runs(
    slots: list[CoverageSlot], uncovered: list[int], budget: int
) -> list[list[CoverageSlot]]:
    if budget <= 0:
        return []
    runs: list[list[CoverageSlot]] = []
    current: list[CoverageSlot] = []
    tokens = 0
    for i in uncovered:
        slot = slots[i]
        if current and tokens + slot.tokens > budget:
            runs.append(current)
            current, tokens = [], 0
        current.append(slot)
        tokens += slot.tokens
    if current:
        runs.append(current)
    return runs
