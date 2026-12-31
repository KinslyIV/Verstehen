import json
from collections.abc import Sequence
from datetime import UTC, datetime

from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    ToolCallPart,
    format_user_entry_text,
    image_count_note,
    learner_images,
)
from verstehen.store.model_identity import (
    CHATGPT_PROVIDER,
    CODEX_PROVIDER,
    ModelIdentity,
)
from verstehen.teaching.plan.history import current_plan
from verstehen.teaching.plan.tree import derive_plan_statuses
from verstehen.teaching.questions.corrections import (
    assessment_corrections,
    without_verdict,
)

KEEP_RECENT_TOKENS = 20_000
IMAGE_TOKEN_ESTIMATE = 1_200
COMPACTION_RESERVE_TOKENS = 16_384
DEFAULT_COMPACTION_LIMIT = 150_000
SUMMARY_TOOL_RESULT_TRUNCATE = 2_000
COMPACTED_HISTORY_HEADER = "[SESSION HISTORY COMPACTED] The transcript before this point was summarized to fit the context window; the summary below replaces it. Everything after this message is the verbatim recent transcript."
SUMMARIZER_SYSTEM_PROMPT = "You are the session-compaction summarizer for a tutoring agent. You receive the transcript span to summarize and write exactly the summary the instructions demand — nothing else, no preamble, no meta-commentary."


def text_chars(text: str) -> int:
    """Count UTF-16 code units, as in LearnHarness."""
    return len(text.encode("utf-16-le", errors="surrogatepass")) // 2


def argument_text(part: ToolCallPart) -> str:
    arguments = part.arguments
    if isinstance(arguments, str):
        return arguments
    return json.dumps(arguments, ensure_ascii=False, separators=(",", ":"))


def has_output_floor(entry: AssistantEntry, model: ModelIdentity | None) -> bool:
    """Whether reported output tokens bound the estimate: same-model ChatGPT or Codex replies with signed thinking."""
    return (
        model is not None
        and entry.provider in (CHATGPT_PROVIDER, CODEX_PROVIDER)
        and (entry.provider, entry.model) == (model.provider, model.model)
        and entry.stop_reason not in ("aborted", "error")
        and entry.usage is not None
        and entry.usage.output_tokens > 0
        and any(part.type == "thinking" and part.signature for part in entry.parts)
    )


def estimate_entry_tokens(entry: Entry, model: ModelIdentity | None = None) -> int:
    chars = 0
    if isinstance(entry, AssistantEntry):
        for part in entry.parts:
            if part.type == "text":
                chars += text_chars(part.text)
            elif part.type == "thinking":
                chars += text_chars(part.thinking)
            else:
                chars += text_chars(part.tool_name) + text_chars(argument_text(part))
    elif entry.kind == "user":
        chars = text_chars(format_user_entry_text(entry))
    else:
        chars = text_chars(entry.content if entry.kind == "marker" else entry.text)
    tokens = (chars + 3) // 4 + IMAGE_TOKEN_ESTIMATE * len(learner_images(entry))
    if isinstance(entry, AssistantEntry) and has_output_floor(entry, model):
        assert entry.usage is not None
        return max(tokens, entry.usage.output_tokens)
    return tokens


def last_usage_index(entries: Sequence[Entry]) -> int | None:
    for index in range(len(entries) - 1, -1, -1):
        entry = entries[index]
        if entry.kind == "marker" and entry.marker_type == "compaction":
            break
        if (
            isinstance(entry, AssistantEntry)
            and entry.stop_reason not in ("aborted", "error")
            and entry.usage is not None
            and entry.usage.context_tokens
        ):
            return index
    return None


def estimate_context_tokens(
    entries: Sequence[Entry], model: ModelIdentity | None = None
) -> tuple[int, int | None]:
    index = last_usage_index(entries)
    if index is None:
        return sum(estimate_entry_tokens(entry, model) for entry in entries), None
    anchor = entries[index]
    assert isinstance(anchor, AssistantEntry) and anchor.usage is not None
    return anchor.usage.context_tokens + sum(
        estimate_entry_tokens(entry, model) for entry in entries[index + 1 :]
    ), index


