import base64
import json
import re
from pathlib import Path
from typing import cast, get_args

from pydantic import JsonValue

from verstehen.lh_transfer import records as lh
from verstehen.lh_transfer.backup import safe_path
from verstehen.lh_transfer.conversion import ImageFile
from verstehen.lh_transfer.matching import derived_id
from verstehen.lh_transfer.merge import remap
from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    ToolResultEntry,
    UserEntry,
    format_user_entry_text,
)
from verstehen.store.model_identity import CHATGPT_PROVIDER
from verstehen.store.transfer import SessionContents, StoreContents
from verstehen.store.usage import UsageRecord

DETAIL_KEYS = {
    "thinking": "thinking",
    "reading_thinking": "readingThinking",
    "correct_indices": "correctIndices",
    "answered_at": "answeredAt",
    "option_order": "optionOrder",
    "question_recovery": "questionRecovery",
    "problem_call_id": "problemCallId",
    "job_id": "jobId",
    "tool_call_id": "toolCallId",
    "thread_id": "threadId",
    "plan_call_id": "planCallId",
    "first_kept_entry_id": "firstKeptMessageId",
    "tokens_before": "tokensBefore",
    "snapshot_id": "snapshotId",
    "mime_type": "mimeType",
    "pages_read": "pagesRead",
    "pages_consulted": "pagesConsulted",
}


def camel_details(value: JsonValue) -> JsonValue:
    if isinstance(value, list):
        return [camel_details(item) for item in value]
    if isinstance(value, dict):
        return {
            DETAIL_KEYS.get(key, key): camel_details(item)
            for key, item in value.items()
            if key not in ("last_summarized_entry_id", "references", "images")
        }
    return value


def export_job_result(kind: str, result: JsonValue) -> JsonValue:
    converted = camel_details(result)
    if kind == "demo" and isinstance(converted, dict) and "html" in converted:
        converted["tested"] = True
    return converted


def image_block(image: dict, images: dict[str, ImageFile]) -> lh.ImageBlock:
    digest = image.get("sha256")
    if digest not in images:
        raise ValueError(f"Missing image {digest}")
    file = images[digest]
    return lh.ImageBlock(
        type="image",
        data=base64.b64encode(file.data).decode(),
        mime_type=f"image/{file.extension}",
    )


def details_with_images(value: JsonValue, images: dict[str, ImageFile]) -> JsonValue:
    converted = camel_details(value)
    if isinstance(value, dict) and isinstance(converted, dict):
        if isinstance(value.get("images"), list):
            converted["images"] = [
                image_block(image, images).model_dump(
                    mode="json", by_alias=True, exclude_none=True
                )
                for image in value["images"]
                if isinstance(image, dict)
            ]
        references = value.get("references")
        if isinstance(references, list) and references:
            quotes = "\n\n".join(
                f"> {ref.get('quote', ref.get('name', ''))}"
                for ref in references
                if isinstance(ref, dict)
            )
            if "text" in converted and isinstance(converted["text"], str):
                converted["text"] = quotes + "\n\n" + converted["text"]
    return converted


