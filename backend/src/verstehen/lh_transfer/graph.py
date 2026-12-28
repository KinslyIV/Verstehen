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
    # LearnHarness refuses the whole file when an optional field is null.
    for item in data["organization"]["folders"]:
        if item["importPath"] is None:
            del item["importPath"]
    for item in data["organization"]["placements"].values():
        if item["name"] is None:
            del item["name"]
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
    """Move each record once, by the source session it came from, to its target."""
    graph = prepared.source.graph.model_copy(deep=True)
    moved = {transfer.source_id: transfer for transfer in transfers}
    targets = {transfer.chat.id for transfer in transfers}
    graph.checkpoints = [
        row
        for row in graph.checkpoints
        if row.session_id in moved or row.session_id not in targets
    ]
    for line in [*graph.nodes, *graph.chains]:
        for point in line.provenance:
            if transfer := moved.get(point.session_id):
                point.session_id = transfer.chat.id
                point.message_id = transfer.mapping.get(
                    point.message_id, point.message_id
                )
    fingerprints = {}
    for sid, transfer in moved.items():
        old = coverage_of(prepared.source.entries.get(sid, []), [], sid).slots
        new = coverage_of(transfer.entries, [], transfer.chat.id).slots
        fingerprints[sid] = {before.fp: after.fp for before, after in zip(old, new)}
    for row in graph.coverage:
        if transfer := moved.get(row.session_id):
            row.fp = fingerprints[row.session_id].get(row.fp, row.fp)
            row.session_id = transfer.chat.id
    for row in graph.checkpoints:
        if transfer := moved.get(row.session_id):
            row.session_id = transfer.chat.id
    placements = graph.organization.placements
    carried = {
        transfer.chat.id: placements[sid]
        for sid, transfer in moved.items()
        if sid in placements
    }
    for id in moved.keys() | targets:
        placements.pop(id, None)
    placements.update(carried)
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


def overwritten_destination(
    prepared: PreparedTransfer, graph: GraphLedger, transfers: list[SessionTransfer]
) -> GraphLedger:
    """An overwrite keeps the replaced folder, unless Verstehen puts the session in one."""
    theirs = prepared.destination.graph.organization.placements
    destination = prepared.destination.graph.model_copy(deep=True)
    placements = destination.organization.placements
    for transfer in transfers:
        if transfer.replacement is None:
            continue
        ours = graph.organization.placements.get(transfer.chat.id)
        placements.pop(transfer.chat.id, None)
        if (ours is None or ours.folder_id is None) and transfer.replacement in theirs:
            placements[transfer.chat.id] = theirs[transfer.replacement].model_copy()
    return destination


def transfer_graph(
    prepared: PreparedTransfer, transfers: list[SessionTransfer], *, include_graph: bool
) -> GraphLedger:
    graph = remap_provenance(prepared, transfers)
    if include_graph:
        filter_missing_messages(prepared, graph, transfers)
    else:
        graph = selected_organization(graph, transfers)
    if prepared.request.direction == "import":
        fresh_folder_ids(prepared, graph)
    return merge_graph(overwritten_destination(prepared, graph, transfers), graph)
