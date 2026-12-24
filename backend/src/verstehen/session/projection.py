from collections.abc import Collection, Sequence
from pathlib import Path

from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

from verstehen.sidechat.delivery import SIDE_CONTEXT_BUDGET_ERROR
from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    ToolResultEntry,
    UserEntry,
    UserImage,
    format_user_entry_text,
    learner_images,
    omitted_images_note,
)
from verstehen.store.entries import ThinkingPart as SavedThinkingPart
from verstehen.store.model_identity import CHATGPT_PROVIDER, ModelIdentity
from verstehen.teaching.compaction import (
    active_compaction,
    compacted_history,
    has_model_content,
)
from verstehen.teaching.files.read import load_attachment, load_user_images
from verstehen.teaching.practice.ledger import (
    fold_practice_ledger,
    format_practice_ledger_for_prompt,
)
from verstehen.teaching.questions.corrections import (
    assessment_corrections,
    without_verdict,
)

INTERRUPTED_TEXT = "The question was interrupted — the learner never answered; continue without holding a result for it."


def failed_response_at_end(entries: Sequence[Entry]) -> AssistantEntry | None:
    for entry in reversed(entries):
        if entry.kind == "tool_result" or (
            entry.kind == "marker"
            and entry.marker_type
            in {
                "plan-block",
                "compaction",
                "side-question",
                "side-question-told",
                "settings-proposal-outcome",
                "graph-proposal-outcome",
                "syllabus-proposal-outcome",
            }
        ):
            continue
        if entry.kind == "assistant" and entry.stop_reason == "error":
            return entry
        break
    return None


def retry_drops(entries: Sequence[Entry]) -> set[str]:
    """Find the trailing failed attempts without changing the saved transcript."""
    ids: set[str] = set()
    index = len(entries) - 1
    while index >= 0:
        entry = entries[index]
        if entry.kind == "marker" and entry.marker_type in {
            "plan-block",
            "side-question",
            "side-question-told",
            "settings-proposal-outcome",
            "graph-proposal-outcome",
            "syllabus-proposal-outcome",
        }:
            index -= 1
            continue
        batch_end = index
        while index >= 0 and entries[index].kind == "tool_result":
            index -= 1
        if index < 0:
            index = batch_end
            break
        owner = entries[index]
        if owner.kind != "assistant" or owner.stop_reason != "error":
            index = batch_end
            break
        ids.update(item.entry_id for item in entries[index : batch_end + 1])
        index -= 1
    if not ids:
        if (failure := failed_response_at_end(entries)) is not None:
            error = (
                failure.error_text
                if failure.error_text is not None
                else "An error occurred."
            )
            raise ValueError(
                f"{error}\n\nThis response cannot be retried after compaction. Send a new message to continue."
            )
        raise ValueError("retry input requires a failed turn to retry")
    if index < 0 or isinstance(entries[index], AssistantEntry):
        raise ValueError("retry input leaves no input to continue from")
    return ids


def side_budget_retry_drops(
    before: Sequence[Entry], after: Sequence[Entry]
) -> set[str] | None:
    """Let a retry of a budget failure look past the compaction its own gate just made."""
    if len(after) < len(before) or not all(
        entry.kind == "marker" and entry.marker_type == "compaction"
        for entry in after[len(before) :]
    ):
        return None
    if any(old.entry_id != new.entry_id for old, new in zip(before, after)):
        return None
    try:
        omitted = retry_drops(before)
    except ValueError:
        return None
    failure = next(
        (entry for entry in reversed(before) if entry.entry_id in omitted), None
    )
    if (
        not isinstance(failure, AssistantEntry)
        or failure.error_text != SIDE_CONTEXT_BUDGET_ERROR
    ):
        return None
    return omitted


def resendable_thinking(part: SavedThinkingPart, provider: str | None) -> bool:
    if not (part.thinking.strip() or part.signature or part.redacted):
        return False
    return provider != CHATGPT_PROVIDER or part.id is not None


def assistant_response(
    entry: AssistantEntry, model: ModelIdentity | None
) -> ModelResponse:
    same_model = (
        model is not None
        and entry.provider == model.provider
        and entry.model == model.model
    )
    parts: list[TextPart | ThinkingPart | ToolCallPart] = []
    for part in entry.parts:
        if part.type == "text":
            parts.append(TextPart(part.text))
        elif part.type == "tool_call":
            arguments = part.arguments
            if not isinstance(arguments, (dict, str)):
                arguments = None
            parts.append(ToolCallPart(part.tool_name, arguments, part.tool_call_id))
        elif same_model and resendable_thinking(part, entry.provider):
            parts.append(
                ThinkingPart(
                    part.thinking,
                    id=part.id,
                    signature=part.signature,
                    provider_name=entry.provider,
                )
            )
    return ModelResponse(
        parts=parts,
        timestamp=entry.created_at,
        model_name=entry.model,
        provider_name=entry.provider,
        finish_reason="length" if entry.stop_reason == "length" else None,
    )