def export_entry(entry: Entry, images: dict[str, ImageFile]) -> lh.Message:
    common = {
        "id": entry.entry_id,
        "timestamp": int(entry.created_at.timestamp() * 1000),
    }
    if isinstance(entry, UserEntry):
        text = format_user_entry_text(entry)
        content: str | list = text
        if entry.images:
            content = [
                lh.TextBlock(type="text", text=text),
                *[image_block(image.model_dump(), images) for image in entry.images],
            ]
        return lh.UserMessage(**common, role="user", content=content)
    if isinstance(entry, AssistantEntry):
        parts: list[lh.TextBlock | lh.ThinkingBlock | lh.ToolCallBlock] = []
        provider = (
            "chatgpt"
            if entry.provider == CHATGPT_PROVIDER
            else entry.provider or "unknown"
        )
        for part in entry.parts:
            if part.type == "text":
                parts.append(lh.TextBlock(type="text", text=part.text))
            elif part.type == "thinking":
                signature = part.signature
                if provider == "chatgpt" and part.id and signature:
                    signature = json.dumps(
                        {
                            "type": "reasoning",
                            "id": part.id,
                            "encrypted_content": signature,
                        }
                    )
                parts.append(
                    lh.ThinkingBlock(
                        type="thinking",
                        thinking=part.thinking,
                        thinking_signature=signature,
                        redacted=part.redacted,
                    )
                )
            else:
                parts.append(
                    lh.ToolCallBlock(
                        type="toolCall",
                        id=part.tool_call_id,
                        name=part.tool_name,
                        arguments=part.arguments,
                    )
                )
        usage = entry.usage
        return lh.AssistantMessage(
            **common,
            role="assistant",
            content=parts,
            provider=provider,
            model=entry.model or "unknown",
            stop_reason=entry.stop_reason,
            error_message=entry.error_text,
            usage=None
            if usage is None
            else lh.MessageUsage(
                input=max(
                    0,
                    usage.total_input_tokens
                    - usage.cache_read_tokens
                    - usage.cache_write_tokens,
                ),
                output=usage.output_tokens,
                cache_read=usage.cache_read_tokens,
                cache_write=usage.cache_write_tokens,
                reasoning=usage.reasoning_tokens,
            ),
        )
    if isinstance(entry, ToolResultEntry):
        details = details_with_images(entry.details, images)
        if (
            entry.tool_name == "conclude"
            and isinstance(details, dict)
            and details.get("outcome") not in (None, "dismissed")
        ):
            details = None
        result_content: list[lh.TextBlock | lh.ImageBlock] = [
            lh.TextBlock(type="text", text=entry.text)
        ]
        if (
            entry.tool_name == "read"
            and isinstance(entry.details, dict)
            and isinstance(entry.details.get("image"), dict)
        ):
            result_content.append(image_block(entry.details["image"], images))
            details = None
        if (
            entry.tool_name == "show_image"
            and isinstance(details, dict)
            and "sha256" in details
        ):
            details["snapshotId"] = details.pop("sha256")
        return lh.ToolResultMessage(
            **common,
            role="toolResult",
            tool_call_id=entry.tool_call_id,
            tool_name=entry.tool_name,
            content=result_content,
            details=details,
            is_error=entry.is_error,
        )
    assert isinstance(entry, MarkerEntry)
    if entry.marker_type not in get_args(lh.MarkerType):
        return lh.UserMessage(
            **common, role="user", content=entry.content or f"[{entry.marker_type}]"
        )
    details = details_with_images(entry.details, images)
    if (
        entry.marker_type == "subagent-steer"
        and isinstance(entry.details, dict)
        and isinstance(details, dict)
    ):
        kind = entry.details.get("kind")
        if isinstance(kind, str):
            details["result"] = export_job_result(kind, entry.details.get("result"))
    if entry.marker_type == "side-question" and isinstance(details, dict):
        updates = details.get("updates", [])
        for update in updates if isinstance(updates, list) else []:
            if isinstance(update, dict):
                update["at"] = update.pop("created_at", entry.created_at.isoformat())
                update["requestId"] = update.pop("request_id", None)
                update.pop("images", None)
    return lh.MarkerMessage(
        **common,
        role="custom",
        custom_type=cast(lh.MarkerType, entry.marker_type),
        content=entry.content,
        display=entry.display,
        details=details,
    )


def picture_digest(entry: Entry) -> str | None:
    """The saved picture an entry shows or annotates, if any."""
    if isinstance(entry, ToolResultEntry) and entry.tool_name == "show_image":
        details, key = entry.details, "sha256"
    elif isinstance(entry, MarkerEntry) and entry.marker_type == "subagent-steer":
        result = (
            entry.details.get("result") if isinstance(entry.details, dict) else None
        )
        details = result.get("image") if isinstance(result, dict) else None
        key = "snapshot_id"
    else:
        return None
    digest = details.get(key) if isinstance(details, dict) else None
    return digest if isinstance(digest, str) else None


