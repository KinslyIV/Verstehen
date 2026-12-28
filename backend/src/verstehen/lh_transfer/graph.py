from typing import Any

from verstehen.graph.coverage import coverage_of
from verstehen.lh_transfer import records as lh
from verstehen.lh_transfer.export import export_extractions
from verstehen.lh_transfer.matching import derived_id
from verstehen.lh_transfer.merge import merge_graph
from verstehen.lh_transfer.models import PreparedTransfer, SessionTransfer
from verstehen.lh_transfer.paths import json_bytes
from verstehen.store.graph import GraphLedger
from verstehen.store.usage import UsageRecord


def graph_files(
    ledger: GraphLedger, sources: list[lh.NotesSource], usage: list[UsageRecord]
) -> dict[str, bytes]:
    raw = ledger.model_dump(mode="json", exclude={"revision"})

    def translate(value: Any) -> Any:
        if isinstance(value, list):
            return [translate(v) for v in value]
        if isinstance(value, dict):
            keys = {
                "session_id": "chatId",
                "message_id": "messageId",
                "created_at": "createdAt",
                "folded_at": "foldedAt",
                "file_path": "filePath",
                "imported_at": "importedAt",
                "parent_id": "parentId",
                "import_path": "importPath",
                "folder_id": "folderId",
            }
            return {
                keys.get(k, k): translate(v)
                for k, v in value.items()
                if k != "instructions"
            }
        return value

    data = translate(raw)
    existing_sources = {source.id: source for source in sources}
    for source in data["sources"]:
        if source["id"] in existing_sources:
            source.update(
                existing_sources[source["id"]].model_dump(
                    mode="json", by_alias=True, exclude_none=True
                )
            )
        elif runs := export_extractions(source["id"], usage):
            source["extractions"] = [
                run.model_dump(mode="json", by_alias=True, exclude_none=True)
                for run in runs
            ]
    result = {
        "graph/format.json": json_bytes({"version": 1}),
        "graph/sources.json": json_bytes({s["id"]: s for s in data["sources"]}),
        "graph/source-organization.json": json_bytes(data["organization"]),
        "graph/positions.json": json_bytes({"positions": data["positions"]}),
    }
    for key, file in [
        ("nodes", "nodes"),
        ("chains", "chains"),
        ("checkpoints", "sessions"),
        ("coverage", "coverage"),
    ]:
        result[f"graph/{file}.jsonl"] = b"".join(
            json_bytes(line) + b"\n" for line in data[key]
        )
    return result


def remap_provenance(
    prepared: PreparedTransfer, transfers: list[SessionTransfer]
) -> GraphLedger:
    graph = prepared.source.graph.model_copy(deep=True)
    for transfer in transfers:
        sid = transfer.source_id
        target = transfer.chat.id
        mapping = transfer.mapping
        for line in [*graph.nodes, *graph.chains]:
            for point in line.provenance:
                if point.session_id == sid:
                    point.session_id = target
                    point.message_id = mapping.get(point.message_id, point.message_id)
        source_slots = coverage_of(prepared.source.entries.get(sid, []), [], sid).slots
        target_slots = coverage_of(transfer.entries, [], target).slots
        fingerprints = {old.fp: new.fp for old, new in zip(source_slots, target_slots)}
        for row in graph.coverage:
            if row.session_id == sid:
                row.session_id = target
                row.fp = fingerprints.get(row.fp, row.fp)
        for row in graph.checkpoints:
            if row.session_id == sid:
                row.session_id = target
        if sid in graph.organization.placements:
            graph.organization.placements[target] = graph.organization.placements.pop(
                sid
            )
    return graph


def filter_missing_messages(
    prepared: PreparedTransfer, graph: GraphLedger, transfers: list[SessionTransfer]
) -> None:
    messages = {
        history.id: set(history.message_ids)
        for history in prepared.destination.histories.values()
    }
    fingerprints = dict(prepared.source.fingerprints)
    for transfer in transfers:
        messages[transfer.chat.id] = {message.id for message in transfer.chat.messages}
        fingerprints[transfer.chat.id] = {
            slot.fp: slot.message_id
            for slot in coverage_of(transfer.entries, [], transfer.chat.id).slots
        }
    for line in [*graph.nodes, *graph.chains]:
        line.provenance = [
            point
            for point in line.provenance
            if point.session_id not in messages
            or not point.message_id
            or point.message_id in messages[point.session_id]
        ]
    graph.coverage = [
        row
        for row in graph.coverage
        if row.session_id not in messages
        or fingerprints.get(row.session_id, {}).get(row.fp) in messages[row.session_id]
    ]


def selected_organization(
    graph: GraphLedger, transfers: list[SessionTransfer]
) -> GraphLedger:
    selected = {transfer.chat.id for transfer in transfers}
    placements = {
        id: place
        for id, place in graph.organization.placements.items()
        if id in selected
    }
    needed = {
        place.folder_id for place in placements.values() if place.folder_id is not None
    }
    parents = {folder.id: folder.parent_id for folder in graph.organization.folders}
    for id in list(needed):
        visited = set()
        while id in parents and parents[id] is not None:
            if id in visited:
                raise ValueError("Folder hierarchy has a cycle")
            visited.add(id)
            parent = parents[id]
            assert parent is not None
            id = parent
            needed.add(id)
    return GraphLedger(
        organization=graph.organization.model_copy(
            update={
                "placements": placements,
                "folders": [
                    folder
                    for folder in graph.organization.folders
                    if folder.id in needed
                ],
            }
        )
    )


def fresh_folder_ids(prepared: PreparedTransfer, graph: GraphLedger) -> None:
    retired = {
        id
        for entity, id in prepared.local.retired
        if entity == "graph_source_folder_id"
    }
    occupied = {folder.id for folder in graph.organization.folders} | {
        folder.id for folder in prepared.destination.graph.organization.folders
    }
    mapping = {}
    for folder in graph.organization.folders:
        if folder.id not in retired:
            continue
        id = derived_id("learnharness-folder", folder.id)
        while id in retired or id in occupied:
            id = derived_id(id, "next-copy")
        mapping[folder.id] = id
    for folder in graph.organization.folders:
        folder.id = mapping.get(folder.id, folder.id)
        folder.parent_id = (
            mapping.get(folder.parent_id, folder.parent_id)
            if folder.parent_id
            else None
        )
    for place in graph.organization.placements.values():
        place.folder_id = (
            mapping.get(place.folder_id, place.folder_id) if place.folder_id else None
        )


def transfer_graph(
    prepared: PreparedTransfer, transfers: list[SessionTransfer], *, include_graph: bool
) -> GraphLedger:
    graph = remap_provenance(prepared, transfers)
    for transfer in transfers:
        if (
            transfer.replacement
            and transfer.chat.id not in graph.organization.placements
        ):
            place = prepared.destination.graph.organization.placements.get(
                transfer.replacement
            )
            if place is not None:
                graph.organization.placements[transfer.chat.id] = place.model_copy()
    if include_graph:
        filter_missing_messages(prepared, graph, transfers)
    else:
        graph = selected_organization(graph, transfers)
    if prepared.request.direction == "import":
        fresh_folder_ids(prepared, graph)
    return merge_graph(prepared.destination.graph, graph)
