import json
import re
from collections.abc import Sequence

from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
    format_references,
    format_user_entry_text,
    image_count_note,
)
from verstehen.store.external_conversations import TranscriptMessage
from verstehen.teaching.phases import probe_done_result_ids
from verstehen.teaching.plan.history import result_tree
from verstehen.teaching.plan.tree import PlanTree
from verstehen.teaching.practice.schemas import (
    ACTION_TAGS,
    PRACTICE_CONCLUDE_TOOL,
    PRACTICE_PROBLEM_TOOL,
    PRACTICE_SUMMARY_TOOL,
)
from verstehen.teaching.practice.state import thinking_action, thinking_notes
from verstehen.teaching.prose import failed_output_call_ids, teacher_prose
from verstehen.teaching.questions.corrections import (
    assessment_corrections,
    without_verdict,
)
from verstehen.teaching.questions.inputs import QuestionAnswer
from verstehen.teaching.questions.pending import question_calls_of
from verstehen.teaching.questions.validation import QUESTION_SCHEMAS, parse_json

DEFAULT_TRANSCRIPT_LIMIT = 30
MAX_TRANSCRIPT_LIMIT = 50
MAX_TRANSCRIPT_CHARS = 24_000
MAX_TRANSCRIPT_TITLE_CHARS = 500
BASE64_DATA_URL_RE = re.compile(
    r"data:[^\s,\"')>\]]*;base64,[A-Za-z0-9+/=_%-]+",
    re.IGNORECASE,
)


def _strip_data_urls(text: str) -> str:
    return BASE64_DATA_URL_RE.sub("[base64 data URL omitted]", text)


def _as_dict(raw: object) -> dict[str, object]:
    parsed = parse_json(raw) if isinstance(raw, str) else raw
    return parsed if isinstance(parsed, dict) else {}


def _format_plan(tree: PlanTree) -> str | None:
    titles = [node.title.strip() for node in tree.nodes if node.title.strip()]
    return "[PLAN] " + " → ".join(titles) if titles else None


def _format_question_answer(result: ToolResultEntry) -> str | None:
    if not isinstance(result.details, dict) or not isinstance(
        result.details.get("question_text"), str
    ):
        return None
    try:
        answer = QuestionAnswer.model_validate(result.details)
    except Exception:
        return None
    header = f"[QUESTION ({result.tool_name})] {answer.question_text.strip()}"
    if answer.dismissed:
        return f"{header}\n[ANSWER] (skipped)"
    parts: list[str] = []
    if answer.options:
        chosen = {opt.index for opt in answer.answers}
        selected = [opt.label for opt in answer.options if opt.index in chosen]
        if selected:
            parts.append("Selected: " + ", ".join(selected))
    if answer.other:
        parts.append(f"Other: {answer.other}")
    if answer.text:
        parts.append(f"Answer: {answer.text}")
    if answer.dont_know:
        parts.append("Answer: I don't know")
    if answer.kind == "quiz" and not answer.dont_know and answer.correct is not None:
        parts.append(f"Verdict: {'correct' if answer.correct else 'incorrect'}")
    if answer.confidence is not None:
        parts.append(f"Confidence: {answer.confidence:g}%")
    thinking = answer.thinking if answer.thinking is not None else answer.note
    if thinking and thinking.strip():
        parts.append(f"Thinking: {thinking.strip()}")
    if answer.references:
        parts.append(f"Quotes: {format_references(answer.references)}")
    if answer.images:
        parts.append(image_count_note(len(answer.images)))
    body = " | ".join(parts) if parts else "(answered)"
    return f"{header}\n[ANSWER] {body}"


