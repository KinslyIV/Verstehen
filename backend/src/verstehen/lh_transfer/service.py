import asyncio
import json
import os
import re
import socket
import sys
from collections.abc import Callable
from contextlib import AsyncExitStack
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from verstehen.graph.coverage import coverage_of
from verstehen.lh_transfer import records as lh
from verstehen.lh_transfer.backup import FileChanges, safe_path
from verstehen.lh_transfer.convert import convert
from verstehen.lh_transfer.entries import convert_assistant
from verstehen.lh_transfer.export import (
    export_extractions,
    export_jobs,
    export_session,
    load_images,
    shared_job_ids,
)
from verstehen.lh_transfer.matching import SessionMatch, match_sessions
from verstehen.lh_transfer.merge import copy_chat, merge_chat, merge_graph, remap
from verstehen.lh_transfer.notebooks import (
    copy_notebook_ids,
    plan_notebooks,
    read_notebooks,
)
from verstehen.lh_transfer.notes import joined_notes, plan_note
from verstehen.lh_transfer.prompts import (
    PromptChoice,
    export_prompts,
    prompt_choices,
    read_settings,
    switches_of,
)
from verstehen.lh_transfer.reader import ImportRefused, LearnHarnessData, read_folder
from verstehen.session.runtime import RuntimeRegistry
from verstehen.store.backup import backup_database
from verstehen.store.database import DATABASE_FILE, Database
from verstehen.store.entries import Entry, ToolResultEntry
from verstehen.store.graph import GraphLedger
from verstehen.store.session_notes import SessionNotesStore
from verstehen.store.settings import SettingsStore
from verstehen.store.transfer import (
    append_contents,
    append_note_paths,
    paired,
    record_prompt,
    set_prompt_switches,
    snapshot,
)

Direction = Literal["import", "export"]


class PreviewInput(BaseModel):
    direction: Direction
    folder: str


class TransferPreview(BaseModel):
    direction: Direction
    folder: str
    fingerprint: str
    sessions: list[SessionMatch]
    prompts: list[PromptChoice]
    warnings: list[str]


class ApplyInput(PreviewInput):
    fingerprint: str
    sessions: list[str]
    prompts: list[str] = Field(default_factory=list)
    overwrite: dict[str, str] = Field(default_factory=dict)
    graph: bool = True


class TransferResult(BaseModel):
    backup_path: str
    warnings: list[str]
    sessions: int


class StalePreview(ValueError):
    pass


def default_folder() -> str:
    if sys.platform == "darwin":
        return str(
            Path.home() / "Library" / "Application Support" / "LearnHarness" / "data"
        )
    if sys.platform == "win32":
        return str(
            Path(os.environ.get("APPDATA", str(Path.home()))) / "LearnHarness" / "data"
        )
    return str(
        Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
        / "LearnHarness"
        / "data"
    )


def require_stopped(folder: Path) -> str:
    lock = folder.parent / "SingletonLock"
    if not lock.is_symlink():
        return "Stop the LearnHarness server before exporting to a source checkout."
    host, separator, pid = os.readlink(lock).rpartition("-")
    if not separator or not pid.isdigit():
        raise ValueError(
            "LearnHarness has an unreadable SingletonLock; close it before exporting."
        )
    if host != socket.gethostname():
        raise ValueError(
            "LearnHarness may be running on another host; close it before exporting."
        )
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return ""
    except PermissionError:
        pass
    raise ValueError("LearnHarness is running. Close it before exporting.")


def json_bytes(value: object) -> bytes:
    def encode(item):
        if isinstance(item, BaseModel):
            return item.model_dump(mode="json", by_alias=True, exclude_none=True)
        if isinstance(item, bytes):
            return sha256(item).hexdigest()
        return str(item)

    return json.dumps(
        value, default=encode, sort_keys=True, ensure_ascii=False
    ).encode()