def tool_returns(
    response: ModelResponse,
    results: list[ToolResultEntry],
    data_dir: Path | None = None,
    *,
    accepts_images: bool = True,
) -> list[ToolReturnPart]:
    calls = {
        part.tool_call_id: part
        for part in response.parts
        if isinstance(part, ToolCallPart)
    }
    returned: list[ToolReturnPart] = []
    for result in results:
        if calls.pop(result.tool_call_id, None) is None:
            continue
        content: str | list[str | BinaryContent] = result.text
        if data_dir is not None and result.tool_name == "read":
            if attachment := load_attachment(result.details, data_dir):
                content = (
                    [result.text, attachment]
                    if accepts_images
                    else f"{result.text}\n{omitted_images_note(1)}"
                )
        elif images := learner_images(result):
            content = with_images(
                result.text,
                images,
                data_dir,
                accepts_images,
                label=answer_images_label(result.details),
            )
        returned.append(
            ToolReturnPart(
                result.tool_name,
                content,
                result.tool_call_id,
                timestamp=result.created_at,
                outcome="failed" if result.is_error else "success",
            )
        )
    for call in calls.values():
        returned.append(
            ToolReturnPart(
                call.tool_name,
                INTERRUPTED_TEXT,
                call.tool_call_id,
                timestamp=response.timestamp,
                outcome="interrupted",
            )
        )
    return returned


def withdraw_live_verdict(
    history: Sequence[ModelMessage],
    entries: Sequence[Entry],
    correction: ToolResultEntry,
) -> None:
    """Replace the grade in this run's projected history before the next request."""
    if not isinstance(correction.details, dict):
        return
    answer_id = correction.details.get("answer_id")
    answer = next((entry for entry in entries if entry.entry_id == answer_id), None)
    if not isinstance(answer, ToolResultEntry):
        return
    for message in history:
        if not isinstance(message, ModelRequest):
            continue
        for part in message.parts:
            if (
                isinstance(part, ToolReturnPart)
                and part.tool_call_id == answer.tool_call_id
                and part.timestamp == answer.created_at
            ):
                replace_answer_text(part, answer.text, without_verdict(answer).text)
                return


def replace_answer_text(part: ToolReturnPart, original: str, replacement: str) -> None:
    if isinstance(part.content, str):
        part.content = part.content.replace(original, replacement, 1)
    elif isinstance(part.content, list) and part.content:
        part.content[0] = replacement


def answer_images_label(details: object) -> str:
    """Name an answer's images as LearnHarness does: free-text answers versus choice thinking."""
    options = details.get("options") if isinstance(details, dict) else None
    return "Question thinking images:" if options else "Answer images:"


def with_images(
    text: str,
    images: Sequence[UserImage],
    data_dir: Path | None,
    accepts_images: bool,
    *,
    label: str | None = None,
) -> str | list[str | BinaryContent]:
    """The text and each attached image as bytes, or a note for images that cannot be sent.
    Learner messages put the note above the text; labelled answer images follow it.
    """
    loaded: list[BinaryContent] = []
    note = ""
    if not accepts_images:
        note = omitted_images_note(len(images))
    elif data_dir is not None:
        found = load_user_images(images, data_dir)
        loaded = [image for image in found if image is not None]
        note = omitted_images_note(len(found) - len(loaded), "file not found")
    if label is None:
        text = "\n\n".join(part for part in (note, text) if part)
        return [*([text] if text else []), *loaded] if loaded else text
    text = "\n".join(part for part in (text, note) if part)
    return [text, label, *loaded] if loaded else text


def user_message(
    entry: UserEntry | MarkerEntry,
    data_dir: Path | None = None,
    *,
    accepts_images: bool = True,
) -> ModelRequest:
    """The learner's text with each attached image as bytes, or as a note when it cannot be sent."""
    if isinstance(entry, UserEntry):
        text = format_user_entry_text(entry)
    else:
        text = entry.content
    images = learner_images(entry)
    content = with_images(text, images, data_dir, accepts_images) if images else text
    return ModelRequest(parts=[UserPromptPart(content, timestamp=entry.created_at)])


