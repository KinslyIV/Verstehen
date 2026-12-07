import json
from collections.abc import Iterator, Sequence
from typing import Literal

from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    ToolCallPart,
    ToolResultEntry,
)
from verstehen.teaching.questions.validation import QUESTION_SCHEMAS

LEGACY_PROBE_DONE_ACK = (
    "Assessment recorded — it is shown to the learner now and the teacher plans from it. "
    "Say your closing sentence and end your turn; the teaching phase takes over from here."
)


def is_clean_probe_result(entry: ToolResultEntry) -> bool:
    return (
        entry.tool_name == "probe_done"
        and not entry.is_error
        and not (isinstance(entry.details, dict) and entry.details.get("ok") is False)
    )


def probe_done_result_ids(entries: Sequence[Entry]) -> set[str]:
    calls: set[str] = set()
    results: set[str] = set()
    for entry in entries:
        if isinstance(entry, AssistantEntry) and entry.stop_reason not in (
            "error",
            "aborted",
        ):
            calls.update(
                part.tool_call_id
                for part in entry.parts
                if isinstance(part, ToolCallPart) and part.tool_name == "probe_done"
            )
        elif (
            isinstance(entry, ToolResultEntry)
            and entry.tool_call_id in calls
            and is_clean_probe_result(entry)
        ):
            results.add(entry.entry_id)
    return results


def has_probe_done(entries: Sequence[Entry]) -> bool:
    return bool(probe_done_result_ids(entries))


def tagged_node_ids(entry: Entry) -> Iterator[str]:
    if not isinstance(entry, AssistantEntry):
        return
    for part in entry.parts:
        if not isinstance(part, ToolCallPart) or part.tool_name not in (
            "quiz",
            "explain",
        ):
            continue
        arguments = part.arguments
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                continue
        node_id = arguments.get("nodeId") if isinstance(arguments, dict) else None
        if isinstance(node_id, str) and node_id:
            yield node_id


def phase_at(
    entries: Sequence[Entry], index: int | None = None
) -> Literal["probe", "plan", "teach"]:
    if index is not None:
        entries = entries[: max(0, index + 1)]
    concluded = probe_done_result_ids(entries)
    phase: Literal["probe", "plan", "teach"] = "probe"
    for entry in entries:
        if phase == "probe" and entry.entry_id in concluded:
            phase = "plan"
        elif phase == "plan" and next(tagged_node_ids(entry), None) is not None:
            return "teach"
    return phase


def tail_ignoring_display_markers(entries: Sequence[Entry]) -> Sequence[Entry]:
    end = len(entries)
    while (
        end
        and isinstance(entry := entries[end - 1], MarkerEntry)
        and entry.marker_type
        in ("side-question", "side-question-told", "plan-block", "compaction")
    ):
        end -= 1
    return entries if end == len(entries) else entries[:end]


def _is_send_to_user_batch(tail: Sequence[Entry], start: int, end: int) -> bool:
    if start >= end or not start:
        return False
    owner = tail[start - 1]
    return (
        isinstance(owner, AssistantEntry)
        and owner.stop_reason not in ("error", "aborted")
        and all(
            part.tool_name == "send_to_user"
            for part in owner.parts
            if isinstance(part, ToolCallPart)
        )
        and all(
            isinstance(entry, ToolResultEntry) and entry.tool_name == "send_to_user"
            for entry in tail[start:end]
        )
    )


def handoff_owed(entries: Sequence[Entry]) -> bool:
    tail = tail_ignoring_display_markers(entries)
    if not tail:
        return False
    closing = tail[-1]
    legacy_closing = (
        closing.kind == "assistant"
        and closing.stop_reason in ("stop", "length")
        and all(part.type != "tool_call" for part in closing.parts)
    )
    end = len(tail) - 1 if legacy_closing else len(tail)
    start = end
    while start and tail[start - 1].kind == "tool_result":
        start -= 1
    while _is_send_to_user_batch(tail, start, end):
        legacy_closing = True
        end = start - 1
        start = end
        while start and tail[start - 1].kind == "tool_result":
            start -= 1
    if start == end or not start or tail[start - 1].kind != "assistant":
        return False
    concluded = probe_done_result_ids(tail[start - 1 : end])
    for entry in reversed(tail[start:end]):
        assert isinstance(entry, ToolResultEntry)
        if entry.entry_id in concluded and (
            not legacy_closing or entry.text == LEGACY_PROBE_DONE_ACK
        ):
            return True
        if (
            entry.tool_name in QUESTION_SCHEMAS
            and isinstance(entry.details, dict)
            and (
                (entry.is_error and entry.details.get("question_recovery") is True)
                or (
                    not entry.is_error
                    and entry.details.get("kind") in ("quiz", "ask", "explain")
                    and not entry.details.get("dismissed")
                )
            )
        ):
            return False
    return False