def graph_files(
    ledger: GraphLedger, sources: list[lh.NotesSource], usage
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


def safe_folder(folder: str, local: Path) -> Path:
    path = Path(folder).expanduser().absolute()
    safe_path(path)
    if path == local or path.is_relative_to(local) or local.is_relative_to(path):
        raise ValueError("Choose a separate LearnHarness data folder.")
    if not path.is_dir():
        raise ValueError("Choose an existing data folder.")
    for directory, pattern in [("chats", "*.json"), ("jobs", "*.json"), ("graph", "*")]:
        safe_path(path / directory)
        for file in (path / directory).glob(pattern):
            safe_path(file)
    return path


class TransferService:
    """Prepare both directions without writes, then apply one fingerprinted, backed-up transfer."""

    def __init__(
        self,
        database: Database,
        data_dir: Path,
        runtimes: RuntimeRegistry,
        on_import: Callable[[], None] | None = None,
        prompt_locks: tuple[asyncio.Lock, ...] = (),
    ):
        self.database = database
        self.data_dir = data_dir
        self.runtimes = runtimes
        self.lock = asyncio.Lock()
        self.on_import = on_import
        self.prompt_locks = prompt_locks

    async def prepare(self, body: PreviewInput):
        async with self.database.read() as connection:
            initial_changes = connection.total_changes
        folder = safe_folder(body.folder, self.data_dir)
        warnings = []
        if body.direction == "export":
            warning = require_stopped(folder)
            if warning:
                warnings.append(warning)
        else:
            async with self.database.read() as connection:
                if await paired(connection):
                    warnings.append("Notes and notebooks stay on this device")
        local = await snapshot(self.database)
        data = (
            read_folder(folder, partial=True)
            if any((folder / name).is_dir() for name in ("chats", "jobs", "graph"))
            else LearnHarnessData()
        )
        if body.direction == "import" and not any(
            (folder / name).is_dir() for name in ("chats", "jobs", "graph")
        ):
            raise ValueError("This is not a LearnHarness data folder.")
        local_images = load_images(local, self.data_dir)
        local_chats = []
        refused = {}
        for item in local.sessions:
            try:
                local_chats.append(export_session(item, local, local_images))
            except (ValueError, OSError) as error:
                refused[item.session.id] = str(error)
        incoming = data.chats if body.direction == "import" else local_chats
        destination = local_chats if body.direction == "import" else data.chats
        rows = match_sessions(
            incoming,
            destination,
            "LearnHarness" if body.direction == "import" else "Verstehen",
        )
        for row in rows:
            chat = next(c for c in incoming if c.id == row.id)
            try:
                if body.direction == "export" and row.id in data.refused_sessions:
                    raise ValueError(data.refused_sessions[row.id])
                if body.direction == "import":
                    if any(
                        m.lh_questions or m.lh_question_occurrence
                        for m in chat.messages
                    ):
                        raise ValueError("Plugin question records are not supported.")
                    convert(
                        LearnHarnessData(
                            chats=[chat],
                            jobs=[j for j in data.jobs if j.chat_id == chat.id],
                        ),
                        None,
                    )
                runtime = self.runtimes.get(
                    row.target_id if body.direction == "import" else row.id
                )
                busy = (
                    runtime.turn_in_flight
                    or runtime.compaction is not None
                    or runtime.rewinding
                )
                jobs = (
                    [j for j in data.jobs if j.chat_id == row.id]
                    if body.direction == "import"
                    else next(
                        item.jobs
                        for item in local.sessions
                        if item.session.id == row.id
                    )
                )
                if busy or any(j.status == "running" for j in jobs):
                    raise ValueError("This session has an active turn or running jobs.")
            except (ImportRefused, ValueError, OSError) as error:
                row.action = "unavailable"
                row.checked = False
                row.reason = str(error)
                row.overwrite_candidates = []
        missing = data.refused_sessions if body.direction == "import" else refused
        for id, reason in missing.items():
            rows.append(
                SessionMatch(
                    id=id,
                    title=id,
                    target_id=id,
                    target_title=id,
                    action="unavailable",
                    checked=False,
                    reason=reason,
                )
            )
        switches = (
            switches_of(read_settings(folder))
            if body.direction == "import"
            else await SettingsStore(self.database).get("agent.prompts") or {}
        )
        source, target = (
            (folder, self.data_dir)
            if body.direction == "import"
            else (self.data_dir, folder)
        )
        if not isinstance(switches, dict):
            raise ValueError("Invalid prompt switches")
        destination_switches = (
            (await SettingsStore(self.database).get("agent.prompts") or {})
            if body.direction == "import"
            else switches_of(read_settings(folder))
        )
        if not isinstance(destination_switches, dict):
            raise ValueError("Invalid destination prompt switches")
        prompts = prompt_choices(source, target, switches, destination_switches)
        notes_states = {
            item.session.id: await SessionNotesStore(self.database).get(item.session.id)
            for item in local.sessions
        }
        notes = {sid: joined_notes(state.paths) for sid, state in notes_states.items()}
        lh_notes = {
            chat.id: self.read_note(
                folder / "core-plugin-data" / "session-notes" / f"{chat.id}.md"
            )
            for chat in data.chats
        }
        import_note_destinations = {}
        if body.direction == "import":
            notes_root = Path(
                await SettingsStore(self.database).read_notes_dir()
                or self.data_dir / "notes"
            )
            safe_path(notes_root)
            for row in rows:
                for path in sorted(
                    notes_root.glob(f"learnharness-{row.target_id}*.md")
                ):
                    safe_path(path)
                    import_note_destinations[str(path)] = path.read_text()
        notebooks_source = read_notebooks(source)
        notebooks_destination = read_notebooks(target)
        async with self.database.read() as connection:
            changes = connection.total_changes
            if changes != initial_changes:
                raise StalePreview(
                    "Verstehen changed while preparing the preview. Reload the preview."
                )
        fingerprint = sha256(
            json_bytes(
                {
                    "local": asdict(local),
                    "lh": asdict(data),
                    "prompts": prompts,
                    "settings": await SettingsStore(self.database).get("agent.prompts"),
                    "lh_settings": read_settings(folder),
                    "notes": notes,
                    "lh_notes": lh_notes,
                    "notes_states": notes_states,
                    "notebooks": (notebooks_source, notebooks_destination),
                    "images": local_images,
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
        )
        return preview, local, data, notes, lh_notes, changes

    @staticmethod
    def read_note(path: Path) -> str | None:
        safe_path(path)
        return path.read_text() if path.is_file() else None

    async def preview(self, body: PreviewInput) -> TransferPreview:
        async with self.lock:
            preview, local, data, notes, lh_notes, _ = await self.prepare(body)
            await self.build(
                body,
                preview,
                local,
                data,
                notes,
                lh_notes,
                [r.id for r in preview.sessions if r.checked],
                [],
                {},
            )
            return preview

    async def build(
        self,
        body,
        preview,
        local,
        data,
        notes,
        lh_notes,
        selected,
        prompts,
        overwrite,
        include_graph=True,
    ):
        folder = Path(preview.folder)
        importing = body.direction == "import"
        source, target = (
            (folder, self.data_dir) if importing else (self.data_dir, folder)
        )
        images = load_images(local, self.data_dir)
        local_chats = []
        for item in local.sessions:
            if item.session.kind not in ("teach", "practice"):
                continue
            try:
                local_chats.append(export_session(item, local, images))
            except ValueError, OSError:
                continue
        incoming = data.chats if importing else local_chats
        destination = local_chats if importing else data.chats
        by_id = {c.id: c for c in destination}
        incoming_jobs = (
            data.jobs
            if importing
            else [
                j
                for item in local.sessions
                if item.session.kind in ("teach", "practice")
                for j in export_jobs(item, local.usage, shared_job_ids(local, item))
            ]
        )
        changes = FileChanges()
        transferred = []
        jobs = []
        mappings = {}
        session_map = {}
        note_paths = {}
        for row in preview.sessions:
            if row.id not in selected:
                continue
            if row.action == "unavailable":
                raise ValueError(f"{row.title}: {row.reason}")
            replacement = overwrite.get(row.id)
            if replacement and (
                importing or replacement not in {c.id for c in row.overwrite_candidates}
            ):
                raise ValueError(
                    "Overwrite is only allowed for a named export destination from this preview."
                )
            if row.action == "ahead" and not replacement:
                continue
            chat = next(c for c in incoming if c.id == row.id).model_copy(deep=True)
            chat_jobs = [
                j.model_copy(deep=True) for j in incoming_jobs if j.chat_id == row.id
            ]
            if replacement:
                replaced = by_id[replacement]
                replaced_note = (
                    folder / "core-plugin-data" / "session-notes" / f"{replacement}.md"
                )
                if replaced_note.is_file():
                    changes.put(replaced_note, replaced_note.read_bytes())
                changes.put(folder / "chats" / f"{replacement}.json", None)
                for job in data.jobs:
                    if job.chat_id in (replacement, chat.id):
                        changes.put(folder / "jobs" / f"{job.id}.json", None)
                if replacement != chat.id:
                    old_note = lh_notes.get(replacement)
                    if old_note is not None:
                        # Keep the old note intact and carry its text into the replacement note.
                        lh_notes[chat.id] = old_note
                if (
                    chat.id not in local.ledger.organization.placements
                    and data.organization
                ):
                    place = data.organization.placements.get(replaced.id)
                    if place:
                        data.organization.placements[chat.id] = place
            elif row.target_id != row.id:
                extra = [j.model_dump(mode="json", by_alias=True) for j in chat_jobs]
                chat, mapping = copy_chat(chat, row.target_id, row.target_title, extra)
                mappings[row.id] = mapping
                chat_jobs = [
                    lh.JobRecord.model_validate(
                        remap(j.model_dump(mode="json", by_alias=True), mapping)
                    )
                    for j in chat_jobs
                ]
            if importing:
                saved_item = next(
                    (item for item in local.sessions if item.session.id == chat.id),
                    None,
                )
                if saved_item is not None:
                    job_mapping = {
                        job.id: saved.id
                        for job in chat_jobs
                        for saved in saved_item.jobs
                        if job.tool_call_id == saved.tool_call_id
                    }
                    if job_mapping:
                        chat = lh.ChatRecord.model_validate(
                            remap(
                                chat.model_dump(mode="json", by_alias=True), job_mapping
                            )
                        )
                        chat_jobs = [
                            lh.JobRecord.model_validate(
                                remap(
                                    job.model_dump(mode="json", by_alias=True),
                                    job_mapping,
                                )
                            )
                            for job in chat_jobs
                        ]
            session_map[row.id] = chat.id
            if not replacement and chat.id in by_id:
                chat = merge_chat(chat, by_id[chat.id])
            transferred.append(chat)
            jobs.extend(chat_jobs)
            text = lh_notes.get(row.id) if importing else notes.get(row.id)
            if not importing and replacement and text is None:
                text = lh_notes.get(replacement)
            if text is not None:
                if importing:
                    note_root = Path(
                        await SettingsStore(self.database).read_notes_dir()
                        or self.data_dir / "notes"
                    )
                    path = note_root / f"learnharness-{chat.id}.md"
                else:
                    path = (
                        folder / "core-plugin-data" / "session-notes" / f"{chat.id}.md"
                    )
                    if (
                        replacement
                        and lh_notes.get(chat.id) is not None
                        and not path.exists()
                    ):
                        changes.put(path, lh_notes[chat.id].encode())
                note_paths[chat.id] = plan_note(
                    changes, path, text, importing=importing, warnings=preview.warnings
                )
        notebook_records, _ = read_notebooks(source)
        notebook_map = copy_notebook_ids(notebook_records, mappings)
        if notebook_map:
            for chat in transferred:
                raw = remap(chat.model_dump(mode="json", by_alias=True), notebook_map)
                replacement = lh.ChatRecord.model_validate(raw)
                chat.messages = replacement.messages
                # The tool's routeSlug and file embed the notebook id.
                for message in chat.messages:
                    if isinstance(message, lh.ToolResultMessage) and isinstance(
                        message.details, dict
                    ):
                        for key in ("routeSlug", "file"):
                            value = message.details.get(key)
                            if isinstance(value, str):
                                for old, new in notebook_map.items():
                                    value = value.replace(f"-{old}-v", f"-{new}-v")
                                message.details[key] = value
        plan_notebooks(
            changes,
            source,
            target,
            session_map,
            notebook_map,
            preview.warnings,
            exporting=not importing,
        )
        graph_data = LearnHarnessData(
            nodes=data.nodes,
            chains=data.chains,
            coverage=data.coverage,
            checkpoints=data.checkpoints,
            sources=data.sources,
            organization=data.organization,
            positions=data.positions,
        )
        graph_conversion = convert(graph_data, None)
        lh_ledger = graph_conversion.contents.ledger
        incoming_ledger = lh_ledger if importing else local.ledger
        incoming_ledger = incoming_ledger.model_copy(deep=True)
        for mapping in mappings.values():
            for line in [*incoming_ledger.nodes, *incoming_ledger.chains]:
                for point in line.provenance:
                    point.session_id = mapping.get(point.session_id, point.session_id)
                    point.message_id = mapping.get(point.message_id, point.message_id)
            for row in [*incoming_ledger.coverage, *incoming_ledger.checkpoints]:
                row.session_id = mapping.get(row.session_id, row.session_id)
            incoming_ledger.organization.placements = {
                mapping.get(id, id): place
                for id, place in incoming_ledger.organization.placements.items()
            }
        for original_id, mapping in mappings.items():
            original = next(c for c in incoming if c.id == original_id)
            copied = next(c for c in transferred if c.id == mapping[original_id])
            old_entries = (
                convert(LearnHarnessData(chats=[original]), None)
                .contents.sessions[0]
                .entries
            )
            new_entries = (
                convert(LearnHarnessData(chats=[copied]), None)
                .contents.sessions[0]
                .entries
            )
            old_slots = coverage_of(old_entries, [], original_id).slots
            new_slots = coverage_of(new_entries, [], copied.id).slots
            fingerprints = {old.fp: new.fp for old, new in zip(old_slots, new_slots)}
            for row in incoming_ledger.coverage:
                if row.session_id == copied.id:
                    row.fp = fingerprints.get(row.fp, row.fp)
        if include_graph:
            destination_messages = (
                {
                    item.session.id: {entry.entry_id for entry in item.entries}
                    for item in local.sessions
                }
                if importing
                else {c.id: {m.id for m in c.messages} for c in destination}
            )
            destination_messages.update(
                {c.id: {m.id for m in c.messages} for c in transferred}
            )
            for line in [*incoming_ledger.nodes, *incoming_ledger.chains]:
                line.provenance = [
                    point
                    for point in line.provenance
                    if point.session_id not in destination_messages
                    or point.message_id in destination_messages[point.session_id]
                    or not point.message_id
                ]
            source_fingerprints = {}
            for chat in [*incoming, *transferred]:
                try:
                    source_entries = (
                        convert(LearnHarnessData(chats=[chat]), None)
                        .contents.sessions[0]
                        .entries
                    )
                except ImportRefused, ValueError, OSError:
                    source_entries: list[Entry] = []
                    for message in chat.messages:
                        if isinstance(message, lh.AssistantMessage):
                            source_entries.append(convert_assistant(message))
                        elif isinstance(message, lh.ToolResultMessage):
                            source_entries.append(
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
                source_fingerprints.setdefault(
                    chat.id,
                    {
                        slot.fp: slot.message_id
                        for slot in coverage_of(source_entries, [], chat.id).slots
                    },
                )
            incoming_ledger.coverage = [
                row
                for row in incoming_ledger.coverage
                if row.session_id not in destination_messages
                or source_fingerprints.get(row.session_id, {}).get(row.fp)
                in destination_messages[row.session_id]
            ]
        else:
            placements = {
                id: place
                for id, place in incoming_ledger.organization.placements.items()
                if id in session_map.values()
            }
            needed = {
                place.folder_id
                for place in placements.values()
                if place.folder_id is not None
            }
            parents = {
                folder.id: folder.parent_id
                for folder in incoming_ledger.organization.folders
            }
            for id in list(needed):
                visited = set()
                while id in parents and parents[id] is not None:
                    if id in visited:
                        raise ValueError("Folder hierarchy has a cycle")
                    visited.add(id)
                    id = parents[id]
                    needed.add(id)
            organization = incoming_ledger.organization.model_copy(
                update={
                    "placements": placements,
                    "folders": [
                        folder
                        for folder in incoming_ledger.organization.folders
                        if folder.id in needed
                    ],
                }
            )
            incoming_ledger = GraphLedger(organization=organization)
        merged = merge_graph(local.ledger if importing else lh_ledger, incoming_ledger)
        if importing:
            conversion = convert(LearnHarnessData(chats=transferred, jobs=jobs), None)
            conversion.contents.ledger = merged
            if include_graph:
                conversion.contents.usage.extend(graph_conversion.contents.usage)
            for digest, image in conversion.images.items():
                path = self.data_dir / "images" / f"{digest}.{image.extension}"
                if not path.exists():
                    changes.put(path, image.data)
            for choice in preview.prompts:
                if choice.key in prompts:
                    changes.put(
                        self.data_dir / "prompts" / choice.key, choice.incoming.encode()
                    )
        else:
            conversion = None
            for chat in transferred:
                # Validate exported ids before constructing destination paths.
                validate_ids(chat)
                changes.put(folder / "chats" / f"{chat.id}.json", json_bytes(chat))
            for job in jobs:
                validate_id(job.id)
                path = folder / "jobs" / f"{job.id}.json"
                if not path.exists() or job.chat_id in overwrite:
                    changes.put(path, json_bytes(job))
            if transferred or include_graph:
                for name, encoded in graph_files(
                    merged, data.sources, local.usage
                ).items():
                    if include_graph or name == "graph/source-organization.json":
                        changes.put(folder / name, encoded)
            export_prompts(changes, folder, preview.prompts, prompts)
        return changes, conversion, note_paths, len(transferred)

    async def apply(self, body: ApplyInput) -> TransferResult:
        if body.direction == "import" and body.overwrite:
            raise ValueError("Import never overwrites a session.")
        async with self.lock, AsyncExitStack() as stack:
            preview, local, data, notes, lh_notes, total = await self.prepare(body)
            if body.fingerprint != preview.fingerprint:
                raise StalePreview(
                    "The source or destination changed. Reload the preview."
                )
            rows = {r.id: r for r in preview.sessions}
            if (
                len(set(body.sessions)) != len(body.sessions)
                or set(body.sessions) - rows.keys()
                or set(body.overwrite) - set(body.sessions)
            ):
                raise ValueError("Invalid session selection.")
            if len(set(body.overwrite.values())) != len(body.overwrite) or any(
                target in body.sessions and target != id
                for id, target in body.overwrite.items()
            ):
                raise ValueError("Choose each export destination once.")
            if not body.sessions and not body.prompts and not body.graph:
                raise ValueError("Select sessions, prompts or the knowledge graph.")
            if set(body.prompts) - {p.key for p in preview.prompts}:
                raise ValueError("Invalid prompt selection.")
            targets = {
                rows[id].target_id if body.direction == "import" else id
                for id in body.sessions
            }
            for id in sorted(targets):
                await stack.enter_async_context(self.runtimes.get(id).lock)
                runtime = self.runtimes.get(id)
                if (
                    runtime.turn_in_flight
                    or runtime.compaction is not None
                    or runtime.rewinding
                ):
                    raise StalePreview(
                        "A selected session became busy. Reload the preview."
                    )
            changes, conversion, note_paths, count = await self.build(
                body,
                preview,
                local,
                data,
                notes,
                lh_notes,
                body.sessions,
                body.prompts,
                body.overwrite,
                body.graph,
            )
            if body.prompts:
                for lock in self.prompt_locks:
                    await stack.enter_async_context(lock)
            refreshed, *_ = await self.prepare(body)
            if refreshed.fingerprint != preview.fingerprint:
                raise StalePreview(
                    "The source or destination changed. Reload the preview."
                )
            if body.direction == "export":
                require_stopped(Path(preview.folder))
            backup = changes.backup(self.data_dir / "backups")
            if conversion is not None:
                backup_database(self.data_dir / DATABASE_FILE, backup / DATABASE_FILE)
            try:
                async with self.database.transaction() as connection:
                    if connection.total_changes != total:
                        raise StalePreview("Verstehen changed. Reload the preview.")
                    if conversion is not None:
                        await append_contents(
                            self.database, connection, conversion.contents
                        )
                        await append_note_paths(connection, note_paths)
                        if body.prompts:
                            await set_prompt_switches(
                                self.database,
                                connection,
                                {
                                    choice.key: choice.enabled
                                    for choice in preview.prompts
                                    if choice.key in body.prompts
                                },
                            )
                            for choice in preview.prompts:
                                if choice.key in body.prompts:
                                    await record_prompt(
                                        connection, choice.key, choice.incoming
                                    )
                    changes.apply()
            except BaseException:
                if not self.database.last_tx_committed:
                    changes.restore()
                raise
            if body.direction == "import" and self.on_import is not None:
                self.on_import()
            return TransferResult(
                backup_path=str(backup),
                warnings=list(dict.fromkeys(preview.warnings)),
                sessions=count,
            )


def validate_id(id: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", id):
        raise ValueError(f"Unsupported LearnHarness id: {id}")


def validate_ids(chat: lh.ChatRecord) -> None:
    validate_id(chat.id)
    for message in chat.messages:
        validate_id(message.id)
