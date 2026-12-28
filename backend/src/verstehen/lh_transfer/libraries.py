from dataclasses import replace
from pathlib import Path

from pydantic import JsonValue

from verstehen.graph.coverage import coverage_of
from verstehen.lh_transfer import reader
from verstehen.lh_transfer import records as lh
from verstehen.lh_transfer.convert import convert
from verstehen.lh_transfer.entries import convert_assistant
from verstehen.lh_transfer.export import (
    export_jobs,
    export_session,
    load_images,
    shared_job_ids,
)
from verstehen.lh_transfer.matching import OwnedId, SessionHistory
from verstehen.lh_transfer.merge import collect_ids
from verstehen.lh_transfer.models import Library, LocalSnapshot
from verstehen.lh_transfer.readable import readable_chat, readable_job
from verstehen.lh_transfer.reader import ImportRefused, LearnHarnessData
from verstehen.store.entries import Entry, ToolCallPart, ToolResultEntry
from verstehen.store.transfer import SessionContents


def native_history(item: SessionContents) -> SessionHistory:
    sid = item.session.id
    owned = [OwnedId("session", (sid,))]
    owned.extend(OwnedId("entry", (entry.entry_id,)) for entry in item.entries)
    for job in item.jobs:
        owned.extend(
            (
                OwnedId("job", (job.id,)),
                OwnedId("session_job", (sid, job.id)),
                OwnedId("job_call", (sid, job.tool_call_id)),
            )
        )
    for entry in item.entries:
        if entry.kind == "assistant":
            owned.extend(
                OwnedId("job_call", (sid, part.tool_call_id))
                for part in entry.parts
                if isinstance(part, ToolCallPart)
            )
    for thread in item.side_threads:
        owned.append(OwnedId("side_thread", (thread.id,)))
        owned.extend(
            OwnedId("side_exchange", (thread.id, message.id))
            for message in thread.messages
        )
    raw: JsonValue = [
        item.session.model_dump(mode="json"),
        *[entry.model_dump(mode="json") for entry in item.entries],
        *[job.model_dump(mode="json") for job in item.jobs],
        *[thread.model_dump(mode="json") for thread in item.side_threads],
    ]
    return SessionHistory(
        sid,
        item.session.title,
        tuple(entry.entry_id for entry in item.entries),
        frozenset(collect_ids(raw)),
        tuple(owned),
        any(job.status == "running" for job in item.jobs),
        tuple((job.id, job.tool_call_id) for job in item.jobs),
    )


def lh_history(chat: lh.ChatRecord, jobs: list[lh.JobRecord]) -> SessionHistory:
    sid = chat.id
    owned = [
        OwnedId("session", (sid,)),
        *[OwnedId("entry", (message.id,)) for message in chat.messages],
    ]
    for job in jobs:
        owned.extend(
            (
                OwnedId("job", (job.id,)),
                OwnedId("session_job", (sid, job.id)),
                OwnedId("job_call", (sid, job.tool_call_id)),
            )
        )
    for message in chat.messages:
        if isinstance(message, lh.AssistantMessage):
            owned.extend(
                OwnedId("job_call", (sid, block.id))
                for block in message.content
                if isinstance(block, lh.ToolCallBlock)
            )
    for thread in chat.side_chats or []:
        owned.append(OwnedId("side_thread", (thread.id,)))
        owned.extend(
            OwnedId("side_exchange", (thread.id, message.id))
            for message in thread.messages
        )
    raw: JsonValue = [
        chat.model_dump(mode="json", by_alias=True),
        *[job.model_dump(mode="json", by_alias=True) for job in jobs],
    ]
    return SessionHistory(
        sid,
        chat.title,
        tuple(message.id for message in chat.messages),
        frozenset(collect_ids(raw)),
        tuple(owned),
        any(job.status == "running" for job in jobs),
        tuple((job.id, job.tool_call_id) for job in jobs),
    )


def coverage_entries(chat: lh.ChatRecord) -> list[Entry]:
    entries: list[Entry] = []
    for message in chat.messages:
        if isinstance(message, lh.AssistantMessage):
            entries.append(convert_assistant(message))
        elif isinstance(message, lh.ToolResultMessage):
            entries.append(
                ToolResultEntry(
                    entry_id=message.id,
                    tool_call_id=message.tool_call_id,
                    tool_name=message.tool_name,
                    text="\n".join(
                        block.text
                        for block in message.content
                        if isinstance(block, lh.TextBlock)
                    ),
                    is_error=message.is_error,
                )
            )
    return entries


