from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import JsonValue

if TYPE_CHECKING:
    from verstehen.teaching.practice.ledger import PracticeLedger

from verstehen.store.entries import (
    REFERENCES,
    AssistantEntry,
    Entry,
    MarkerEntry,
    Reference,
    ToolCallPart,
    ToolResultEntry,
    UserImage,
    format_references,
    image_count_note,
    learner_images,
)
from verstehen.teaching.practice.schemas import (
    ACTION_TAGS,
    CONCLUDE_ACK_TEXT,
    NEXT_PROBLEM_TEXT,
    PRACTICE_CONCLUDE_TOOL,
    PRACTICE_PROBLEM_TOOL,
    THINKING_LABEL,
    WRAP_UP_TEXT,
    ActiveProblem,
    PracticeAction,
)
from verstehen.teaching.questions.validation import parse_json


def _clean_tool_call_ids(entries: Sequence[Entry]) -> set[str]:
    return {
        entry.tool_call_id
        for entry in entries
        if isinstance(entry, ToolResultEntry) and not entry.is_error
    }


@dataclass(frozen=True)
class ProblemScan:
    """The active problem, and whether a pose, conclusion, or dismissal decided it."""

    problem: ActiveProblem | None
    decided: bool


def scan_problem(entries: Sequence[Entry]) -> ProblemScan:
    """Scan newest first; an undecided scan may change when older entries are added."""
    clean_ids = _clean_tool_call_ids(entries)
    for entry in reversed(entries):
        if isinstance(entry, MarkerEntry):
            if entry.marker_type == "problem-dismissed":
                return ProblemScan(None, True)
            continue
        if isinstance(entry, AssistantEntry):
            for part in reversed(entry.parts):
                if not isinstance(part, ToolCallPart):
                    continue
                if part.tool_name == PRACTICE_CONCLUDE_TOOL:
                    if part.tool_call_id in clean_ids:
                        return ProblemScan(None, True)
                    continue
                if (
                    part.tool_name == PRACTICE_PROBLEM_TOOL
                    and part.tool_call_id in clean_ids
                ):
                    problem = ActiveProblem(
                        tool_call_id=part.tool_call_id, input=part.arguments
                    )
                    return ProblemScan(problem, True)
    return ProblemScan(None, False)


def active_problem_of(entries: Sequence[Entry]) -> ActiveProblem | None:
    """Find the newest cleanly posed problem with no clean conclusion or dismissal after it."""
    return scan_problem(entries).problem


def pending_problem_dismissal_of(entries: Sequence[Entry]) -> str | None:
    """Return the dismissed problem's tool_call_id if a dismissal marker awaits conclude synthesis."""
    clean_ids = _clean_tool_call_ids(entries)
    for entry in reversed(entries):
        if isinstance(entry, MarkerEntry):
            if entry.marker_type == "problem-dismissed":
                problem_call_id = (
                    entry.details.get("problem_call_id")
                    if isinstance(entry.details, dict)
                    else None
                )
                return (
                    problem_call_id
                    if isinstance(problem_call_id, str) and problem_call_id
                    else None
                )
            continue
        if isinstance(entry, AssistantEntry):
            for part in reversed(entry.parts):
                if (
                    isinstance(part, ToolCallPart)
                    and part.tool_name
                    in (PRACTICE_CONCLUDE_TOOL, PRACTICE_PROBLEM_TOOL)
                    and part.tool_call_id in clean_ids
                ):
                    return None
    return None


def problem_input_for_conclude(
    entries: Sequence[Entry], conclude_call_id: str
) -> dict[str, JsonValue] | None:
    """Find the arguments of the newest cleanly posed problem before the given conclude call."""
    conclude_entry_index = -1
    conclude_part_index = -1
    for entry_index, entry in enumerate(entries):
        if not isinstance(entry, AssistantEntry):
            continue
        for part_index, part in enumerate(entry.parts):
            if isinstance(part, ToolCallPart) and part.tool_call_id == conclude_call_id:
                conclude_entry_index = entry_index
                conclude_part_index = part_index
                break
        if conclude_entry_index >= 0:
            break
    if conclude_entry_index < 0:
        return None
    clean_ids = _clean_tool_call_ids(entries)
    for entry_index in range(conclude_entry_index, -1, -1):
        entry = entries[entry_index]
        if not isinstance(entry, AssistantEntry):
            continue
        parts = (
            entry.parts[:conclude_part_index]
            if entry_index == conclude_entry_index
            else entry.parts
        )
        for part in reversed(parts):
            if (
                isinstance(part, ToolCallPart)
                and part.tool_name == PRACTICE_PROBLEM_TOOL
                and part.tool_call_id in clean_ids
            ):
                raw = (
                    parse_json(part.arguments)
                    if isinstance(part.arguments, str)
                    else part.arguments
                )
                return raw if isinstance(raw, dict) else None
    return None


