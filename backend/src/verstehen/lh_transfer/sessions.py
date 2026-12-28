from verstehen.lh_transfer import records as lh
from verstehen.lh_transfer.backup import FileChanges
from verstehen.lh_transfer.matching import (
    SessionPlan,
    derived_id,
    takes_job,
    title_key,
    unique_title,
)
from verstehen.lh_transfer.merge import merge_chat, remap
from verstehen.lh_transfer.models import (
    ApplyInput,
    PreparedTransfer,
    SessionTransfer,
    TransferCounts,
)
from verstehen.lh_transfer.paths import json_bytes, validate_id, validate_ids
from verstehen.lh_transfer.readable import readable_chat, readable_job, repaired_chat
from verstehen.store.entries import ENTRY, Entry
from verstehen.store.jobs import JobRecord
from verstehen.store.sessions import Session
from verstehen.store.side_chats import SideThread
from verstehen.store.transfer import SessionContents
from verstehen.store.usage import UsageRecord


def overwrite_plan(
    prepared: PreparedTransfer, plan: SessionPlan, replacement: str
) -> SessionPlan:
    if replacement not in {candidate.id for candidate in plan.row.overwrite_candidates}:
        raise ValueError(
            "Overwrite is only allowed for a named export destination from this preview."
        )
    source = plan.source
    target = source.id
    mapping: dict[str, str] = {}
    title = source.title
    taken = prepared.destination.histories.keys() | prepared.destination.refused.keys()
    kept_jobs = {
        id: owners - {replacement}
        for id, owners in prepared.destination.job_owners.items()
        if owners != {replacement}
    }
    if (source.id in taken and source.id != replacement) or takes_job(
        source, {}, source.id, None, kept_jobs
    ):
        target = derived_id(source.id, f"overwrite:{replacement}")
        while target in taken:
            target = derived_id(target, "next-copy")
        mapping = {id: derived_id(target, id) for id in source.ids()}
        mapping[source.id] = target
        title = unique_title(
            source.title,
            "Verstehen",
            {
                title_key(history.title)
                for history in prepared.destination.histories.values()
            },
        )
    row = plan.row.model_copy(update={"target_id": target, "target_title": title})
    return SessionPlan(row, source, id_map=mapping, new_copy=target != source.id)


def remapped_entries(entries: list[Entry], mapping: dict[str, str]) -> list[Entry]:
    return [
        ENTRY.validate_python(remap(entry.model_dump(mode="json"), mapping))
        for entry in entries
    ]


def remapped_usage(
    rows: list[UsageRecord], mapping: dict[str, str]
) -> list[UsageRecord]:
    result = []
    for row in rows:
        raw = remap(row.model_dump(mode="json"), mapping)
        changed = UsageRecord.model_validate(raw)
        if (
            row.job_id
            and row.job_id != changed.job_id
            and row.request_id.startswith(row.job_id + "#")
            and row.request_id not in mapping
        ):
            changed.request_id = f"{changed.job_id}#{row.request_id.rsplit('#', 1)[-1]}"
        result.append(changed)
    return result


def imported_contents(
    prepared: PreparedTransfer, source_id: str, mapping: dict[str, str], title: str
) -> SessionContents:
    source = prepared.source.imported[source_id]
    session = Session.model_validate(
        remap(source.session.model_dump(mode="json"), mapping)
    )
    session.title = title
    return SessionContents(
        session,
        remapped_entries(source.entries, mapping),
        [
            JobRecord.model_validate(remap(job.model_dump(mode="json"), mapping))
            for job in source.jobs
        ],
        {mapping.get(id, id): value for id, value in source.inverted_artifacts.items()},
        [
            SideThread.model_validate(remap(thread.model_dump(mode="json"), mapping))
            for thread in source.side_threads
        ],
    )


def reuse_job_links(
    prepared: PreparedTransfer,
    source_id: str,
    target_id: str,
    mapping: dict[str, str],
) -> dict[str, str]:
    """Give incoming jobs the ids the destination already uses for their tool calls."""
    if prepared.request.direction == "import":
        item = prepared.destination.imported.get(target_id)
        saved = item.jobs if item else []
    else:
        saved = [job for job in prepared.lh_data.jobs if job.chat_id == target_id]
    calls = {job.tool_call_id: job.id for job in saved}
    links = {
        job.id: calls[call]
        for job in prepared.source.jobs.get(source_id, [])
        if (call := mapping.get(job.tool_call_id, job.tool_call_id)) in calls
    }
    return {**mapping, **links}


def transfer_session(
    prepared: PreparedTransfer, original_plan: SessionPlan, replacement: str | None
) -> SessionTransfer | None:
    plan = (
        overwrite_plan(prepared, original_plan, replacement)
        if replacement
        else original_plan
    )
    row = plan.row
    if row.action == "unavailable":
        raise ValueError(f"{row.title}: {row.reason}")
    if replacement is None and row.action == "ahead":
        return None
    mapping = dict(plan.id_map)
    if replacement is None:
        mapping = reuse_job_links(prepared, row.id, row.target_id, mapping)
    source = prepared.source.chats[row.id]
    chat = lh.ChatRecord.model_validate(
        remap(source.model_dump(mode="json", by_alias=True), mapping)
    )
    chat.id = row.target_id
    chat.title = row.target_title
    jobs = [
        lh.JobRecord.model_validate(
            remap(job.model_dump(mode="json", by_alias=True), mapping)
        )
        for job in prepared.source.jobs.get(row.id, [])
    ]
    entries = remapped_entries(prepared.source.entries.get(row.id, []), mapping)
    contents = (
        imported_contents(prepared, row.id, mapping, chat.title)
        if prepared.request.direction == "import"
        else None
    )
    target = prepared.destination.chats.get(chat.id)
    if replacement is None and target is not None:
        chat = merge_chat(chat, target)
    return SessionTransfer(
        row.id,
        chat,
        jobs,
        mapping,
        plan,
        replacement,
        contents,
        remapped_usage(prepared.source.usage.get(row.id, []), mapping),
        entries,
    )