def cache_fingerprints(library: Library) -> None:
    library.fingerprints = {
        sid: {slot.fp: slot.message_id for slot in coverage_of(entries, [], sid).slots}
        for sid, entries in library.entries.items()
    }


def native_library(local: LocalSnapshot, root: Path, *, exporting: bool) -> Library:
    library = Library(graph=local.contents.ledger, graph_usage=local.contents.usage)
    if exporting:
        library.images = load_images(local.contents, root)
    for item in local.contents.sessions:
        sid = item.session.id
        library.histories[sid] = native_history(item)
        library.imported[sid] = item
        library.entries[sid] = item.entries
        library.usage[sid] = [
            row for row in local.contents.usage if row.session_id == sid
        ]
        history = library.histories[sid]
        library.histories[sid] = replace(
            history,
            all_ids=history.all_ids
            | frozenset(row.request_id for row in library.usage[sid]),
        )
        for job in item.jobs:
            library.job_owners.setdefault(job.id, set()).add(sid)

        if exporting:
            try:
                library.chats[sid] = export_session(
                    item, local.contents, library.images
                )
                library.jobs[sid] = export_jobs(
                    item, local.contents.usage, shared_job_ids(local.contents, item)
                )
                library.histories[sid] = replace(
                    library.histories[sid],
                    jobs=tuple((j.id, j.tool_call_id) for j in library.jobs[sid]),
                )
            except (ValueError, OSError) as error:
                library.refused[sid] = str(error)
    cache_fingerprints(library)
    return library


def lh_library(data: LearnHarnessData, *, importing: bool) -> Library:
    graph = convert(
        LearnHarnessData(
            nodes=data.nodes,
            chains=data.chains,
            checkpoints=data.checkpoints,
            coverage=data.coverage,
            sources=data.sources,
            organization=data.organization,
            positions=data.positions,
        ),
        None,
    )
    library = Library(
        graph=graph.contents.ledger,
        graph_usage=graph.contents.usage,
        refused=dict(data.refused_sessions),
        job_owners={id: {owner} for id, owner in data.job_owners.items()},
    )
    for chat in data.chats:
        jobs = [job for job in data.jobs if job.chat_id == chat.id]
        library.histories[chat.id] = lh_history(chat, jobs)
        library.chats[chat.id] = chat
        library.jobs[chat.id] = jobs
        library.entries[chat.id] = coverage_entries(chat)
        if importing:
            try:
                if any(
                    message.lh_questions or message.lh_question_occurrence
                    for message in chat.messages
                ):
                    raise ImportRefused("Plugin question records are not supported.")
                conversion = convert(LearnHarnessData(chats=[chat], jobs=jobs), None)
                library.imported[chat.id] = conversion.contents.sessions[0]
                library.usage[chat.id] = conversion.contents.usage
                library.session_images[chat.id] = conversion.images
                library.images.update(conversion.images)
                library.entries[chat.id] = conversion.contents.sessions[0].entries
                raw: JsonValue = [
                    *[
                        entry.model_dump(mode="json")
                        for entry in library.entries[chat.id]
                    ],
                    *[row.model_dump(mode="json") for row in conversion.contents.usage],
                ]
                history = library.histories[chat.id]
                library.histories[chat.id] = replace(
                    history, all_ids=history.all_ids | frozenset(collect_ids(raw))
                )
            except (ImportRefused, ValueError, OSError) as error:
                library.refused[chat.id] = str(error)
    cache_fingerprints(library)
    return library


def read_lh(folder: Path, *, importing: bool) -> LearnHarnessData:
    present = any((folder / name).is_dir() for name in ("chats", "jobs", "graph"))
    if importing and not present:
        raise ValueError("This is not a LearnHarness data folder.")
    if not present:
        return LearnHarnessData()
    data = reader.read_folder(folder, partial=True)
    if importing:
        data.chats = [readable_chat(chat) for chat in data.chats]
        data.jobs = [readable_job(job) for job in data.jobs]
    return data