def model_solution_for_conclude(
    entries: Sequence[Entry], conclude_call_id: str
) -> str | None:
    """Return the committed modelSolution for the newest cleanly posed problem before this conclude."""
    problem_input = problem_input_for_conclude(entries, conclude_call_id)
    solution = (
        problem_input.get("modelSolution") if isinstance(problem_input, dict) else None
    )
    return solution if isinstance(solution, str) else None


def concluded_by_dismissal_pair(
    problem_call_id: str,
) -> tuple[AssistantEntry, ToolResultEntry]:
    """Synthesize a conclude(outcome='dismissed') call and ack pair for a dismissed problem."""
    call_id = f"call_conc_{problem_call_id}"
    return (
        AssistantEntry(
            provider="synthetic",
            model="synthetic-conclude",
            parts=[
                ToolCallPart(
                    tool_call_id=call_id,
                    tool_name=PRACTICE_CONCLUDE_TOOL,
                    arguments={"outcome": "dismissed"},
                )
            ],
        ),
        ToolResultEntry(
            tool_call_id=call_id,
            tool_name=PRACTICE_CONCLUDE_TOOL,
            text=CONCLUDE_ACK_TEXT,
            details={"outcome": "dismissed", "problem_call_id": problem_call_id},
            is_error=False,
        ),
    )


def has_problem_pose(results: Sequence[ToolResultEntry]) -> bool:
    """Whether a tool result batch contains a clean problem pose acknowledgement."""
    return any(
        not result.is_error
        and result.tool_name == PRACTICE_PROBLEM_TOOL
        and result.details is None
        for result in results
    )


def notes_with_quotes(text: str, references: Sequence[Reference]) -> str:
    quotes = format_references(references)
    return f"{quotes}\n\n{text}" if quotes else text


def thinking_notes(marker: MarkerEntry) -> str | None:
    """A saved practice-thinking message's notes with quotes above and an image note below; None when empty."""
    details = marker.details if isinstance(marker.details, dict) else {}
    text = details.get("text")
    text = text.strip() if isinstance(text, str) else ""
    images = image_count_note(len(learner_images(marker)))
    references = REFERENCES.validate_python(details.get("references") or [])
    if not text and not images and not references:
        return None
    notes = (
        notes_with_quotes(text, references) if text else format_references(references)
    )
    return "\n\n".join(part for part in (notes, images) if part)


def thinking_action(marker: MarkerEntry) -> PracticeAction | None:
    """Return the explicit dock action on a practice-thinking marker, or None for plain submits."""
    details = marker.details if isinstance(marker.details, dict) else {}
    action = details.get("action")
    if isinstance(action, str) and action in ACTION_TAGS:
        return action  # type: ignore[return-value]
    return None


def new_thinking_message(
    problem_call_id: str,
    text: str,
    references: Sequence[Reference] = (),
    images: Sequence[UserImage] = (),
    action: PracticeAction = "submit",
) -> MarkerEntry:
    details: dict[str, JsonValue] = {"problem_call_id": problem_call_id, "text": text}
    if references:
        details["references"] = REFERENCES.dump_python(list(references), mode="json")
    if images:
        details["images"] = [image.model_dump(mode="json") for image in images]
    body = notes_with_quotes(text, references)
    if action != "submit":
        details["action"] = action
        tag = ACTION_TAGS[action]
        content = f"{tag}\n{body}" if body.strip() else tag
    else:
        content = f"{THINKING_LABEL}:\n{body}"
    return MarkerEntry(
        marker_type="practice-thinking",
        content=content,
        details=details,
        display=True,
    )


def new_next_message(ledger: PracticeLedger | None = None) -> MarkerEntry:
    content = NEXT_PROBLEM_TEXT
    if ledger is not None:
        from verstehen.teaching.practice.ledger import format_practice_ledger_for_prompt

        content += format_practice_ledger_for_prompt(ledger)
    return MarkerEntry(
        marker_type="practice-next",
        content=content,
        details={},
        display=True,
    )


def new_wrap_up_message(ledger: PracticeLedger | None = None) -> MarkerEntry:
    content = WRAP_UP_TEXT
    if ledger is not None:
        from verstehen.teaching.practice.ledger import format_practice_ledger_for_prompt

        content += format_practice_ledger_for_prompt(ledger)
    return MarkerEntry(
        marker_type="practice-wrap-up",
        content=content,
        details={},
        display=True,
    )


def new_problem_dismissed_marker(problem_call_id: str) -> MarkerEntry:
    return MarkerEntry(
        marker_type="problem-dismissed",
        content="",
        details={"problem_call_id": problem_call_id},
        display=True,
    )
