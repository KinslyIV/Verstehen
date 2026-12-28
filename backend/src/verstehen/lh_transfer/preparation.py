from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from verstehen.lh_transfer.backup import FileChanges
from verstehen.lh_transfer.files import check_files, scan_files
from verstehen.lh_transfer.graph import graph_files, transfer_graph
from verstehen.lh_transfer.libraries import lh_library, native_library, read_lh
from verstehen.lh_transfer.matching import label_for, plan_sessions
from verstehen.lh_transfer.models import (
    ApplyInput,
    LocalSnapshot,
    PreparedTransfer,
    PreviewInput,
    SessionMatch,
    TransferCounts,
    TransferPreview,
)
from verstehen.lh_transfer.notebooks import plan_transfer_notebooks, read_notebooks
from verstehen.lh_transfer.notes import (
    continues,
    joined_notes,
    learnharness_notes,
    plan_session_notes,
)
from verstehen.lh_transfer.paths import json_bytes, require_stopped, safe_folder
from verstehen.lh_transfer.prompts import (
    export_prompts,
    prompt_choices,
    read_settings,
    switches_of,
)
from verstehen.lh_transfer.sessions import (
    count_sessions,
    repair_exported_chats,
    select_sessions,
    write_export_sessions,
)
from verstehen.store.transfer import StoreContents


@dataclass
class PreparedWrites:
    changes: FileChanges
    contents: StoreContents | None
    notes: dict[str, list[Path]]
    counts: TransferCounts
    warnings: list[str]
    note_warnings: list[str]
    prompts: dict[str, bool]
    expected_histories: dict[str, tuple[str, ...] | None]


def prepare_transfer(
    body: PreviewInput, local: LocalSnapshot, data_dir: Path
) -> PreparedTransfer:
    folder = safe_folder(body.folder, data_dir)
    files = scan_files(
        data_dir,
        folder,
        local.notes_root,
        [Path(path) for state in local.notes_states.values() for path in state.paths],
    )
    importing = body.direction == "import"
    data = read_lh(folder, importing=importing)
    native = native_library(local, data_dir, exporting=not importing)
    lh = lh_library(data, importing=importing)
    source, destination = (lh, native) if importing else (native, lh)
    plans = plan_sessions(
        list(source.histories.values()),
        list(destination.histories.values()),
        "LearnHarness" if importing else "Verstehen",
        local.retired if importing else frozenset(),
        refused=source.refused,
        reserved=destination.refused,
        job_owners=destination.job_owners,
    )
    for plan in plans:
        reason = None
        if plan.source.running or (
            plan.destination is not None and plan.destination.running
        ):
            reason = "This session has an active turn or running jobs."
        local_id = plan.row.target_id if importing else plan.source.id
        if local_id in local.busy:
            reason = "This session has an active turn or running jobs."
        if reason:
            plan.row.action = "unavailable"
            plan.row.checked = False
            plan.row.reason = reason
            plan.row.overwrite_candidates = []
        plan.row.label = label_for(
            plan.row, "LearnHarness" if importing else "Verstehen"
        )
    rows = [plan.row for plan in plans]
    for id, reason in source.refused.items():
        if id not in source.histories:
            rows.append(
                SessionMatch(
                    id=id,
                    title=id,
                    target_id=id,
                    target_title=id,
                    action="unavailable",
                    label="Can't be transferred",
                    reason=reason,
                    checked=False,
                )
            )
    roots = (folder, data_dir) if importing else (data_dir, folder)
    lh_settings = read_settings(folder)
    switches = switches_of(lh_settings) if importing else local.switches
    target_switches = local.switches if importing else switches_of(lh_settings)
    prompts = prompt_choices(*roots, switches, target_switches)
    notes = {id: joined_notes(state.paths) for id, state in local.notes_states.items()}
    lh_notes = learnharness_notes(folder)
    for row in rows:
        for candidate in row.overwrite_candidates:
            old = lh_notes.get(candidate.id)
            incoming = notes.get(row.id)
            if (
                old is not None
                and incoming is not None
                and not continues(incoming, old)
                and not continues(old, incoming)
            ):
                candidate.note_warning = (
                    "LearnHarness note differs; its text will be kept."
                )
    read_notebooks(data_dir)
    read_notebooks(folder)
    warnings = []
    if importing and local.paired:
        warnings.append("Notes and notebooks stay on this device")
    if not importing and (warning := require_stopped(folder)):
        warnings.append(warning)
    if data.corrupt_lines:
        warnings.append(
            "Skipped unreadable graph lines: " + ", ".join(data.corrupt_lines)
        )
    fingerprint = sha256(
        json_bytes(
            {
                "direction": body.direction,
                "folder": str(folder),
                "local": asdict(local.contents),
                "switches": local.switches,
                "notes_root": str(local.notes_root),
                "note_states": local.notes_states,
                "retired": sorted(local.retired),
                "lh": asdict(data),
                "files": asdict(files),
                "rows": rows,
            }
        )
    ).hexdigest()
    preview = TransferPreview(
        direction=body.direction,
        folder=str(folder),
        fingerprint=fingerprint,
        sessions=rows,
        prompts=prompts,
        warnings=warnings,
        note_warnings=[],
    )
    check_files(files)
    return PreparedTransfer(
        body,
        data_dir,
        folder,
        local,
        data,
        source,
        destination,
        {plan.source.id: plan for plan in plans},
        preview,
        notes,
        lh_notes,
        files,
    )