def export_session(
    item: SessionContents, contents: StoreContents, images: dict[str, ImageFile]
) -> lh.ChatRecord:
    session = item.session
    if session.kind not in ("teach", "practice"):
        raise ValueError(
            f"{session.kind.title()} sessions are not supported by LearnHarness"
        )
    messages = [export_entry(entry, images) for entry in item.entries]
    tree = None
    for message in messages:
        if (
            isinstance(message, lh.ToolResultMessage)
            and message.tool_name == "plan_init"
            and isinstance(message.details, dict)
            and message.details.get("ok")
        ):
            tree = lh.PlanTree.model_validate(message.details["tree"])
    snapshots = {}
    # Shown and annotated pictures need the session snapshot lookup; attached ones are inline.
    pictured = {picture_digest(entry) for entry in item.entries}
    for digest, image in images.items():
        if digest in pictured:
            from io import BytesIO

            from PIL import Image

            with Image.open(BytesIO(image.data)) as picture:
                snapshots[digest] = lh.ImageSnapshot(
                    mime_type="image/png" if image.extension == "png" else "image/jpeg",
                    data=base64.b64encode(image.data).decode(),
                    width=picture.width,
                    height=picture.height,
                )
    turns = []
    for row in contents.usage:
        if (
            row.session_id != session.id
            or row.job_id
            or row.role
            in (
                "extractor",
                "auditor",
                "researcher",
                "demoBuilder",
                "visualMaker",
                "pdfReader",
            )
        ):
            continue
        provider = (
            "chatgpt"
            if row.account.startswith("chatgpt")
            else "claude-code"
            if row.account == "claude_code"
            else row.account
        )
        turns.append(
            lh.TurnUsage(
                id=row.request_id.rsplit("#", 1)[0]
                if row.request_id.rsplit("#", 1)[-1].isdigit()
                else row.request_id,
                message_id=messages[-1].id if messages else session.id,
                at=row.created_at.isoformat(),
                model=f"{provider}:{row.model}",
                steps=[
                    lh.CallUsage(
                        input_tokens=max(
                            0,
                            row.input_tokens
                            - row.cache_read_tokens
                            - row.cache_write_tokens,
                        ),
                        output_tokens=row.output_tokens,
                        cache_read_tokens=row.cache_read_tokens,
                        cache_write_tokens=row.cache_write_tokens,
                        reasoning_tokens=row.reasoning_tokens,
                    )
                ],
            )
        )
    grouped = {}
    for turn in turns:
        if turn.id in grouped:
            grouped[turn.id].steps.extend(turn.steps)
        else:
            grouped[turn.id] = turn
    turns = list(grouped.values())
    threads = [
        lh.SideChatThread(
            id=t.id,
            anchor=lh.SideChatAnchor(
                message_id=t.anchor.entry_id,
                part_id=f"{t.anchor.entry_id}-t0",
                block_index=0,
                block_text=t.anchor.block_text,
            ),
            open=False,
            created_at=t.created_at.isoformat(),
            messages=[
                lh.SideChatMessage(
                    id=m.id,
                    role=m.role,
                    text=m.text,
                    quotes=m.quotes,
                    at=m.created_at.isoformat(),
                    model=m.model,
                    request_id=m.request_id,
                    stopped=m.stopped,
                    error=m.error,
                )
                for m in t.messages
            ],
        )
        for t in item.side_threads
    ]
    record = lh.ChatRecord(
        id=session.id,
        title=session.title,
        created_at=session.created_at.isoformat(),
        updated_at=session.updated_at.isoformat(),
        kind=session.kind,
        version=2,
        messages=messages,
        tree=tree,
        turns=turns,
        extractions=export_extractions(session.id, contents.usage),
        side_chats=threads,
        image_snapshots=snapshots or None,
    )
    return lh.ChatRecord.model_validate(
        remap(
            record.model_dump(mode="json", by_alias=True),
            shared_job_ids(contents, item),
        )
    )


def shared_job_ids(contents: StoreContents, item: SessionContents) -> dict[str, str]:
    return {
        job.id: derived_id(item.session.id, job.id)
        for job in item.jobs
        if sum(
            other_job.id == job.id
            for other in contents.sessions
            for other_job in other.jobs
        )
        > 1
    }


