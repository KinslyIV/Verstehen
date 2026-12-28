from pydantic import JsonValue

from verstehen.lh_transfer.matching import derived_id
from verstehen.lh_transfer.records import ChatRecord
from verstehen.store.graph import GraphLedger

ID_KEYS = {
    "id",
    "entry_id",
    "message_id",
    "messageId",
    "session_id",
    "sessionId",
    "chatId",
    "tool_call_id",
    "toolCallId",
    "job_id",
    "jobId",
    "thread_id",
    "threadId",
    "request_id",
    "requestId",
    "first_kept_entry_id",
    "last_summarized_entry_id",
    "firstKeptMessageId",
    "problem_call_id",
    "problemCallId",
    "plan_call_id",
    "planCallId",
    "from",
    "to",
    "current",
    "nodeId",
    "node_id",
    "visualizerId",
    "visualizer_id",
    "notebookId",
    "notebook_id",
}


def collect_ids(value: JsonValue) -> set[str]:
    if isinstance(value, list):
        return set().union(*(collect_ids(item) for item in value))
    if isinstance(value, dict):
        result = {
            item
            for key, item in value.items()
            if key in ID_KEYS
            and key
            not in ("visualizerId", "visualizer_id", "notebookId", "notebook_id")
            and isinstance(item, str)
        }
        for item in value.values():
            result.update(collect_ids(item))
        return result
    return set()


def remap(value: JsonValue, mapping: dict[str, str], key: str = "") -> JsonValue:
    if isinstance(value, list):
        return [remap(item, mapping, key) for item in value]
    if isinstance(value, dict):
        return {
            mapping.get(k, k) if key in ("lhQuestions", "placements") else k: remap(
                item, mapping, k
            )
            for k, item in value.items()
        }
    if isinstance(value, str):
        if key in ID_KEYS:
            return mapping.get(value, value)
        if key == "partId":
            for old, new in mapping.items():
                if value.startswith(old + "-t"):
                    return new + value[len(old) :]
    return value


def copy_chat(
    chat: ChatRecord, copy_id: str, title: str, extra: JsonValue
) -> tuple[ChatRecord, dict[str, str]]:
    raw = chat.model_dump(mode="json", by_alias=True, exclude_none=True)
    mapping = {id: derived_id(copy_id, id) for id in collect_ids([raw, extra])}
    mapping[chat.id] = copy_id
    copied = ChatRecord.model_validate(remap(raw, mapping))
    copied.title = title
    return copied, mapping


def merge_chat(incoming: ChatRecord, destination: ChatRecord) -> ChatRecord:
    result = destination.model_copy(deep=True)
    result.messages.extend(incoming.messages[len(destination.messages) :])
    result.updated_at = max(incoming.updated_at, destination.updated_at)
    result.image_snapshots = {
        **(incoming.image_snapshots or {}),
        **(destination.image_snapshots or {}),
    }
    turns = {turn.id: turn for turn in destination.turns or []}
    for turn in incoming.turns or []:
        turns.setdefault(turn.id, turn)
    result.turns = list(turns.values())
    threads = {
        thread.id: thread.model_copy(deep=True)
        for thread in destination.side_chats or []
    }
    for thread in incoming.side_chats or []:
        if thread.id not in threads:
            threads[thread.id] = thread
        else:
            saved = threads[thread.id]
            ids = {m.id for m in saved.messages}
            saved.messages.extend(m for m in thread.messages if m.id not in ids)
    result.side_chats = list(threads.values())
    if len(incoming.messages) > len(destination.messages):
        result.tree = incoming.tree
    runs = {r.started_at: r for r in destination.extractions or []}
    for run in incoming.extractions or []:
        runs.setdefault(run.started_at, run)
    result.extractions = list(runs.values()) or None
    return result


def merge_graph(destination: GraphLedger, incoming: GraphLedger) -> GraphLedger:
    result = destination.model_copy(deep=True)
    for field in ("nodes", "chains"):
        rows = getattr(result, field)
        by_id = {row.id: row for row in rows}
        for row in getattr(incoming, field):
            if row.id not in by_id:
                rows.append(row.model_copy(deep=True))
                by_id[row.id] = rows[-1]
            else:
                saved = by_id[row.id]
                for point in row.provenance:
                    if point not in saved.provenance:
                        saved.provenance.append(point)
                if field == "nodes":
                    for alias in row.aliases:
                        if alias not in saved.aliases:
                            saved.aliases.append(alias)
    for field in ("coverage", "checkpoints", "sources"):
        rows = getattr(result, field)
        keys = {
            (row.session_id, row.fp)
            if field == "coverage"
            else row.session_id
            if field == "checkpoints"
            else row.id
            for row in rows
        }
        for row in getattr(incoming, field):
            key = (
                (row.session_id, row.fp)
                if field == "coverage"
                else row.session_id
                if field == "checkpoints"
                else row.id
            )
            if key not in keys:
                rows.append(row.model_copy(deep=True))
                keys.add(key)
    folders = result.organization.folders
    by_id = {f.id: f for f in folders}
    mapping = {}
    remaining = list(incoming.organization.folders)
    while remaining:
        ready = [f for f in remaining if f.parent_id is None or f.parent_id in mapping]
        if not ready:
            raise ValueError("Folder hierarchy has a cycle or missing parent")
        for folder in ready:
            parent = mapping.get(folder.parent_id) if folder.parent_id else None
            match = by_id.get(folder.id) or next(
                (f for f in folders if f.name == folder.name and f.parent_id == parent),
                None,
            )
            if match is None:
                match = folder.model_copy(
                    update={"parent_id": parent, "instructions": None}
                )
                folders.append(match)
                by_id[match.id] = match
            mapping[folder.id] = match.id
            remaining.remove(folder)
    for sid, place in incoming.organization.placements.items():
        if sid not in result.organization.placements:
            result.organization.placements[sid] = place.model_copy(
                update={
                    "folder_id": mapping.get(place.folder_id)
                    if place.folder_id
                    else None
                }
            )
    for id, position in incoming.positions.items():
        result.positions.setdefault(id, position)
    return result