def select_sessions(
    prepared: PreparedTransfer, body: ApplyInput
) -> list[SessionTransfer]:
    """Every selected row that brings something: writers first, then sharing rows."""
    transfers = []
    for id in body.sessions:
        transfer = transfer_session(
            prepared, prepared.plans[id], body.overwrite.get(id)
        )
        if transfer is not None:
            transfers.append(transfer)
    return sorted(transfers, key=lambda transfer: transfer.plan.shares)


def auxiliary_additions(prepared: PreparedTransfer, transfer: SessionTransfer) -> bool:
    existing = prepared.destination.histories.get(transfer.chat.id)
    if existing is None:
        return True
    if prepared.request.direction == "import":
        saved = prepared.destination.imported[transfer.chat.id]
        assert transfer.contents is not None
        if any(
            job.id not in {old.id for old in saved.jobs}
            for job in transfer.contents.jobs
        ):
            return True
        threads = {thread.id: thread for thread in saved.side_threads}
        for thread in transfer.contents.side_threads:
            if thread.id not in threads or any(
                message.id not in {old.id for old in threads[thread.id].messages}
                for message in thread.messages
            ):
                return True
        return False
    current = prepared.destination.chats[transfer.chat.id]
    if any(
        job.id not in {old.id for old in prepared.destination.jobs.get(current.id, [])}
        for job in transfer.jobs
    ):
        return True
    threads = {thread.id: thread for thread in current.side_chats or []}
    return any(
        thread.id not in threads
        or any(
            message.id not in {old.id for old in threads[thread.id].messages}
            for message in thread.messages
        )
        for thread in transfer.chat.side_chats or []
    )


def count_sessions(
    prepared: PreparedTransfer, body: ApplyInput, transfers: list[SessionTransfer]
) -> TransferCounts:
    counts = TransferCounts(unchanged=len(body.sessions) - len(transfers))
    for transfer in transfers:
        if transfer.replacement:
            counts.overwritten += 1
        elif transfer.plan.new_copy:
            counts.copied += 1
        elif transfer.chat.id not in prepared.destination.histories:
            counts.added += 1
        elif len(transfer.chat.messages) > len(
            prepared.destination.histories[transfer.chat.id].message_ids
        ) or auxiliary_additions(prepared, transfer):
            counts.extended += 1
        else:
            counts.unchanged += 1
    return counts


def repair_exported_chats(prepared: PreparedTransfer, changes: FileChanges) -> int:
    """Rewrite the chats an older export left unreadable; returns how many it repaired."""
    repaired = 0
    for chat in prepared.lh_data.chats:
        path = prepared.folder / "chats" / f"{chat.id}.json"
        data = json_bytes(repaired_chat(chat))
        if data == json_bytes(chat) or changes.writes.get(path, data) is None:
            continue
        repaired += 1
        if path not in changes.writes:
            changes.put(path, data)
    for job in prepared.lh_data.jobs:
        path = prepared.folder / "jobs" / f"{job.id}.json"
        data = json_bytes(readable_job(job))
        if data != json_bytes(job) and path not in changes.writes:
            changes.put(path, data)
    return repaired


def write_export_chat(
    prepared: PreparedTransfer, transfer: SessionTransfer, changes: FileChanges
) -> None:
    """Write one chat, replacing only the planned extend or named overwrite target."""
    validate_ids(transfer.chat)
    target = prepared.folder / "chats" / f"{transfer.chat.id}.json"
    planned = (
        transfer.replacement == transfer.chat.id
        if transfer.replacement
        else transfer.plan.destination is not None
    )
    if changes.writes.get(target) is not None or (target.exists() and not planned):
        raise ValueError(
            f"{transfer.chat.title}: the write would replace another LearnHarness chat."
        )
    previous = prepared.destination.chats.get(transfer.chat.id)
    data = json_bytes(readable_chat(transfer.chat))
    if transfer.replacement or previous is None or json_bytes(previous) != data:
        changes.put(target, data)


def write_export_jobs(
    prepared: PreparedTransfer, transfer: SessionTransfer, changes: FileChanges
) -> None:
    """Add a chat's jobs; only job files of an overwritten session are replaced."""
    saved = prepared.destination.jobs.get(transfer.chat.id, [])
    linked = {job.tool_call_id for job in saved}
    for job in transfer.jobs:
        validate_id(job.id)
        data = json_bytes(readable_job(job))
        path = prepared.folder / "jobs" / f"{job.id}.json"
        if path in changes.writes:
            if changes.writes[path] not in (None, data):
                raise ValueError(f"Two sessions would write the job {job.id}.")
        elif path.exists():
            owners = prepared.destination.job_owners.get(job.id, set())
            if transfer.chat.id not in owners and job.tool_call_id not in linked:
                raise ValueError(
                    f"The write would replace another chat's job {job.id}."
                )
            continue
        changes.put(path, data)


def write_export_sessions(
    prepared: PreparedTransfer, transfers: list[SessionTransfer], changes: FileChanges
) -> None:
    for transfer in transfers:
        if transfer.replacement:
            changes.put(
                prepared.folder / "chats" / f"{transfer.replacement}.json", None
            )
            for job in prepared.destination.jobs.get(transfer.replacement, []):
                changes.put(prepared.folder / "jobs" / f"{job.id}.json", None)
        write_export_chat(prepared, transfer, changes)
        write_export_jobs(prepared, transfer, changes)