def _compaction_ledger_suffix(entries: Sequence[Entry]) -> str:
    """Fold history only up to the active compaction marker so the message stays frozen across later turns."""
    marker = active_compaction(entries)
    if marker is None:
        return ""
    cutoff = next(
        (i for i, entry in enumerate(entries) if entry.entry_id == marker.entry_id),
        -1,
    )
    if cutoff < 0:
        return ""
    prefix = entries[: cutoff + 1]
    if corrections := assessment_corrections(prefix):
        return "\n\n" + "\n\n".join(corrections.values())
    ledger = fold_practice_ledger(prefix)
    if (
        ledger.problems_attempted == 0
        and ledger.problems_voided == 0
        and not ledger.retest_queue
        and ledger.active_problem is None
    ):
        return ""
    return format_practice_ledger_for_prompt(ledger)


def to_llm_messages(
    entries: Sequence[Entry],
    *,
    model: ModelIdentity | None = None,
    drops: Collection[str] = (),
    data_dir: Path | None = None,
    accepts_images: bool = True,
    file_updates: Sequence[tuple[str, bool, str]] = (),
) -> list[ModelMessage]:
    """Project saved responses with their adjacent result batches, leaving out `drops`."""
    messages: list[ModelMessage] = []
    corrections = assessment_corrections(entries)
    ledger_suffix = _compaction_ledger_suffix(entries)
    before_updates: dict[str, list[str]] = {}
    after_updates: dict[str, list[str]] = {}
    for anchor_id, before, text in file_updates:
        target = before_updates if before else after_updates
        target.setdefault(anchor_id, []).append(text)
    pending = (
        entry for entry in compacted_history(entries) if has_model_content(entry)
    )
    entry = next(pending, None)
    while entry is not None:
        if entry.entry_id in before_updates:
            messages.extend(
                ModelRequest(parts=[UserPromptPart(text)])
                for text in before_updates[entry.entry_id]
            )
        if isinstance(entry, AssistantEntry):
            assistant = entry
            results: list[ToolResultEntry] = []
            summaries: list[MarkerEntry] = []
            entry = next(pending, None)
            while isinstance(entry, ToolResultEntry) or (
                isinstance(entry, MarkerEntry) and entry.marker_type == "compaction"
            ):
                if isinstance(entry, ToolResultEntry):
                    results.append(
                        without_verdict(entry)
                        if entry.entry_id in corrections
                        else entry
                    )
                else:
                    summaries.append(entry)
                entry = next(pending, None)
            if assistant.entry_id not in drops and assistant.stop_reason not in {
                "error",
                "aborted",
            }:
                response = assistant_response(assistant, model)
                messages.append(response)
                if returned := tool_returns(
                    response, results, data_dir, accepts_images=accepts_images
                ):
                    messages.append(ModelRequest(parts=returned))
            else:
                for result in results:
                    if (
                        result.tool_name == "invalidate_assessment"
                        and not result.is_error
                    ):
                        messages.append(
                            ModelRequest(parts=[UserPromptPart(result.text)])
                        )
            messages.extend(
                user_message(
                    summary.model_copy(
                        update={"content": summary.content + ledger_suffix}
                    )
                    if ledger_suffix
                    else summary
                )
                for summary in summaries
            )
            if assistant.entry_id in after_updates:
                messages.extend(
                    ModelRequest(parts=[UserPromptPart(text)])
                    for text in after_updates[assistant.entry_id]
                )
            continue
        if isinstance(entry, UserEntry) or (
            isinstance(entry, MarkerEntry)
            and entry.marker_type
            in (
                "probe-handoff",
                "compaction",
                "subagent-steer",
                "subagent-abort",
                "side-question",
                "graph-context",
                "practice-thinking",
                "practice-next",
                "practice-wrap-up",
                "settings-proposal-outcome",
                "graph-proposal-outcome",
                "syllabus-proposal-outcome",
            )
        ):
            projected = (
                entry.model_copy(update={"content": entry.content + ledger_suffix})
                if (
                    ledger_suffix
                    and isinstance(entry, MarkerEntry)
                    and entry.marker_type == "compaction"
                )
                else entry
            )
            messages.append(
                user_message(projected, data_dir, accepts_images=accepts_images)
            )
        elif not isinstance(entry, ToolResultEntry):
            raise ValueError(f"{entry.kind} projection is not implemented")
        if entry.entry_id in after_updates:
            messages.extend(
                ModelRequest(parts=[UserPromptPart(text)])
                for text in after_updates[entry.entry_id]
            )
        entry = next(pending, None)
    return messages