def validate_selection(prepared: PreparedTransfer, body: ApplyInput) -> None:
    rows = {row.id: row for row in prepared.preview.sessions}
    if body.direction == "import" and body.overwrite:
        raise ValueError("Import never overwrites a session.")
    if (
        len(set(body.sessions)) != len(body.sessions)
        or set(body.sessions) - rows.keys()
        or set(body.overwrite) - set(body.sessions)
    ):
        raise ValueError("Invalid session selection.")
    if any(rows[id].action == "unavailable" for id in body.sessions):
        raise ValueError("A selected session cannot be transferred.")
    extended = {rows[id].target_id for id in body.sessions if id not in body.overwrite}
    if len(set(body.overwrite.values())) != len(body.overwrite) or extended & set(
        body.overwrite.values()
    ):
        raise ValueError("Choose each export destination once.")
    written = [
        rows[id].target_id
        for id in body.sessions
        if id not in body.overwrite and prepared.plans[id].writes
    ]
    if len(set(written)) != len(written):
        raise ValueError("Two selected sessions would write the same destination.")
    if not body.sessions and not body.prompts and not body.graph:
        raise ValueError("Select sessions, prompts or the knowledge graph.")
    if set(body.prompts) - {prompt.key for prompt in prepared.preview.prompts}:
        raise ValueError("Invalid prompt selection.")


def build_writes(prepared: PreparedTransfer, body: ApplyInput) -> PreparedWrites:
    validate_selection(prepared, body)
    selected = select_sessions(prepared, body)
    changes = FileChanges()
    warnings = list(prepared.preview.warnings)
    note_warnings: list[str] = []
    notes = plan_session_notes(
        prepared, selected, changes, note_warnings, include=body.notes
    )
    plan_transfer_notebooks(prepared, selected, changes, warnings)
    transfers = [transfer for transfer in selected if not transfer.plan.shares]
    graph = transfer_graph(prepared, transfers, include_graph=body.graph)
    counts = count_sessions(prepared, body, transfers)
    contents = None
    expected: dict[str, tuple[str, ...] | None] = {}
    if body.direction == "import":
        contents = StoreContents(ledger=graph)
        for transfer in transfers:
            assert transfer.contents is not None
            contents.sessions.append(transfer.contents)
            contents.usage.extend(transfer.usage)
            destination = prepared.destination.histories.get(transfer.chat.id)
            expected[transfer.chat.id] = (
                destination.message_ids if destination else None
            )
            for digest, image in prepared.source.session_images.get(
                transfer.source_id, {}
            ).items():
                path = prepared.data_dir / "images" / f"{digest}.{image.extension}"
                if not path.exists():
                    changes.put(path, image.data)
        if body.graph:
            contents.usage.extend(prepared.source.graph_usage)
        for prompt in prepared.preview.prompts:
            if prompt.key in body.prompts:
                changes.put(
                    prepared.data_dir / "prompts" / prompt.key, prompt.incoming.encode()
                )
    else:
        expected = {
            id: prepared.source.histories[id].message_ids for id in body.sessions
        }
        write_export_sessions(prepared, transfers, changes)
        if repaired := repair_exported_chats(prepared, changes):
            warnings.append(
                f"Repairs {repaired} LearnHarness session(s) that an earlier export left partly unreadable"
            )
        if transfers or body.graph:
            for name, data in graph_files(
                graph, prepared.lh_data.sources, prepared.local.contents.usage
            ).items():
                if body.graph or name == "graph/source-organization.json":
                    changes.put(prepared.folder / name, data)
        export_prompts(changes, prepared.folder, prepared.preview.prompts, body.prompts)
    return PreparedWrites(
        changes,
        contents,
        notes,
        counts,
        list(dict.fromkeys(warnings)),
        list(dict.fromkeys(note_warnings)) if body.notes else [],
        {
            prompt.key: prompt.enabled
            for prompt in prepared.preview.prompts
            if prompt.key in body.prompts
        },
        expected,
    )
