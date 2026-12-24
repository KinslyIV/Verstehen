from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from pydantic import ValidationError

from verstehen.store.entries import (
    ENTRY,
    AssistantEntry,
    Entry,
    MarkerEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.evidence_query import MAX_SAFE_INTEGER
from verstehen.store.session_evidence import SavedSessionRecord
from verstehen.store.side_chats import SideThread
from verstehen.teaching.practice.schemas import (
    PRACTICE_CONCLUDE_TOOL,
    PRACTICE_PROBLEM_TOOL,
)
from verstehen.teaching.questions.corrections import assessment_corrections
from verstehen.teaching.questions.inputs import (
    QUESTION_KINDS,
    displayed_option_letter,
)
from verstehen.teaching.questions.validation import (
    DISPLAY_SCHEMAS,
    parse_json,
    prepare_question_arguments,
)

EvidenceKind = Literal[
    "learner_text", "tutor_text", "question", "answer", "problem", "work", "outcome"
]


@dataclass(frozen=True)
class SourcePosition:
    message_id: str
    message_index: int
    part_index: int
    at_ms: int | None


@dataclass
class EvidenceEvent:
    """One `events` row; options and choices hold decoded `{label, index?, letter?}` entries."""

    position: SourcePosition
    kind: EvidenceKind
    text: str | None = None
    context: str | None = None
    tool: str | None = None
    call_id: str | None = None
    node_id: str | None = None
    question_type: str | None = None
    pose: SourcePosition | None = None
    options: list[dict[str, object]] | None = None
    choices: list[dict[str, object]] | None = None
    other_text: str | None = None
    thinking: str | None = None
    reading_thinking: str | None = None
    correct: bool | None = None
    dont_know: bool | None = None
    dismissed: bool | None = None
    confidence: int | None = None
    reveal_text: str | None = None
    outcome: str | None = None
    rung: str | None = None
    miss_class: str | None = None


@dataclass(frozen=True)
class SideMessage:
    thread_id: str
    message_index: int
    message_id: str
    at_ms: int | None
    role: Literal["user", "assistant"]
    text: str
    anchor_message_id: str | None


@dataclass
class SavedEvidence:
    session_id: str
    title: str
    kind: Literal["teach", "practice"]
    created_at: str
    updated_at: str
    events: list[EvidenceEvent] = field(default_factory=list)
    side_messages: list[SideMessage] = field(default_factory=list)


@dataclass
class CallOccurrence:
    owner: AssistantEntry
    part: ToolCallPart
    position: SourcePosition
    result: ToolResultEntry | None = None
    result_index: int | None = None
    batch_result: bool = False


@dataclass
class ActiveProblem:
    pose: CallOccurrence
    solution: str | None


def text(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def boolean(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def integer(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if abs(value) <= MAX_SAFE_INTEGER else None


def utc(moment: datetime) -> datetime:
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(UTC)


def iso_utc(moment: datetime) -> str:
    return utc(moment).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def epoch_ms(moment: datetime) -> int:
    return round(utc(moment).timestamp() * 1000)


def arguments_of(part: ToolCallPart) -> Mapping[str, object]:
    raw = (
        parse_json(part.arguments)
        if isinstance(part.arguments, str)
        else part.arguments
    )
    return raw if isinstance(raw, dict) else {}


def position(entry: Entry, index: int, part: int = 0) -> SourcePosition:
    return SourcePosition(entry.entry_id, index, part, epoch_ms(entry.created_at))


def occurrences(entries: Sequence[Entry]) -> dict[tuple[int, int], CallOccurrence]:
    """Each tool call by (entry, part); a result resolves to the newest earlier call with its id."""
    calls: dict[tuple[int, int], CallOccurrence] = {}
    latest: dict[str, CallOccurrence | None] = {}
    latest_assistant: str | None = None
    for index, entry in enumerate(entries):
        if isinstance(entry, AssistantEntry):
            latest_assistant = entry.entry_id
            seen: set[str] = set()
            for part_index, part in enumerate(entry.parts):
                if not isinstance(part, ToolCallPart):
                    continue
                call = CallOccurrence(entry, part, position(entry, index, part_index))
                calls[index, part_index] = call
                latest[part.tool_call_id] = None if part.tool_call_id in seen else call
                seen.add(part.tool_call_id)
        elif isinstance(entry, ToolResultEntry):
            call = latest.get(entry.tool_call_id)
            if call is None or call.result or call.part.tool_name != entry.tool_name:
                continue
            call.result, call.result_index = entry, index
            call.batch_result = call.owner.entry_id == latest_assistant
    return calls


def option_order(value: object) -> dict[str, int] | None:
    """The saved letter → original index map, only when every index is a safe integer."""
    if not isinstance(value, dict):
        return None
    numbers = {str(key): integer(item) for key, item in value.items()}
    order = {key: number for key, number in numbers.items() if number is not None}
    return order if len(order) == len(numbers) else None


def rendered_options(
    value: object, order: dict[str, int] | None
) -> list[dict[str, object]] | None:
    if not isinstance(value, list):
        return None
    rendered: list[dict[str, object]] = []
    for saved in value:
        if isinstance(saved, str):
            if text(saved):
                rendered.append({"label": saved})
            continue
        label = text(saved.get("label")) if isinstance(saved, dict) else None
        if label is None:
            continue
        assert isinstance(saved, dict)
        choice: dict[str, object] = {"label": label}
        index = integer(saved.get("index"))
        if index is not None:
            choice["index"] = index
        letter = text(saved.get("letter")) or (
            displayed_option_letter(order, index) if index is not None else None
        )
        if letter:
            choice["letter"] = letter
        rendered.append(choice)
    return rendered or None


def question_input(
    name: str, arguments: Mapping[str, object]
) -> dict[str, object] | None:
    """The question's display-valid arguments, or None when they never rendered."""
    prepared = prepare_question_arguments(arguments)
    try:
        DISPLAY_SCHEMAS[name].model_validate(prepared)
    except ValidationError:
        return None
    return prepared if isinstance(prepared, dict) else None


def question_evidence(
    call: CallOccurrence,
) -> tuple[EvidenceEvent, EvidenceEvent | None] | None:
    part, result = call.part, call.result
    if part.tool_name not in QUESTION_KINDS or (result and result.is_error):
        return None
    expected = QUESTION_KINDS[part.tool_name]
    details = result.details if result else None
    saved = (
        details
        if isinstance(details, dict)
        and text(details.get("question_text"))
        and details.get("kind") in (None, expected)
        else None
    )
    arguments = arguments_of(part)
    parsed = question_input(part.tool_name, arguments)
    question = text(parsed.get("question")) if parsed else None
    question = question or (text(saved.get("question_text")) if saved else None)
    if question is None:
        return None
    raw_options = parsed.get("options") if parsed else None
    options = (
        [
            {"label": option["label"]}
            for option in raw_options
            if text(option.get("label"))
        ]
        if isinstance(raw_options, list) and raw_options
        else None
    )
    role = parsed.get("type") if parsed else None
    role = role if role in ("predict", "check") else None
    if role is None and saved and saved.get("question_type") in ("predict", "check"):
        role = saved["question_type"]
    pose = EvidenceEvent(
        call.position,
        "question",
        text=question,
        context=text(parsed.get("details")) if parsed else None,
        tool=part.tool_name,
        call_id=part.tool_call_id,
        node_id=text(arguments.get("nodeId")),
        question_type=role if isinstance(role, str) else None,
        options=options or None,
    )
    if result is None or call.result_index is None or saved is None:
        return pose, None
    answer = EvidenceEvent(
        position(result, call.result_index),
        "answer",
        tool=part.tool_name,
        call_id=part.tool_call_id,
        pose=call.position,
    )
    if saved.get("dismissed") is True:
        answer.dismissed = True
        return pose, answer
    order = option_order(saved.get("option_order"))
    quiz = expected == "quiz" and saved.get("dont_know") is not True
    answer.text = text(saved.get("text"))
    answer.choices = rendered_options(saved.get("answers"), order)
    answer.other_text = text(saved.get("other"))
    thinking = saved.get("thinking")
    answer.thinking = text(thinking if thinking is not None else saved.get("note"))
    answer.reading_thinking = text(saved.get("reading_thinking"))
    answer.dont_know = boolean(saved.get("dont_know"))
    answer.correct = boolean(saved.get("correct")) if quiz else None
    answer.dismissed = boolean(saved.get("dismissed"))
    answer.confidence = integer(saved.get("confidence")) if quiz else None
    recorded = (
        answer.text
        or answer.choices
        or answer.other_text
        or answer.thinking
        or answer.reading_thinking
        or answer.dont_know
        or answer.correct is not None
        or text(saved.get("answered_at"))
    )
    if not recorded:
        return pose, None
    answer.options = rendered_options(saved.get("options"), order)
    if expected == "quiz":
        source = parsed.get("explanation") if parsed else saved.get("explanation")
        answer.reveal_text = text(source)
    elif expected == "explain":
        source = parsed.get("correctAnswer") if parsed else saved.get("committed")
        answer.reveal_text = text(source)
    return pose, answer


def clean_call(call: CallOccurrence) -> bool:
    stop = call.owner.stop_reason
    return stop not in ("aborted", "error") and not (
        stop == "length" and call.result is None
    )


def side_evidence(threads: Sequence[SideThread]) -> list[SideMessage]:
    return [
        SideMessage(
            thread.id,
            index,
            message.id,
            epoch_ms(message.created_at),
            message.role,
            message.text,
            text(thread.anchor.entry_id),
        )
        for thread in threads
        for index, message in enumerate(thread.messages)
        if not message.pending
    ]


def project_entries(entries: Sequence[Entry]) -> list[EvidenceEvent]:
    """Project original learner-facing evidence: prose, questions and answers, problems, work, outcomes."""
    calls = occurrences(entries)
    corrections = assessment_corrections(entries)
    events: list[EvidenceEvent] = []
    result_events: dict[int, EvidenceEvent] = {}
    active: ActiveProblem | None = None
    for index, entry in enumerate(entries):
        if isinstance(entry, UserEntry):
            if text(entry.text):
                events.append(
                    EvidenceEvent(
                        position(entry, index), "learner_text", text=entry.text
                    )
                )
        elif isinstance(entry, AssistantEntry):
            for part_index, part in enumerate(entry.parts):
                if isinstance(part, TextPart):
                    if text(part.text):
                        events.append(
                            EvidenceEvent(
                                position(entry, index, part_index),
                                "tutor_text",
                                text=part.text,
                            )
                        )
                    continue
                call = calls.get((index, part_index))
                if (
                    not isinstance(part, ToolCallPart)
                    or call is None
                    or not clean_call(call)
                ):
                    continue
                metadata = {"tool": part.tool_name, "call_id": part.tool_call_id}
                if part.tool_name == "send_to_user":
                    prose = text(arguments_of(part).get("message"))
                    if prose and not (call.result and call.result.is_error):
                        events.append(
                            EvidenceEvent(
                                call.position, "tutor_text", text=prose, **metadata
                            )
                        )
                    continue
                question = question_evidence(call)
                if question:
                    events.append(question[0])
                    if question[1] and call.result_index is not None:
                        answer = question[1]
                        if correction := corrections.get(answer.position.message_id):
                            answer.correct = None
                            answer.reveal_text = correction
                            answer.context = correction
                        result_events[call.result_index] = answer
                    continue
                result = call.result
                if (
                    not call.batch_result
                    or result is None
                    or call.result_index is None
                    or result.is_error
                ):
                    continue
                arguments = arguments_of(part)
                if part.tool_name == PRACTICE_CONCLUDE_TOOL:
                    outcome = text(arguments.get("outcome"))
                    if (
                        outcome == "dismissed"
                        and entry.provider == "synthetic"
                        and entry.model == "synthetic-conclude"
                    ):
                        continue
                    row = EvidenceEvent(
                        position(result, call.result_index),
                        "outcome",
                        pose=active.pose.position if active else None,
                        outcome=outcome,
                        **metadata,
                    )
                    if outcome == "dismissed":
                        row.dismissed = True
                    elif outcome == "voided":
                        row.text = text(arguments.get("verdict"))
                    else:
                        row.text = text(arguments.get("verdict"))
                        row.rung = text(arguments.get("rung"))
                        row.miss_class = text(arguments.get("missClass"))
                        row.reveal_text = (active.solution if active else None) or text(
                            arguments.get("solutionReveal")
                        )
                    result_events[call.result_index] = row
                    active = None
                    continue
                statement = text(arguments.get("statement"))
                if part.tool_name != PRACTICE_PROBLEM_TOOL or statement is None:
                    continue
                active = ActiveProblem(call, text(arguments.get("modelSolution")))
                events.append(
                    EvidenceEvent(call.position, "problem", text=statement, **metadata)
                )
        elif isinstance(entry, ToolResultEntry):
            if row := result_events.get(index):
                events.append(row)
        elif isinstance(entry, MarkerEntry):
            details = entry.details if isinstance(entry.details, dict) else {}
            problem_id = details.get("problem_call_id")
            pose = (
                active.pose
                if active and active.pose.part.tool_call_id == problem_id
                else None
            )
            if entry.marker_type == "practice-thinking" and text(details.get("text")):
                work = details["text"]
                assert isinstance(work, str)
                events.append(
                    EvidenceEvent(
                        position(entry, index),
                        "work",
                        text=work,
                        pose=pose.position if pose else None,
                    )
                )
            elif entry.marker_type == "problem-dismissed" and text(problem_id):
                events.append(
                    EvidenceEvent(
                        position(entry, index),
                        "outcome",
                        outcome="dismissed",
                        dismissed=True,
                        pose=pose.position if pose else None,
                    )
                )
                if pose:
                    active = None
    return events


def project_session(record: SavedSessionRecord) -> SavedEvidence | None:
    """The session's evidence from every saved entry, compacted or not; None when unreadable."""
    session = record.session
    if record.corrupt or session is None:
        return None
    try:
        entries = [ENTRY.validate_json(payload) for payload in record.payloads]
    except ValidationError:
        return None
    if session.kind not in ("teach", "practice"):
        return None
    return SavedEvidence(
        session.id,
        session.title,
        session.kind,
        iso_utc(session.created_at),
        iso_utc(session.updated_at),
        project_entries(entries),
        side_evidence(record.side_threads),
    )