def context_budget(context_limit: int) -> int:
    """The window left for input: the reserve never takes more than half a small one."""
    return max(1, context_limit - min(COMPACTION_RESERVE_TOKENS, context_limit // 2))


def effective_limit(setting: int | None, context_limit: int | None) -> int:
    limit = DEFAULT_COMPACTION_LIMIT if setting is None else setting
    return limit if context_limit is None else min(limit, context_budget(context_limit))


def has_model_content(entry: Entry) -> bool:
    if entry.kind != "marker":
        return True
    return entry.marker_type not in ("plan-block", "problem-dismissed") and (
        entry.marker_type != "side-question" or bool(entry.content)
    )


def is_failed_assistant(entry: Entry) -> bool:
    """Failed or aborted replies never become a cut point nor fill the kept tail."""
    return entry.kind == "assistant" and entry.stop_reason in ("error", "aborted")


def active_compaction(entries: Sequence[Entry]) -> MarkerEntry | None:
    for entry in reversed(entries):
        if (
            entry.kind == "marker"
            and entry.marker_type == "compaction"
            and isinstance(entry.details, dict)
            and isinstance(entry.details.get("first_kept_entry_id"), str)
        ):
            return entry
    return None


def kept_index(entries: Sequence[Entry], marker: MarkerEntry | None) -> int:
    if marker is None or not isinstance(marker.details, dict):
        return -1
    kept_id = marker.details.get("first_kept_entry_id")
    return next(
        (index for index, entry in enumerate(entries) if entry.entry_id == kept_id), -1
    )


def compacted_history(entries: Sequence[Entry]) -> Sequence[Entry]:
    marker = active_compaction(entries)
    index = kept_index(entries, marker)
    if marker is None or index <= 0:
        return entries
    retained = [
        entry
        for entry in entries[index:]
        if entry.kind != "marker" or entry.marker_type != "compaction"
    ]
    syllabus_evidence = next(
        (
            entry
            for entry in entries
            if isinstance(entry, MarkerEntry)
            and entry.marker_type == "graph-context"
            and isinstance(entry.details, dict)
            and entry.details.get("syllabus_block")
            and entry.details.get("propositions")
        ),
        None,
    )
    if syllabus_evidence is not None and syllabus_evidence not in retained:
        return [marker, syllabus_evidence, *retained]
    return [marker, *retained]


def projected_context_tokens(
    entries: Sequence[Entry], system_prompt: str, model: ModelIdentity | None = None
) -> int:
    tokens, anchor = estimate_context_tokens(entries, model)
    if anchor is not None:
        return tokens
    projected = (
        entry for entry in compacted_history(entries) if has_model_content(entry)
    )
    return (
        sum(estimate_entry_tokens(entry, model) for entry in projected)
        + (text_chars(system_prompt) + 3) // 4
    )


def compaction_cut_index(
    entries: Sequence[Entry],
    model: ModelIdentity | None = None,
    keep_recent_tokens: int = KEEP_RECENT_TOKENS,
    *,
    context_limit: int | None = None,
) -> int:
    if context_limit is not None:
        keep_recent_tokens = min(keep_recent_tokens, context_budget(context_limit) // 2)
    start = max(0, kept_index(entries, active_compaction(entries)))
    visible = [
        (index, entry)
        for index, entry in enumerate(entries[start:], start)
        if has_model_content(entry)
        and (entry.kind != "marker" or entry.marker_type != "compaction")
    ]
    points = [
        index
        for index, entry in visible
        if entry.kind != "tool_result" and not is_failed_assistant(entry)
    ]
    if not points:
        return start
    cut = points[0]
    accumulated = 0
    for index, entry in reversed(visible):
        if is_failed_assistant(entry):
            continue
        tokens = estimate_entry_tokens(entry, model)
        if not tokens:
            continue
        accumulated += tokens
        if accumulated >= keep_recent_tokens:
            cut = next((point for point in points if point >= index), points[-1])
            break
    while cut > start:
        before = entries[cut - 1]
        if has_model_content(before):
            break
        cut -= 1
    return cut


def with_image_note(text: str, entry: Entry) -> str:
    note = image_count_note(len(learner_images(entry)))
    return f"{text}\n{note}" if note else text


def serialize_for_summary(
    entries: Sequence[Entry], *, lesson: Sequence[Entry] | None = None
) -> str:
    history = entries if lesson is None else lesson
    corrections = assessment_corrections(history)
    withdrawn: set[tuple[str, str]] = set()
    if corrections:
        owners: dict[str, str] = {}
        for item in history:
            if item.kind == "assistant":
                for part in item.parts:
                    if part.type == "tool_call":
                        owners[part.tool_call_id] = item.entry_id
            elif item.kind == "tool_result" and item.entry_id in corrections:
                if owner := owners.get(item.tool_call_id):
                    withdrawn.add((owner, item.tool_call_id))
    lines: list[str] = []
    for entry in entries:
        if entry.kind == "user":
            lines.append(
                f"[LEARNER] {format_user_entry_text(entry, include_image_note=True)}"
            )
        elif entry.kind == "assistant":
            blocks = []
            for part in entry.parts:
                if part.type == "text":
                    blocks.append(part.text)
                elif part.type == "tool_call":
                    if (entry.entry_id, part.tool_call_id) in withdrawn:
                        blocks.append(
                            "(withdrawn question — disregard this assessment)"
                        )
                        continue
                    blocks.append(
                        f"(tool call {part.tool_name}: {argument_text(part)})"
                    )
            if blocks:
                lines.append("[TUTOR] " + "\n".join(blocks))
        elif entry.kind == "tool_result":
            if entry.entry_id in corrections:
                entry = without_verdict(entry)
            encoded = entry.text.encode("utf-16-le", errors="surrogatepass")
            limit = SUMMARY_TOOL_RESULT_TRUNCATE * 2
            content = entry.text
            if len(encoded) > limit:
                content = (
                    encoded[:limit].decode("utf-16-le", errors="ignore")
                    + "…[truncated]"
                )
            error = " (error)" if entry.is_error else ""
            lines.append(
                f"[RESULT for {entry.tool_name}{error}] {with_image_note(content, entry)}"
            )
        elif has_model_content(entry):
            label = (
                "LEARNER–HELPER CONVERSATION"
                if entry.marker_type == "side-question"
                else "SYSTEM NOTE"
            )
            lines.append(f"[{label}] {with_image_note(entry.content, entry)}")
    if corrections:
        lines.extend(corrections.values())
    return "\n\n".join(lines)


def plan_tree_text(entries: Sequence[Entry]) -> str | None:
    tree = current_plan(entries)
    if tree is None or not tree.nodes:
        return None
    current, visited = derive_plan_statuses(tree, entries)
    lines = []
    titles = {node.id: node.title for node in tree.nodes}
    for node in tree.nodes:
        status = (
            "current"
            if node.id == current
            else ("visited" if node.id in visited else "upcoming")
        )
        summary = f" — {node.summary}" if node.summary else ""
        lines.append(f"- [{status}] {node.title} ({node.id}){summary}")
    for edge in tree.edges:
        if edge.from_id in titles and edge.to in titles:
            lines.append(
                f"- {titles[edge.from_id]} → {titles[edge.to]} ({edge.from_id} → {edge.to})"
            )
    return "\n".join(lines)


def new_compaction_marker(
    summary: str, first_kept: Entry, snapshot_end: Entry, tokens_before: int, model: str
) -> MarkerEntry:
    now = datetime.now(UTC)
    return MarkerEntry(
        marker_type="compaction",
        content=f"{COMPACTED_HISTORY_HEADER}\n\n{summary.strip()}",
        created_at=now,
        details={
            "first_kept_entry_id": first_kept.entry_id,
            "last_summarized_entry_id": snapshot_end.entry_id,
            "tokens_before": tokens_before,
            "model": model,
            "at": now.isoformat(),
        },
    )


def compaction_prompt(span_text: str, plan_text: str | None) -> str:
    plan_section = (
        "No plan tree exists in this session (nothing was persisted)."
        if plan_text is None
        else plan_text
    )
    return f"""You are compacting the earlier part of a tutoring session — writing the summary your future self will read INSTEAD of that transcript. Everything before the cut is replaced by what you write; everything after stays verbatim. The learner's transcript below labels the learner as [LEARNER], the tutoring agent as [TUTOR], tool traffic as [RESULT …]/[SYSTEM NOTE].

Write the summary with EXACTLY these sections, in this order:

## The learner's understanding
The most detailed picture you can give of what this learner knows and how that EVOLVED across the session: what they answered and how well (quiz outcomes, correct reasoning, mistakes), their stated or displayed confidence, misconceptions that surfaced, which were corrected and which still stand. This section carries the most weight — future teaching decisions hang on it.

## The teaching arc
How the session progressed: what was covered and in what order, which explanations landed and which didn't, how the learner responded, where the momentum went. Include probe-phase findings if present.

## The plan dependency tree
Reproduce the session's current plan tree verbatim from the structure below — do not drop nodes, edges, or statuses.

{plan_section}

## The current moment
What is happening RIGHT NOW at the cut: any question or problem awaiting the learner's answer, any commitment the agent has made that a later turn must honor, and the immediate next step.

Rules: no praise, no filler, no speculation beyond the transcript. Every claim about the learner must be traceable to what they actually said or answered. Keep every identifier (proposition ids, node ids, file paths) exact.

TRANSCRIPT TO SUMMARIZE:

{span_text}"""