def export_jobs(
    item: SessionContents,
    usage: list[UsageRecord] | None = None,
    shared: dict[str, str] | None = None,
) -> list[lh.JobRecord]:
    result = []
    for job in item.jobs:
        job_result = export_job_result(job.kind, job.result)
        result.append(
            lh.JobRecord(
                id=job.id,
                chat_id=item.session.id,
                tool_call_id=job.tool_call_id,
                kind=job.kind,
                input=job.input,
                status=job.status,
                activity=job.activity,
                created_at=job.created_at.isoformat(),
                updated_at=job.updated_at.isoformat(),
                result=job_result,
                error=job.error,
                usage=None
                if job.usage is None
                else lh.JobUsage(
                    model=f"{'claude-code' if job.usage.account_kind == 'claude_code' else 'chatgpt' if job.usage.account_kind.startswith('chatgpt') else job.usage.account_kind}:{job.usage.model}",
                    input_tokens=max(
                        0,
                        job.usage.input_tokens
                        - job.usage.cache_read_tokens
                        - job.usage.cache_write_tokens,
                    ),
                    output_tokens=job.usage.output_tokens,
                    cache_read_tokens=job.usage.cache_read_tokens,
                    cache_write_tokens=job.usage.cache_write_tokens,
                    reasoning_tokens=job.usage.reasoning_tokens,
                    steps=job.usage.steps,
                    calls=[
                        lh.CallUsage(
                            input_tokens=max(
                                0,
                                row.input_tokens
                                - row.cache_read_tokens
                                - row.cache_write_tokens,
                            ),
                            output_tokens=row.output_tokens,
                            cache_read_tokens=row.cache_read_tokens,
                            cache_write_tokens=row.cache_write_tokens,
                            reasoning_tokens=row.reasoning_tokens,
                        )
                        for row in usage or []
                        if row.job_id == job.id
                        or row.request_id.startswith(job.id + "#")
                    ]
                    or None,
                ),
                delivery=None
                if job.delivery is None
                else lh.JobDelivery(**job.delivery.model_dump()),
            )
        )
    return [
        lh.JobRecord.model_validate(
            remap(job.model_dump(mode="json", by_alias=True), shared or {})
        )
        for job in result
    ]


def load_images(contents: StoreContents, root: Path) -> dict[str, ImageFile]:
    from verstehen.store.entries import learner_images

    images = {}
    for item in contents.sessions:
        for entry in item.entries:
            for image in learner_images(entry):
                path = root / "images" / f"{image.sha256}.{image.extension}"
                safe_path(path)
                if path.is_file():
                    images[image.sha256] = ImageFile(path.read_bytes(), image.extension)
            digests: set[JsonValue] = {picture_digest(entry)}
            if isinstance(entry, ToolResultEntry) and isinstance(entry.details, dict):
                raw = entry.details.get("image", entry.details)
                if isinstance(raw, dict):
                    digests.add(raw.get("sha256"))
            for digest in digests:
                if not isinstance(digest, str) or not re.fullmatch(
                    r"[0-9a-f]{64}", digest
                ):
                    continue
                for ext in ("png", "jpeg", "gif", "webp"):
                    path = root / "images" / f"{digest}.{ext}"
                    safe_path(path)
                    if path.is_file():
                        images[digest] = ImageFile(path.read_bytes(), ext)
    return images


def export_extractions(
    owner: str, usage: list[UsageRecord]
) -> list[lh.ExtractionRunUsage] | None:
    runs = {}
    for row in usage:
        if row.session_id != owner or row.role not in ("extractor", "auditor"):
            continue
        match = re.search(r":(\d+):(?:extractor|auditor)#", row.request_id)
        started = int(match[1]) if match else int(row.created_at.timestamp() * 1000)
        if match is None:
            while started in runs and runs[started].at != row.created_at.isoformat():
                started += 1
        if started not in runs:
            runs[started] = lh.ExtractionRunUsage(
                started_at=started,
                at=row.created_at.isoformat(),
                duration_ms=0,
                stages=lh.ExtractionStages(
                    extractor=lh.StageUsage(model="unknown:unknown", steps=[]),
                    auditor=lh.StageUsage(model="unknown:unknown", steps=[]),
                ),
            )
        stage = (
            runs[started].stages.extractor
            if row.role == "extractor"
            else runs[started].stages.auditor
        )
        provider = (
            "chatgpt"
            if row.account.startswith("chatgpt")
            else "claude-code"
            if row.account == "claude_code"
            else row.account
        )
        stage.model = f"{provider}:{row.model}"
        stage.steps.append(
            lh.CallUsage(
                input_tokens=max(
                    0, row.input_tokens - row.cache_read_tokens - row.cache_write_tokens
                ),
                output_tokens=row.output_tokens,
                cache_read_tokens=row.cache_read_tokens,
                cache_write_tokens=row.cache_write_tokens,
                reasoning_tokens=row.reasoning_tokens,
            )
        )
    return list(runs.values()) or None