def readable_items(entries: Sequence[Entry]) -> list[str]:
    """One text per conversation item; an item's index is `read_session`'s `offset`."""
    succeeded_calls: set[str] = set()
    plan_trees: dict[str, PlanTree] = {}
    corrections = assessment_corrections(entries)
    failed_outputs = failed_output_call_ids(entries)
    accepted_probe_results = probe_done_result_ids(entries)
    accepted_probe_dones = {
        entry.tool_call_id
        for entry in entries
        if isinstance(entry, ToolResultEntry)
        and entry.entry_id in accepted_probe_results
    }
    answerable_questions = {
        call.part.tool_call_id
        for call in question_calls_of(entries)
        if call.status == "answerable"
    }
    for entry in entries:
        if isinstance(entry, ToolResultEntry) and not entry.is_error:
            succeeded_calls.add(entry.tool_call_id)
            if (tree := result_tree(entry)) is not None:
                plan_trees[entry.tool_call_id] = tree

    items: list[str] = []
    for entry in entries:
        if isinstance(entry, UserEntry):
            if entry.text.strip() or entry.images:
                text = format_user_entry_text(entry, include_image_note=True).strip()
                items.append(_strip_data_urls(f"[USER] {text}"))
        elif isinstance(entry, AssistantEntry):
            blocks = [
                text.strip()
                for text in teacher_prose(entry, entries, failed_outputs)
                if text.strip()
            ]
            for part in entry.parts:
                if not isinstance(part, ToolCallPart):
                    continue
                args = _as_dict(part.arguments)
                if part.tool_name == "plan_init":
                    tree = plan_trees.pop(part.tool_call_id, None)
                    if tree is not None and (plan_line := _format_plan(tree)):
                        blocks.append(plan_line)
                elif (
                    part.tool_name == "probe_done"
                    and part.tool_call_id in accepted_probe_dones
                ):
                    assessment = args.get("assessment")
                    summary = (
                        assessment.get("summary")
                        if isinstance(assessment, dict)
                        else None
                    )
                    if isinstance(summary, str) and summary.strip():
                        blocks.append(f"[PROBE CONCLUDED] {summary.strip()}")
                    else:
                        blocks.append("[PROBE CONCLUDED]")
                elif (
                    part.tool_name == PRACTICE_PROBLEM_TOOL
                    and part.tool_call_id in succeeded_calls
                ):
                    stmt = args.get("statement")
                    if isinstance(stmt, str) and stmt.strip():
                        blocks.append(f"[PROBLEM] {stmt.strip()}")
                elif (
                    part.tool_name == PRACTICE_CONCLUDE_TOOL
                    and part.tool_call_id in succeeded_calls
                ):
                    outcome = args.get("outcome", "")
                    verdict = args.get("verdict", "")
                    blocks.append(f"[CONCLUDED ({outcome})] {verdict}".strip())
                elif (
                    part.tool_name == PRACTICE_SUMMARY_TOOL
                    and part.tool_call_id in succeeded_calls
                ):
                    lines: list[str] = []
                    summary = args.get("summary")
                    if isinstance(summary, str) and summary.strip():
                        lines.append(f"[PRACTICE SUMMARY] {summary.strip()}")
                    else:
                        lines.append("[PRACTICE SUMMARY]")
                    for key, label in (
                        ("solid", "Solid"),
                        ("needsPractice", "Needs more practice"),
                        ("remedialTeach", "Needs remedial teaching"),
                    ):
                        bucket = args.get(key)
                        if isinstance(bucket, list) and bucket:
                            lines.append(f"{label}:")
                            for item in bucket:
                                if not isinstance(item, dict):
                                    continue
                                area = str(item.get("area", "")).strip()
                                note = str(item.get("note", "")).strip()
                                if area or note:
                                    lines.append(
                                        f"- {area}: {note}"
                                        if area and note
                                        else f"- {area or note}"
                                    )
                    blocks.append("\n".join(lines))
                elif (
                    part.tool_name == "prepare_session"
                    and part.tool_call_id in succeeded_calls
                ):
                    kind = args.get("kind", "teach")
                    prompt = args.get("opening_prompt", "")
                    blocks.append(f"[PREPARED SESSION ({kind})] {prompt}".strip())
                elif (
                    part.tool_name in QUESTION_SCHEMAS
                    and part.tool_call_id in answerable_questions
                ):
                    q = args.get("question")
                    if isinstance(q, str) and q.strip():
                        blocks.append(f"[OPEN QUESTION ({part.tool_name})] {q.strip()}")
            if blocks:
                items.append(_strip_data_urls("[ASSISTANT] " + "\n\n".join(blocks)))
        elif isinstance(entry, ToolResultEntry) and not entry.is_error:
            if entry.tool_name in QUESTION_SCHEMAS:
                correction = corrections.get(entry.entry_id)
                if formatted := _format_question_answer(
                    without_verdict(entry) if correction else entry
                ):
                    items.append(
                        _strip_data_urls(
                            f"{formatted}\n{correction}" if correction else formatted
                        )
                    )
            elif (tree := plan_trees.pop(entry.tool_call_id, None)) is not None:
                if plan_line := _format_plan(tree):
                    items.append(_strip_data_urls(plan_line))
        elif isinstance(entry, MarkerEntry):
            if entry.marker_type == "practice-thinking":
                action = thinking_action(entry)
                notes = thinking_notes(entry)
                if action is not None:
                    tag = ACTION_TAGS[action]
                    items.append(_strip_data_urls(f"{tag} {notes}" if notes else tag))
                elif notes:
                    items.append(_strip_data_urls(f"[THINKING] {notes}"))
            elif entry.marker_type == "practice-next":
                items.append("[NEXT PROBLEM]")
            elif entry.marker_type == "practice-wrap-up":
                items.append("[WRAP UP]")
            elif entry.marker_type == "problem-dismissed":
                items.append("[PROBLEM DISMISSED]")
            elif entry.marker_type == "compaction":
                items.append(_strip_data_urls(f"[COMPACTION] {entry.content.strip()}"))
            elif entry.marker_type in (
                "settings-proposal-outcome",
                "graph-proposal-outcome",
                "syllabus-proposal-outcome",
            ):
                items.append(_strip_data_urls(entry.content.strip()))
            elif entry.marker_type == "graph-context":
                items.append(
                    _strip_data_urls(f"[GRAPH CONTEXT] {entry.content.strip()}")
                )
    return items


def code_item(message: TranscriptMessage) -> str:
    """A Code session's prose message as one readable item."""
    tag = "[USER]" if message.role == "learner" else "[ASSISTANT]"
    return _strip_data_urls(f"{tag} {message.text}")


def _serialize_transcript(
    *,
    session_id: str,
    title: str,
    kind: str,
    total: int,
    offset: int,
    limit: int,
    next_offset: int | None,
    truncated: bool,
    page: list[dict[str, object]],
) -> str:
    payload: dict[str, object] = {
        "session_id": session_id,
        "title": title,
        "kind": kind,
        "total": total,
        "offset": offset,
        "limit": limit,
        "returned": len(page),
        "next_offset": next_offset,
        "truncated_by_char_cap": truncated,
        "items": page,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def format_session_transcript(
    entries: Sequence[Entry],
    offset: int = 0,
    limit: int = DEFAULT_TRANSCRIPT_LIMIT,
    max_chars: int = MAX_TRANSCRIPT_CHARS,
    *,
    session_id: str = "",
    title: str = "",
    kind: str = "teach",
) -> str:
    """Format a session's entries with `format_transcript_items`."""
    return format_transcript_items(
        readable_items(entries),
        offset,
        limit,
        max_chars,
        session_id=session_id,
        title=title,
        kind=kind,
    )


def format_transcript_items(
    items: Sequence[str],
    offset: int = 0,
    limit: int = DEFAULT_TRANSCRIPT_LIMIT,
    max_chars: int = MAX_TRANSCRIPT_CHARS,
    *,
    session_id: str = "",
    title: str = "",
    kind: str = "teach",
) -> str:
    """Format readable session items with pagination and a serialized JSON character cap."""
    total = len(items)
    start = max(0, offset)
    clamped_limit = max(1, min(limit, MAX_TRANSCRIPT_LIMIT))
    page: list[dict[str, object]] = []
    truncated_item = False
    index = start
    end = min(total, start + clamped_limit)
    safe_title = _strip_data_urls(title)
    if len(safe_title) > MAX_TRANSCRIPT_TITLE_CHARS:
        safe_title = safe_title[: MAX_TRANSCRIPT_TITLE_CHARS - 1] + "…"

    def render_with_title(
        candidate_title: str,
        candidate_page: list[dict[str, object]],
        next_idx: int,
        was_truncated: bool,
    ) -> str:
        return _serialize_transcript(
            session_id=session_id,
            title=candidate_title,
            kind=kind,
            total=total,
            offset=start,
            limit=clamped_limit,
            next_offset=next_idx if next_idx < total else None,
            truncated=was_truncated or (next_idx < end),
            page=candidate_page,
        )

    if len(render_with_title(safe_title, [], start, True)) > max_chars:
        low, high = 0, len(safe_title)
        while low < high:
            mid = (low + high + 1) // 2
            trial_title = (
                (safe_title[:mid] + "…") if mid < len(safe_title) else safe_title
            )
            if len(render_with_title(trial_title, [], start, True)) <= max_chars:
                low = mid
            else:
                high = mid - 1
        safe_title = (safe_title[:low] + "…") if low > 0 else ""

    def render(
        candidate_page: list[dict[str, object]],
        next_idx: int,
        was_truncated: bool,
    ) -> str:
        return render_with_title(safe_title, candidate_page, next_idx, was_truncated)

    while index < end:
        text = items[index]
        item_row: dict[str, object] = {"index": index, "text": text}
        candidate: list[dict[str, object]] = [*page, item_row]
        fits_now = len(render(candidate, index + 1, False)) <= max_chars
        fits_if_stopped_later = (
            index + 1 == end or len(render(candidate, index + 1, True)) <= max_chars
        )
        if not (fits_now and fits_if_stopped_later):
            if not page:
                suffix = "… [truncated to fit budget]"
                low, high = 0, len(text)
                while low < high:
                    mid = (low + high + 1) // 2
                    trial_row: dict[str, object] = {
                        "index": index,
                        "text": text[:mid] + suffix,
                    }
                    trial: list[dict[str, object]] = [trial_row]
                    if len(render(trial, index + 1, True)) <= max_chars:
                        low = mid
                    else:
                        high = mid - 1
                final_row: dict[str, object] = {
                    "index": index,
                    "text": text[:low] + suffix,
                }
                page = [final_row]
                index += 1
                truncated_item = True
            break
        page = candidate
        index += 1

    return render(page, index, truncated_item)
