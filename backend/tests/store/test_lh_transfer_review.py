import asyncio
import json
import time
from dataclasses import is_dataclass
from pathlib import Path

import pytest
from pydantic import JsonValue

from backend.tests.store.test_lh_transfer import (
    NOW,
    apply,
    chat,
    json_bytes,
    notebook,
    save_chat,
    seed,
    transfer,
)
from verstehen.lh_transfer import records as lh
from verstehen.lh_transfer.backup import FileChanges
from verstehen.lh_transfer.matching import derived_id, match_sessions
from verstehen.lh_transfer.merge import copy_chat
from verstehen.lh_transfer.preparation import validate_selection
from verstehen.lh_transfer.reader import read_folder
from verstehen.lh_transfer.service import ApplyInput, PreviewInput, StalePreview
from verstehen.store.entries import (
    EntriesStore,
    ToolResultEntry,
    UserEntry,
    UserImage,
)
from verstehen.store.graph import (
    GraphNode,
    GraphStore,
    ProvenancePoint,
    SourceCheckpoint,
    SourceFolder,
    SourcePlacement,
)
from verstehen.store.jobs import JobPatch, JobsStore
from verstehen.store.session_notes import SessionNotesState, SessionNotesStore
from verstehen.store.settings import SettingsStore
from verstehen.store.sync_log import record_tombstone
from verstehen.store.transfer import snapshot


def test_overwrite_replaces_only_the_named_target_when_original_id_also_exists(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a", "source")))
            save_chat(folder, chat(("a", "divergent")))
            save_chat(folder, chat(("b",), id="chosen"))
            preserved = (folder / "chats" / "session.json").read_bytes()
            _, result = await apply(
                service,
                folder,
                "export",
                selected=["session"],
                overwrite={"session": "chosen"},
            )
            assert (folder / "chats" / "session.json").read_bytes() == preserved
            assert not (folder / "chats" / "chosen.json").exists()
            copies = [c for c in read_folder(folder).chats if c.id != "session"]
            assert len(copies) == 1
            first_id = copies[0].id
            await apply(service, folder, "export")
            assert {c.id for c in read_folder(folder).chats} == {"session", first_id}
            assert Path(result.backup_path).exists()

    asyncio.run(scenario())


def test_overwrite_is_allowed_beside_the_session_that_moved_to_a_copy(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a", "native")))
            save_chat(folder, chat(("a", "fork")))
            await apply(service, folder, "import")
            exported, _ = await apply(service, folder, "export")
            save_chat(folder, chat(("a", "later-fork")))
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction="export")
            )
            conflict = next(row for row in preview.sessions if row.action == "copy")
            assert conflict.id != "session"
            _, result = await apply(
                service, folder, "export", overwrite={conflict.id: "session"}
            )
            assert (result.overwritten, result.unchanged) == (1, 1)
            moved = next(row for row in exported.sessions if row.id == "session")
            assert {c.id for c in read_folder(folder).chats} == {
                conflict.id,
                moved.target_id,
            }

    asyncio.run(scenario())


def test_overwrite_refuses_the_destination_of_another_selected_session(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a",)))
            await seed(service, chat(("c",), id="other"))
            save_chat(folder, chat(("a",)))
            with pytest.raises(ValueError, match="destination once"):
                await apply(service, folder, "export", overwrite={"other": "session"})

    asyncio.run(scenario())


def test_failed_file_write_is_not_restored_and_other_restorations_are_attempted(
    tmp_path, monkeypatch
):
    import verstehen.lh_transfer.backup as backup

    paths = [tmp_path / f"{i}.md" for i in range(3)]
    changes = FileChanges()
    for path in paths:
        path.write_text("old")
        changes.put(path, b"new")
    directory = changes.backup(tmp_path / "backups")
    original = backup.atomic_write

    def fail_write(path, data):
        if path == paths[2]:
            raise OSError("write failed")
        original(path, data)

    monkeypatch.setattr(backup, "atomic_write", fail_write)
    with pytest.raises(OSError):
        changes.apply()
    assert changes.applied == paths[:2]

    def fail_restore(path, data):
        if path == paths[1]:
            raise OSError("restore failed")
        original(path, data)

    monkeypatch.setattr(backup, "atomic_write", fail_restore)
    with pytest.raises(OSError) as error:
        changes.restore()
    assert paths[0].read_text() == "old"
    assert str(directory) in str(error.value) and str(paths[1]) in str(error.value)
    assert paths[2].read_text() == "old"


def test_unexportable_native_destination_still_uses_its_ordered_entry_ids(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("native",)))
            await EntriesStore(service.database).append(
                "session",
                [
                    UserEntry(
                        entry_id="missing-image",
                        text="",
                        images=[
                            UserImage(
                                sha256="a" * 64, extension="png", width=1, height=1
                            )
                        ],
                    )
                ],
            )
            save_chat(folder, chat(("incoming",)))
            preview, _ = await apply(service, folder, "import")
            assert preview.sessions[0].action == "copy"
            assert [
                e.entry_id for e in await EntriesStore(service.database).list("session")
            ] == ["native", "missing-image"]

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "entity", ["session", "entry", "job", "side_thread", "job_call"]
)
def test_retired_ids_become_unchecked_copies_and_never_reuse_a_retired_copy(
    tmp_path, entity
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            record = chat()
            record.side_chats = [
                lh.SideChatThread(
                    id="thread",
                    anchor=lh.SideChatAnchor(
                        message_id="b",
                        part_id="b-t0",
                        block_index=0,
                        block_text="Anchor",
                    ),
                    open=False,
                    created_at=NOW,
                    messages=[],
                )
            ]
            record.messages.append(
                lh.AssistantMessage(
                    id="call-message",
                    role="assistant",
                    provider="test",
                    model="m",
                    timestamp=1,
                    stop_reason="stop",
                    content=[
                        lh.ToolCallBlock(
                            type="toolCall",
                            id="call",
                            name="research",
                            arguments={"question": "Slope"},
                        )
                    ],
                )
            )
            save_chat(folder, record)
            jobs = folder / "jobs"
            jobs.mkdir()
            job = lh.JobRecord(
                id="job",
                chat_id="session",
                tool_call_id="call",
                kind="research",
                input={"question": "Slope"},
                status="done",
                activity="finished",
                created_at=NOW,
                updated_at=NOW,
                result={"brief": "Slope", "sources": []},
            )
            (jobs / "job.json").write_text(
                job.model_dump_json(by_alias=True, exclude_none=True)
            )
            retired = {
                "session": "session",
                "entry": "a",
                "job": "job",
                "side_thread": "thread",
                "job_call": "session:call",
            }[entity]
            async with service.database.transaction() as connection:
                await record_tombstone(connection, entity=entity, entity_id=retired)
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction="import")
            )
            row = preview.sessions[0]
            assert row.action == "copy" and row.checked is False
            assert row.reason == (
                "You deleted this session in Verstehen"
                if entity == "session"
                else "Includes messages you reverted in Verstehen"
            )
            async with service.database.transaction() as connection:
                await record_tombstone(
                    connection, entity="session", entity_id=row.target_id
                )
            refreshed = await service.preview(
                PreviewInput(folder=str(folder), direction="import")
            )
            assert refreshed.sessions[0].target_id not in ("session", row.target_id)
            await apply(service, folder, "import", selected=["session"])
            saved = (await snapshot(service.database)).sessions
            assert (
                len(saved) == 1
                and saved[0].session.id == refreshed.sessions[0].target_id
            )
            assert all(
                e.entry_id not in ("a", "b", "call-message") for e in saved[0].entries
            )
            assert (
                saved[0].jobs[0].id != "job" and saved[0].jobs[0].tool_call_id != "call"
            )
            assert saved[0].side_threads[0].id != "thread"

    asyncio.run(scenario())


def test_unowned_notebook_session_id_remains_explicit_null_when_an_index_is_extended(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            notebook(folder)
            directory = notebook(
                service.data_dir,
                id="fedcba9876543210",
                session=None,
                fork={"id": "0123456789abcdef", "revision": 1},
            )
            await apply(service, folder, "import")
            records = json.loads((directory / "visualizers.json").read_text())["items"]
            unowned = next(r for r in records if r["id"] == "fedcba9876543210")
            assert "sessionId" in unowned and unowned["sessionId"] is None

    asyncio.run(scenario())


def test_copy_lineage_round_trip_and_mixed_native_ids_extend_without_more_sessions(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a", "fork")))
            save_chat(folder, chat(("a", "other")))
            preview, _ = await apply(service, folder, "export")
            copy_id = preview.sessions[0].target_id
            copied = next(c for c in read_folder(folder).chats if c.id == copy_id)
            for round in range(2):
                copied.messages.append(
                    lh.UserMessage(
                        id=f"lh-{round}",
                        role="user",
                        content="New from LH",
                        timestamp=1,
                    )
                )
                save_chat(folder, copied)
                await apply(service, folder, "import", selected=[copy_id])
                assert len((await snapshot(service.database)).sessions) == 1
                assert (await EntriesStore(service.database).list("session"))[
                    -1
                ].entry_id == f"lh-{round}"
                await EntriesStore(service.database).append(
                    "session",
                    [UserEntry(entry_id=f"v-{round}", text="New from Verstehen")],
                )
                await apply(service, folder, "export")
                assert len(read_folder(folder).chats) == 2
                copied = next(c for c in read_folder(folder).chats if c.id == copy_id)
                assert copied.messages[-1].id == f"v-{round}"

    asyncio.run(scenario())


@pytest.mark.parametrize("direction", ["import", "export"])
def test_running_destination_jobs_make_the_session_unavailable(tmp_path, direction):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a",) if direction == "import" else ("a", "b")))
            save_chat(folder, chat(("a", "b") if direction == "import" else ("a",)))
            if direction == "import":
                await JobsStore(service.database).create(
                    "session", "research", "call", {"question": "Q"}
                )
            else:
                jobs = folder / "jobs"
                jobs.mkdir()
                job = lh.JobRecord(
                    id="job",
                    chat_id="session",
                    tool_call_id="call",
                    kind="research",
                    input={"question": "Q"},
                    status="running",
                    activity="working",
                    created_at=NOW,
                    updated_at=NOW,
                )
                (jobs / "job.json").write_text(
                    job.model_dump_json(by_alias=True, exclude_none=True)
                )
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction=direction)
            )
            assert preview.sessions[0].action == "unavailable"

    asyncio.run(scenario())


def test_note_root_change_invalidates_a_preview_and_overwrite_preserves_conflicting_text(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction="import")
            )
            root = tmp_path / "other-notes"
            root.mkdir()
            await SettingsStore(service.database).set("notes_dir", str(root))
            with pytest.raises(StalePreview):
                await service.apply(
                    ApplyInput(
                        folder=str(folder),
                        direction="import",
                        fingerprint=preview.fingerprint,
                        sessions=["session"],
                        notes=True,
                    )
                )

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "kind,result",
    [
        ("research", {"brief": "B", "sources": []}),
        ("demo", {"title": "Demo", "html": "<div>Demo</div>", "tested": True}),
        ("visual", {"svg": "<svg></svg>"}),
        (
            "pdf",
            {
                "path": "/synthetic/a.pdf",
                "question": "Q",
                "brief": "B",
                "pagesRead": [1],
                "pagesConsulted": [1],
            },
        ),
    ],
)
def test_every_exported_job_marker_can_be_imported_again(tmp_path, kind, result):
    from verstehen.lh_transfer.entries import convert_result
    from verstehen.store.entries import MarkerEntry

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            inputs: dict[str, JsonValue] = {
                "research": {"question": "Q"},
                "demo": {"title": "Demo", "brief": "Brief"},
                "visual": {"brief": "Figure"},
                "pdf": {"path": "/synthetic/a.pdf", "question": "Q"},
            }
            jobs = JobsStore(service.database)
            job = await jobs.create("session", kind, "call", inputs[kind])
            native_result = convert_result(kind, result, "synthetic result")
            await jobs.update(
                job.id,
                JobPatch(status="done", activity="finished", result=native_result),
            )
            await EntriesStore(service.database).append(
                "session",
                [
                    MarkerEntry(
                        entry_id="delivery",
                        marker_type="subagent-steer",
                        content="Done",
                        details={
                            "job_id": job.id,
                            "tool_call_id": "call",
                            "kind": kind,
                            "result": native_result,
                        },
                    )
                ],
            )
            await apply(service, folder, "export")
            exported = read_folder(folder)
            marker = exported.chats[0].messages[-1]
            assert isinstance(marker, lh.MarkerMessage) and isinstance(
                marker.details, dict
            )
            assert exported.jobs[0].result == marker.details["result"]
            preview, _ = await apply(service, folder, "import")
            assert all(row.action != "unavailable" for row in preview.sessions)
            assert len(await jobs.list("session")) == 1

    asyncio.run(scenario())


def test_lh_nested_prompt_switches_round_trip_and_only_shipped_keys_are_offered(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            source = folder / "prompts" / "teacher"
            source.mkdir(parents=True)
            (source / "20-teaching.md").write_text("Selected prompt")
            (source / "99-not-shipped.md").write_text("Unshipped")
            (folder / "settings.json").write_text(
                json.dumps(
                    {
                        "version": 2,
                        "agent": {
                            "prompts": {"teacher/20-teaching.md": True},
                            "tools": {"research": False},
                        },
                        "appearance": {"theme": "light"},
                    }
                )
            )
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction="import")
            )
            assert [p.key for p in preview.prompts] == ["teacher/20-teaching.md"]
            assert preview.prompts[0].enabled is True
            await apply(service, folder, "import", prompts=["teacher/20-teaching.md"])
            switches = await SettingsStore(service.database).get("agent.prompts")
            assert (
                isinstance(switches, dict)
                and switches["teacher/20-teaching.md"] is True
            )
            output = tmp_path / "output"
            output.mkdir()
            (output / "settings.json").write_text(
                json.dumps(
                    {
                        "version": 2,
                        "agent": {"tools": {"read": False}},
                        "appearance": {"theme": "light"},
                    }
                )
            )
            await apply(service, output, "export", prompts=["teacher/20-teaching.md"])
            saved = json.loads((output / "settings.json").read_text())
            assert saved["agent"]["prompts"]["teacher/20-teaching.md"] is True
            assert saved["version"] == 2 and saved["agent"]["tools"] == {"read": False}
            assert saved["appearance"] == {"theme": "light"}
            assert "agent.prompts" not in saved

    asyncio.run(scenario())


def test_plain_labels_and_unchanged_results_do_not_count_as_transferred(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            await apply(service, folder, "import")
            preview, result = await apply(service, folder, "import")
            assert getattr(preview.sessions[0], "label", None) == "Up to date"
            assert result.sessions == 0
            assert getattr(result, "unchanged", None) == 1
            assert all(
                getattr(result, name, None) == 0
                for name in ("added", "extended", "copied", "overwritten")
            )

    asyncio.run(scenario())


def test_prepare_is_typed_and_file_reading_keeps_the_event_loop_responsive(
    tmp_path, monkeypatch
):
    import verstehen.lh_transfer.reader as reader
    import verstehen.lh_transfer.service as module

    original = reader.read_folder

    def slow(*args, **kwargs):
        time.sleep(0.15)
        return original(*args, **kwargs)

    monkeypatch.setattr(reader, "read_folder", slow)
    if hasattr(module, "read_folder"):
        monkeypatch.setattr(module, "read_folder", slow)

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            beats = 0
            task = asyncio.create_task(
                service.prepare(PreviewInput(folder=str(folder), direction="import"))
            )
            while not task.done():
                beats += 1
                await asyncio.sleep(0.01)
            prepared = await task
            assert beats >= 3
            assert is_dataclass(prepared)

    asyncio.run(scenario())


def test_restore_attempts_every_mutated_file_and_reports_the_backup(
    tmp_path, monkeypatch
):
    import verstehen.lh_transfer.backup as module

    files = [tmp_path / "one", tmp_path / "two"]
    changes = FileChanges()
    for path in files:
        path.write_text("old")
        changes.put(path, b"new")
    backup = changes.backup(tmp_path / "backups")
    changes.apply()
    original = module.atomic_write

    def fail(path, data):
        if path == files[1]:
            raise OSError("refused restoration")
        original(path, data)

    monkeypatch.setattr(module, "atomic_write", fail)
    with pytest.raises(OSError) as error:
        changes.restore()
    assert files[0].read_text() == "old"
    assert str(backup) in str(error.value) and str(files[1]) in str(error.value)


def test_overwrite_compares_with_the_named_sessions_note_and_keeps_conflicting_text(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            save_chat(folder, chat(("old",), id="chosen"))
            local = service.data_dir / "notes" / "local.md"
            local.parent.mkdir()
            local.write_text("Incoming text")
            await SessionNotesStore(service.database).save(
                "session", SessionNotesState(paths=[str(local)], active_path=str(local))
            )
            notes = folder / "core-plugin-data" / "session-notes"
            notes.mkdir(parents=True)
            (notes / "chosen.md").write_text("Saved LearnHarness note")
            preview, result = await apply(
                service,
                folder,
                "export",
                selected=["session"],
                overwrite={"session": "chosen"},
                notes=True,
            )
            exported = [c for c in read_folder(folder).chats if c.id != "chosen"]
            assert (
                notes / f"{exported[0].id}.md"
            ).read_text() == "Saved LearnHarness note"
            assert any(
                "note" in warning.lower() and "kept" in warning.lower()
                for warning in result.warnings
            )

    asyncio.run(scenario())


def test_deleted_session_and_reverted_children_reimport_as_fresh_ids_on_a_paired_peer(
    tmp_path,
):
    from backend.tests.sync.test_sync import two_backends
    from verstehen.store.sessions import SessionsStore

    async def scenario():
        async with two_backends(tmp_path) as (server, laptop, token):
            await laptop.state.sync_service.configure("http://server.local", token)
            service = laptop.state.lh_transfer_service
            folder = tmp_path / "lh"
            folder.mkdir()
            save_chat(folder, chat())
            await apply(service, folder, "import")
            await laptop.state.sync_service.sync_now()
            await SessionsStore(laptop.state.database).delete("session")
            await laptop.state.sync_service.sync_now()
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction="import")
            )
            assert (
                preview.sessions[0].action == "copy"
                and preview.sessions[0].checked is False
            )
            await apply(service, folder, "import", selected=["session"])
            await laptop.state.sync_service.sync_now()
            sessions = (await snapshot(server.state.database)).sessions
            assert len(sessions) == 1 and sessions[0].session.id != "session"
            assert len(sessions[0].entries) == 2
            assert all(
                entry.entry_id not in ("a", "b") for entry in sessions[0].entries
            )

    asyncio.run(scenario())


def test_a_native_demo_marker_without_legacy_tested_metadata_exports_a_valid_result(
    tmp_path,
):
    from verstehen.store.entries import MarkerEntry

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            await EntriesStore(service.database).append(
                "session",
                [
                    MarkerEntry(
                        entry_id="demo-delivery",
                        marker_type="subagent-steer",
                        content="Demo done",
                        details={
                            "job_id": "job",
                            "tool_call_id": "call",
                            "kind": "demo",
                            "result": {"title": "Demo", "html": "<div>Demo</div>"},
                        },
                    )
                ],
            )
            await apply(service, folder, "export")
            saved = read_folder(folder).chats[0].messages[-1]
            assert isinstance(saved, lh.MarkerMessage) and isinstance(
                saved.details, dict
            )
            assert (
                isinstance(saved.details["result"], dict)
                and saved.details["result"]["tested"] is True
            )
            preview, _ = await apply(service, folder, "import")
            assert preview.sessions[0].action == "up-to-date"

    asyncio.run(scenario())


def test_reverted_jobs_threads_calls_and_deleted_folders_get_fresh_ids_on_the_peer(
    tmp_path,
):
    from backend.tests.sync.test_sync import two_backends
    from verstehen.store.rewinds import RewindsStore

    async def scenario():
        async with two_backends(tmp_path) as (server, laptop, token):
            await laptop.state.sync_service.configure("http://server.local", token)
            service = laptop.state.lh_transfer_service
            folder = tmp_path / "lh"
            folder.mkdir()
            record = chat()
            record.messages.append(
                lh.AssistantMessage(
                    id="call-message",
                    role="assistant",
                    provider="test",
                    model="m",
                    timestamp=1,
                    stop_reason="stop",
                    content=[
                        lh.ToolCallBlock(
                            type="toolCall",
                            id="call",
                            name="research",
                            arguments={"question": "Slope"},
                        )
                    ],
                )
            )
            record.side_chats = [
                lh.SideChatThread(
                    id="thread",
                    anchor=lh.SideChatAnchor(
                        message_id="b",
                        part_id="b-t0",
                        block_index=0,
                        block_text="Anchor",
                    ),
                    open=False,
                    created_at=NOW,
                    messages=[
                        lh.SideChatMessage(
                            id="side", role="assistant", text="Answer", at=NOW
                        )
                    ],
                )
            ]
            save_chat(folder, record)
            jobs = folder / "jobs"
            jobs.mkdir()
            job = lh.JobRecord(
                id="job",
                chat_id="session",
                tool_call_id="call",
                kind="research",
                input={"question": "Slope"},
                status="done",
                activity="finished",
                created_at=NOW,
                updated_at=NOW,
                result={"brief": "Slope", "sources": []},
            )
            (jobs / "job.json").write_text(
                job.model_dump_json(by_alias=True, exclude_none=True)
            )
            graph = folder / "graph"
            graph.mkdir()
            (graph / "source-organization.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "folders": [
                            {
                                "id": "retired-folder",
                                "name": "Course",
                                "parentId": None,
                                "createdAt": NOW,
                            }
                        ],
                        "placements": {"session": {"folderId": "retired-folder"}},
                    }
                )
            )
            await apply(service, folder, "import")
            await laptop.state.sync_service.sync_now()
            entries = await EntriesStore(laptop.state.database).list("session")
            rewinds = RewindsStore(laptop.state.database)
            removed = await rewinds.removal_of("session", entries, entries[1:])
            assert (
                removed.jobs == ["job"]
                and removed.side_threads == ["thread"]
                and removed.job_calls == ["call"]
            )
            await rewinds.apply("rewind", "session", removed)
            async with GraphStore(laptop.state.database).transaction() as ledger:
                ledger.organization.folders = []
                ledger.organization.placements = {}
            await laptop.state.sync_service.sync_now()
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction="import")
            )
            row = preview.sessions[0]
            assert row.action == "copy" and row.checked is False
            await apply(service, folder, "import", selected=["session"])
            await laptop.state.sync_service.sync_now()
            saved = (await snapshot(server.state.database)).sessions
            restored = next(
                session for session in saved if session.session.id == row.target_id
            )
            assert len(saved) == 2 and len(restored.entries) == 3
            assert (
                restored.jobs[0].id != "job" and restored.jobs[0].tool_call_id != "call"
            )
            assert (
                restored.side_threads[0].id != "thread"
                and restored.side_threads[0].messages[0].id != "side"
            )
            peer_graph = await GraphStore(server.state.database).read()
            assert len(peer_graph.organization.folders) == 1
            assert peer_graph.organization.folders[0].id != "retired-folder"
            assert (
                peer_graph.organization.placements[row.target_id].folder_id
                == peer_graph.organization.folders[0].id
            )

    asyncio.run(scenario())


def test_a_job_started_after_preparation_is_rechecked_before_writing(
    tmp_path, monkeypatch
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a",)))
            save_chat(folder, chat(("a", "b")))
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction="import")
            )
            original = service.build

            async def build(prepared, body):
                writes = await original(prepared, body)
                await JobsStore(service.database).create(
                    "session", "research", "started-late", {"question": "Q"}
                )
                return writes

            monkeypatch.setattr(service, "build", build)
            with pytest.raises(
                (StalePreview, ValueError), match="changed|running|busy"
            ):
                await service.apply(
                    ApplyInput(
                        folder=str(folder),
                        direction="import",
                        fingerprint=preview.fingerprint,
                        sessions=["session"],
                    )
                )
            assert [
                entry.entry_id
                for entry in await EntriesStore(service.database).list("session")
            ] == ["a"]

    asyncio.run(scenario())


def test_a_note_candidate_added_after_preview_is_not_overwritten(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            directory = folder / "core-plugin-data" / "session-notes"
            directory.mkdir(parents=True)
            (directory / "session.md").write_text("Incoming")
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction="import")
            )
            target = service.data_dir / "notes" / "learnharness-session.md"
            target.parent.mkdir()
            target.write_text("Created meanwhile")
            with pytest.raises(StalePreview):
                await service.apply(
                    ApplyInput(
                        folder=str(folder),
                        direction="import",
                        fingerprint=preview.fingerprint,
                        sessions=["session"],
                        notes=True,
                    )
                )
            assert target.read_text() == "Created meanwhile"
            assert not (await snapshot(service.database)).sessions

    asyncio.run(scenario())


def test_native_snapshot_decoding_runs_off_the_main_event_loop(tmp_path, monkeypatch):
    import verstehen.lh_transfer.service as module
    import verstehen.store.transfer as store

    original = store.snapshot

    async def slow(database):
        time.sleep(0.15)
        return await original(database)

    monkeypatch.setattr(store, "snapshot", slow)
    if hasattr(module, "snapshot"):
        monkeypatch.setattr(module, "snapshot", slow)

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            beats = 0
            task = asyncio.create_task(
                service.preview(PreviewInput(folder=str(folder), direction="import"))
            )
            while not task.done():
                beats += 1
                await asyncio.sleep(0.01)
            await task
            assert beats >= 3

    asyncio.run(scenario())


def lh_job(id: str, owner: str, call: str) -> lh.JobRecord:
    return lh.JobRecord(
        id=id,
        chat_id=owner,
        tool_call_id=call,
        kind="research",
        input={"question": "Q"},
        status="done",
        activity="finished",
        created_at=NOW,
        updated_at=NOW,
        result={"brief": "B", "sources": []},
    )


def save_job(folder: Path, job: lh.JobRecord) -> Path:
    path = folder / "jobs" / f"{job.id}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(json_bytes(job))
    return path


def save_plugin_job(folder: Path, owner: str) -> Path:
    path = save_job(folder, lh_job("plugin-job", owner, "plugin-call"))
    raw = json.loads(path.read_text())
    path.write_text(json.dumps({**raw, "kind": "lh-plugin", "status": "running"}))
    return path


def copy_of(record: lh.ChatRecord, point: str) -> lh.ChatRecord:
    """The copy a transfer makes of `record` when it diverges at `point`."""
    return copy_chat(record, derived_id(record.id, point), "Copy", [])[0]


async def preview_of(service, folder, direction):
    return await service.preview(PreviewInput(folder=str(folder), direction=direction))


@pytest.mark.parametrize("original", ["present", "deleted"])
def test_export_never_writes_over_its_copy_that_learnharness_now_holds_unreadable(
    tmp_path, original
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a", "fork")))
            save_chat(folder, chat(("a", "original")))
            first, _ = await apply(service, folder, "export")
            path = folder / "chats" / f"{first.sessions[0].target_id}.json"
            copied = next(c for c in read_folder(folder).chats if c.id != "session")
            copied.messages.append(
                lh.UserMessage(id="lh-only", role="user", content="LH", timestamp=1)
            )
            save_chat(folder, copied)
            job = save_plugin_job(folder, copied.id)
            if original == "deleted":
                (folder / "chats" / "session.json").unlink()
            before = path.read_bytes(), job.read_bytes()
            files = set((folder / "chats").iterdir())
            preview, _ = await apply(service, folder, "export")
            row = preview.sessions[0]
            assert row.action == "unavailable" and "plugin-job" in (row.reason or "")
            assert (path.read_bytes(), job.read_bytes()) == before
            assert set((folder / "chats").iterdir()) == files

    asyncio.run(scenario())


def test_overwrite_never_writes_over_an_unreadable_chat(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a", "source")))
            save_chat(folder, chat(("a", "divergent")))
            save_chat(folder, chat(("b",), id="chosen"))
            taken = derived_id("session", "overwrite:chosen")
            broken = folder / "chats" / f"{taken}.json"
            broken.write_text("not a chat")
            await apply(
                service,
                folder,
                "export",
                selected=["session"],
                overwrite={"session": "chosen"},
            )
            assert broken.read_text() == "not a chat"
            written = [c.id for c in read_folder(folder, partial=True).chats]
            assert sorted(written) == sorted(
                ["session", derived_id(taken, "next-copy")]
            )

    asyncio.run(scenario())


def test_the_write_step_never_replaces_a_chat_file_it_did_not_plan_to(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            prepared = await service.prepare(
                PreviewInput(folder=str(folder), direction="export")
            )
            save_chat(folder, chat(("unplanned",)))
            body = ApplyInput(
                folder=str(folder),
                direction="export",
                fingerprint=prepared.preview.fingerprint,
                sessions=["session"],
            )
            with pytest.raises(ValueError, match="would replace"):
                await service.build(prepared, body)

    asyncio.run(scenario())


def test_export_copies_a_session_whose_job_id_another_learnharness_chat_uses(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            job = await JobsStore(service.database).create(
                "session", "research", "call", {"question": "Q"}
            )
            await JobsStore(service.database).update(
                job.id, JobPatch(status="error", activity="stopped", error="stopped")
            )
            save_chat(folder, chat(("x",), id="other", title="Other"))
            existing = save_job(folder, lh_job(job.id, "other", "other-call"))
            before = existing.read_bytes()
            preview, _ = await apply(service, folder, "export")
            row = preview.sessions[0]
            assert row.action == "copy" and row.target_id != "session"
            assert existing.read_bytes() == before
            exported = [j for j in read_folder(folder).jobs if j.chat_id != "other"]
            assert [j.chat_id for j in exported] == [row.target_id]
            again, _ = await apply(service, folder, "export")
            assert again.sessions[0].action == "up-to-date"

    asyncio.run(scenario())


def test_import_copies_a_session_whose_job_id_another_verstehen_session_uses(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("x",), id="other", title="Other"))
            jobs = JobsStore(service.database)
            job = await jobs.create(
                "other", "research", "other-call", {"question": "Q"}
            )
            await jobs.update(
                job.id, JobPatch(status="error", activity="stopped", error="stopped")
            )
            save_chat(folder, chat())
            save_job(folder, lh_job(job.id, "session", "call"))
            preview, _ = await apply(service, folder, "import")
            row = preview.sessions[0]
            assert row.action == "copy"
            assert [j.tool_call_id for j in await jobs.list(row.target_id)] == [
                derived_id(row.target_id, "call")
            ]

    asyncio.run(scenario())


async def histories(service, folder, direction) -> dict[str, list[str]]:
    if direction == "import":
        return {
            item.session.id: [entry.entry_id for entry in item.entries]
            for item in (await snapshot(service.database)).sessions
        }
    return {c.id: [m.id for m in c.messages] for c in read_folder(folder).chats}


async def original_and_fork(service, folder, direction, original, prefix=("a",)):
    """Both sources share `prefix`, which the destination's `session` holds."""
    sources = [chat(original), copy_of(chat(("a", "c")), "c")]
    for record in sources:
        if direction == "import":
            save_chat(folder, record)
        else:
            await seed(service, record)
    if direction == "import":
        await seed(service, chat(prefix))
    else:
        save_chat(folder, chat(prefix))
    return sources[1].id


@pytest.mark.parametrize("direction", ["import", "export"])
@pytest.mark.parametrize("original", [("a", "b"), ("a",)])
def test_an_original_and_its_fork_never_write_the_same_destination(
    tmp_path, direction, original
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            fork = await original_and_fork(service, folder, direction, original)
            preview, _ = await apply(service, folder, direction)
            rows = {row.id: row for row in preview.sessions}
            expected = "extend" if len(original) == 2 else "up-to-date"
            assert rows["session"].action == expected
            assert rows[fork].action == "copy"
            saved = await histories(service, folder, direction)
            assert saved["session"] == list(original)
            assert len(saved[rows[fork].target_id]) == 2 and len(saved) == 2
            other = "export" if direction == "import" else "import"
            for way in (other, direction, other, direction):
                await apply(service, folder, way)
                assert len((await snapshot(service.database)).sessions) == 2
                assert len(read_folder(folder).chats) == 2

    asyncio.run(scenario())


@pytest.mark.parametrize("direction", ["import", "export"])
def test_the_losing_fork_stays_a_copy_when_the_winning_row_is_unticked(
    tmp_path, direction
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            fork = await original_and_fork(service, folder, direction, ("a", "b"))
            await apply(service, folder, direction, selected=[fork])
            saved = await histories(service, folder, direction)
            assert saved["session"] == ["a"] and len(saved) == 2

    asyncio.run(scenario())


def test_which_source_extends_does_not_depend_on_listing_order():
    original = chat(("a", "b"))
    fork = copy_of(chat(("a", "c", "d")), "c")
    for incoming in ([original, fork], [fork, original]):
        rows = match_sessions(incoming, [chat(("a",))], "Verstehen")
        assert {row.id: row.action for row in rows} == {
            "session": "extend",
            fork.id: "copy",
        }


def test_identical_sources_share_an_up_to_date_destination_without_writing_it(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a",)))
            await seed(service, copy_of(chat(("a",)), "empty"))
            save_chat(folder, chat(("a",)))
            preview, result = await apply(service, folder, "export")
            assert [row.action for row in preview.sessions] == ["up-to-date"] * 2
            assert result.unchanged == 2 and len(read_folder(folder).chats) == 1

    asyncio.run(scenario())


def test_two_selected_rows_writing_one_target_are_refused(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            await seed(service, chat(("p",), id="other", title="Other"))
            prepared = await service.prepare(
                PreviewInput(folder=str(folder), direction="export")
            )
            for row in prepared.preview.sessions:
                row.target_id = "session"
            body = ApplyInput(
                folder=str(folder),
                direction="export",
                fingerprint=prepared.preview.fingerprint,
                sessions=["session", "other"],
            )
            with pytest.raises(ValueError, match="same destination"):
                validate_selection(prepared, body)

    asyncio.run(scenario())


async def organize(service, folders: dict[str, str], placements: dict[str, str]):
    async with GraphStore(service.database).transaction() as ledger:
        ledger.organization.folders = [
            SourceFolder(id=id, name=name, parent_id=None, created_at=NOW)
            for id, name in folders.items()
        ]
        ledger.organization.placements = {
            sid: SourcePlacement(folder_id=id) for sid, id in placements.items()
        }


def lh_organize(folder: Path, folders: dict[str, str], placements: dict[str, str]):
    graph = folder / "graph"
    graph.mkdir(exist_ok=True)
    (graph / "source-organization.json").write_text(
        json.dumps(
            {
                "version": 1,
                "folders": [
                    {"id": id, "name": name, "parentId": None, "createdAt": NOW}
                    for id, name in folders.items()
                ],
                "placements": {sid: {"folderId": id} for sid, id in placements.items()},
            }
        )
    )


def lh_folder_of(folder: Path, sid: str) -> str | None:
    organization = read_folder(folder).organization
    assert organization is not None
    place = organization.placements.get(sid)
    names = {f.id: f.name for f in organization.folders}
    return None if place is None or place.folder_id is None else names[place.folder_id]


@pytest.mark.parametrize("graph", [True, False])
def test_each_provenance_checkpoint_and_folder_is_remapped_once(tmp_path, graph):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a", "b")))
            fork = copy_of(chat(("a", "c", "d")), "c")
            await seed(service, fork)
            save_chat(folder, chat(("a", "c")))
            await organize(
                service,
                {"one": "Fork", "two": "Original"},
                {fork.id: "one", "session": "two"},
            )
            async with GraphStore(service.database).transaction() as ledger:
                ledger.nodes = [
                    GraphNode(
                        id="n",
                        name="N",
                        statement="S",
                        provenance=[
                            ProvenancePoint(
                                session_id=fork.id, message_id=fork.messages[-1].id
                            ),
                            ProvenancePoint(session_id="session", message_id="b"),
                        ],
                    )
                ]
                ledger.checkpoints = [
                    SourceCheckpoint(session_id=fork.id, count=3, folded_at=NOW)
                ]
            preview, _ = await apply(
                service,
                folder,
                "export",
                selected=[fork.id, "session"],
                graph=graph,
            )
            rows = {row.id: row for row in preview.sessions}
            assert rows[fork.id].target_id == "session"
            copy = rows["session"].target_id
            assert lh_folder_of(folder, "session") == "Fork"
            assert lh_folder_of(folder, copy) == "Original"
            if graph:
                saved = read_folder(folder)
                assert {
                    (p.chat_id, p.message_id) for p in saved.nodes[0].provenance
                } == {
                    ("session", fork.messages[-1].id),
                    (copy, derived_id(copy, "b")),
                }
                assert [line.chat_id for line in saved.checkpoints] == ["session"]

    asyncio.run(scenario())


@pytest.mark.parametrize("graph", [True, False])
@pytest.mark.parametrize("target", ["session", "chosen"])
@pytest.mark.parametrize("placed", [True, False])
def test_overwrite_keeps_the_replaced_folder_unless_verstehen_places_the_session(
    tmp_path, graph, target, placed
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a", "native")))
            save_chat(folder, chat(("a", "remote"), id=target))
            lh_organize(folder, {"old": "Old"}, {target: "old"})
            if placed:
                await organize(service, {"mine": "Mine"}, {"session": "mine"})
            await apply(
                service,
                folder,
                "export",
                selected=["session"],
                overwrite={"session": target},
                graph=graph,
            )
            assert lh_folder_of(folder, "session") == ("Mine" if placed else "Old")

    asyncio.run(scenario())


async def share_job(service, session_id: str, job_id: str, call: str) -> None:
    """Link one job execution to a second session, as a sync conflict copy does."""
    async with service.database.transaction() as connection:
        await connection.execute(
            "INSERT INTO session_jobs (id,session_id,job_id,tool_call_id) VALUES (?,?,?,?)",
            (f"{session_id}:{job_id}", session_id, job_id, call),
        )


@pytest.mark.parametrize("destination", ["same id", "copy", "deleted copy"])
def test_export_reuses_the_job_file_after_the_execution_becomes_shared(
    tmp_path, destination
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a", "native")))
            jobs = JobsStore(service.database)
            job = await jobs.create("session", "research", "call", {"question": "Q"})
            await jobs.update(
                job.id,
                JobPatch(
                    status="done",
                    activity="finished",
                    result={"brief": "B", "sources": []},
                ),
            )
            if destination != "same id":
                save_chat(folder, chat(("a", "original")))
            first, _ = await apply(service, folder, "export")
            target = first.sessions[0].target_id
            [exported] = read_folder(folder).jobs
            if destination == "deleted copy":
                (folder / "chats" / f"{target}.json").unlink()
            await seed(service, chat(("s",), id="fork", title="Fork"))
            await share_job(service, "fork", job.id, "call")
            await EntriesStore(service.database).append(
                "session",
                [
                    ToolResultEntry(
                        entry_id="delivered",
                        tool_call_id="call",
                        tool_name="research",
                        text="B",
                        details={"job_id": job.id},
                    )
                ],
            )
            await apply(service, folder, "export", selected=["session"])
            saved = read_folder(folder)
            assert [(j.id, j.tool_call_id) for j in saved.jobs] == [
                (exported.id, exported.tool_call_id)
            ]
            record = next(c for c in saved.chats if c.id == target)
            delivered = record.messages[-1]
            assert isinstance(delivered, lh.ToolResultMessage)
            assert delivered.details == {"jobId": exported.id}
        (tmp_path / "fresh").mkdir()
        async with transfer(tmp_path / "fresh") as (other, _):
            await apply(other, folder, "import")
            assert [j.id for j in await JobsStore(other.database).list(target)] == [
                exported.id
            ]

    asyncio.run(scenario())


def write_notebooks(root: Path, *notebooks: tuple[str, str, list[str]]) -> None:
    """Save (id, session id, code of each revision) as one plugin index."""
    directory = root / "plugins" / "marimo-visualizer" / "data"
    (directory / "notebooks").mkdir(parents=True, exist_ok=True)
    items = []
    for id, session, revisions in notebooks:
        for number, code in enumerate(revisions, 1):
            (directory / "notebooks" / f"demo-{id}-v{number}.py").write_text(code)
        route = f"demo-{id}-v{len(revisions)}"
        items.append(
            {
                "id": id,
                "revision": len(revisions),
                "slug": "demo",
                "title": "Demo",
                "summary": "Summary",
                "sessionId": session,
                "packages": [],
                "file": f"{route}.py",
                "routeSlug": route,
                "createdAt": NOW,
                "updatedAt": NOW,
            }
        )
    (directory / "visualizers.json").write_text(
        json.dumps({"version": 1, "items": items})
    )


def notebooks_of(root: Path) -> dict[str, tuple[str, int]]:
    index = root / "plugins" / "marimo-visualizer" / "data" / "visualizers.json"
    if not index.exists():
        return {}
    return {
        item["id"]: (item["sessionId"], item["revision"])
        for item in json.loads(index.read_text())["items"]
    }


def notebook_code(root: Path, id: str, revision: int) -> str:
    directory = root / "plugins" / "marimo-visualizer" / "data" / "notebooks"
    return (directory / f"demo-{id}-v{revision}.py").read_text()


def differences(warnings: list[str]) -> list[str]:
    return [warning for warning in warnings if "differ" in warning]


def lh_note(folder: Path, sid: str) -> Path:
    return folder / "core-plugin-data" / "session-notes" / f"{sid}.md"


async def identical_pair(service, folder, direction, notes: dict[str, str]):
    """A `session` and its identical fork as sources; the destination holds `session`."""
    sources = [chat(("a",)), copy_of(chat(("a",)), "empty")]
    fork = sources[1].id
    manifest = folder / "plugins" / "marimo-visualizer" / "dist" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{}")
    for record in sources:
        if direction == "import":
            save_chat(folder, record)
        else:
            await seed(service, record)
    if direction == "import":
        await seed(service, chat(("a",)))
    else:
        save_chat(folder, chat(("a",)))
    for name, text in notes.items():
        sid = fork if name == "fork" else "session"
        if direction == "import":
            path = lh_note(folder, sid)
        else:
            path = service.data_dir / "notes" / f"{name}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        if direction == "export":
            await SessionNotesStore(service.database).save(
                sid, SessionNotesState(paths=[str(path)], active_path=str(path))
            )
    return fork


async def destination_notes(service, folder, direction) -> list[str]:
    if direction == "export":
        path = lh_note(folder, "session")
        return [path.read_text()] if path.exists() else []
    state = await SessionNotesStore(service.database).get("session")
    return [Path(path).read_text() for path in state.paths]


def files_under(*roots: Path) -> dict[Path, bytes]:
    return {
        path: path.read_bytes()
        for root in roots
        for path in root.rglob("*")
        if path.is_file()
        and "backups" not in path.parts
        and not path.name.startswith("verstehen.db")
    }


@pytest.mark.parametrize("direction", ["import", "export"])
@pytest.mark.parametrize("selection", ["both", "fork only"])
def test_a_sharing_session_still_brings_its_note_and_notebooks(
    tmp_path, direction, selection
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            fork = await identical_pair(service, folder, direction, {"fork": "Mine"})
            source = folder if direction == "import" else service.data_dir
            destination = service.data_dir if direction == "import" else folder
            write_notebooks(source, ("fedcba9876543210", fork, ["code"]))
            selected = None if selection == "both" else [fork]
            preview, result = await apply(
                service, folder, direction, selected=selected, notes=True
            )
            assert [r.target_id for r in preview.sessions] == ["session", "session"]
            assert not differences(preview.note_warnings) and result.sessions == 0
            assert await destination_notes(service, folder, direction) == ["Mine"]
            assert notebooks_of(destination) == {"fedcba9876543210": ("session", 1)}
            saved = await histories(service, folder, direction)
            assert saved == {"session": ["a"]}
            before = files_under(folder, service.data_dir)
            again, _ = await apply(
                service, folder, direction, selected=selected, notes=True
            )
            assert not differences(again.note_warnings)
            assert files_under(folder, service.data_dir) == before
            assert await destination_notes(service, folder, direction) == ["Mine"]

    asyncio.run(scenario())


@pytest.mark.parametrize("direction", ["import", "export"])
def test_a_sharing_note_that_differs_keeps_the_destination_and_warns(
    tmp_path, direction
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await identical_pair(
                service, folder, direction, {"writer": "Writer", "fork": "Fork"}
            )
            preview, result = await apply(service, folder, direction, notes=True)
            for warnings in (preview.note_warnings, result.warnings):
                assert any("Copy: destination note differs" in w for w in warnings)
            expected = ["Writer", "Fork"] if direction == "import" else ["Writer"]
            assert await destination_notes(service, folder, direction) == expected
            if direction == "import":
                state = await SessionNotesStore(service.database).get("session")
                assert Path(state.active_path or "").read_text() == "Writer"
            before = files_under(folder, service.data_dir)
            await apply(service, folder, direction, notes=True)
            assert files_under(folder, service.data_dir) == before
            assert await destination_notes(service, folder, direction) == expected

    asyncio.run(scenario())


@pytest.mark.parametrize("direction", ["import", "export"])
def test_a_sharing_notebook_revision_never_replaces_the_writers(tmp_path, direction):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            fork = await identical_pair(service, folder, direction, {})
            source = folder if direction == "import" else service.data_dir
            destination = service.data_dir if direction == "import" else folder
            own = "0123456789abcdef"
            copied = derived_id(fork, own)[:16]
            write_notebooks(destination, (own, "session", ["one"]))
            write_notebooks(
                source,
                (own, "session", ["one", "writer"]),
                (copied, fork, ["one", "fork"]),
            )
            preview, result = await apply(service, folder, direction)
            for warnings in (preview.warnings, result.warnings):
                assert any("notebook revisions differ" in w for w in warnings)
            assert notebooks_of(destination) == {own: ("session", 2)}
            assert notebook_code(destination, own, 2) == "writer"

    asyncio.run(scenario())


def test_a_sharing_notebook_added_beside_the_writers_stays_quiet_when_repeated(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            fork = await identical_pair(service, folder, "export", {})
            own = "0123456789abcdef"
            copied = derived_id(fork, own)[:16]
            write_notebooks(
                service.data_dir,
                (own, "session", ["writer"]),
                (copied, fork, ["fork"]),
            )
            await apply(service, folder, "export")
            assert notebooks_of(folder) == {
                own: ("session", 1),
                copied: ("session", 1),
            }
            before = files_under(folder)
            again, _ = await apply(service, folder, "export")
            assert not differences(again.warnings) and files_under(folder) == before

    asyncio.run(scenario())


def test_a_shared_notebook_returning_updated_stays_with_its_own_session(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            fork = await identical_pair(service, folder, "export", {})
            id = "fedcba9876543210"
            write_notebooks(service.data_dir, (id, fork, ["one"]))
            await apply(service, folder, "export")
            write_notebooks(folder, (id, "session", ["one", "two"]))
            await apply(service, folder, "import")
            assert notebooks_of(service.data_dir) == {id: (fork, 2)}
            assert notebook_code(service.data_dir, id, 2) == "two"

    asyncio.run(scenario())


def lh_checkpoints(folder: Path, *sids: str) -> None:
    (folder / "graph").mkdir(exist_ok=True)
    (folder / "graph" / "sessions.jsonl").write_text(
        "".join(json.dumps({"chatId": sid, "foldedAt": NOW}) + "\n" for sid in sids)
    )


async def folder_and_checkpoints(service, folder, direction):
    """The destination folder of `session` and every destination checkpoint."""
    if direction == "export":
        checkpoints = [line.chat_id for line in read_folder(folder).checkpoints]
        return lh_folder_of(folder, "session"), checkpoints
    ledger = await GraphStore(service.database).read()
    names = {f.id: f.name for f in ledger.organization.folders}
    place = ledger.organization.placements.get("session")
    name = names[place.folder_id] if place and place.folder_id else None
    return name, [row.session_id for row in ledger.checkpoints]


@pytest.mark.parametrize("direction", ["import", "export"])
@pytest.mark.parametrize("graph", [True, False])
@pytest.mark.parametrize("placed", [True, False])
def test_an_unticked_original_lends_the_forks_destination_nothing(
    tmp_path, direction, graph, placed
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            fork = copy_of(chat(("a", "c", "d")), "c")
            for record in (chat(("a", "b")), fork):
                if direction == "import":
                    save_chat(folder, record)
                else:
                    await seed(service, record)
            if direction == "import":
                await seed(service, chat(("a", "c")))
                lh_organize(folder, {"one": "Original"}, {"session": "one"})
                lh_checkpoints(folder, "session")
                if placed:
                    await organize(service, {"two": "Mine"}, {"session": "two"})
            else:
                save_chat(folder, chat(("a", "c")))
                await organize(service, {"one": "Original"}, {"session": "one"})
                async with GraphStore(service.database).transaction() as ledger:
                    ledger.checkpoints = [
                        SourceCheckpoint(session_id="session", folded_at=NOW)
                    ]
                if placed:
                    lh_organize(folder, {"two": "Mine"}, {"session": "two"})
            preview, _ = await apply(
                service, folder, direction, selected=[fork.id], graph=graph
            )
            row = next(r for r in preview.sessions if r.id == fork.id)
            assert (row.action, row.target_id) == ("extend", "session")
            place, checkpoints = await folder_and_checkpoints(
                service, folder, direction
            )
            assert place == ("Mine" if placed else None)
            assert checkpoints == []

    asyncio.run(scenario())


def test_a_note_opened_beside_another_keeps_growing_instead_of_multiplying(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            fork = await identical_pair(
                service, folder, "import", {"writer": "Writer", "fork": "Fork"}
            )
            await apply(service, folder, "import", notes=True)
            lh_note(folder, fork).write_text("Fork\nMore")
            await apply(service, folder, "import", notes=True)
            notes = await destination_notes(service, folder, "import")
            assert notes == ["Writer", "Fork\nMore"]
            lh_note(folder, fork).write_text("Rewritten")
            _, result = await apply(service, folder, "import", notes=True)
            notes = await destination_notes(service, folder, "import")
            assert notes == ["Writer", "Fork\nMore", "Rewritten"]
            assert differences(result.warnings)

    asyncio.run(scenario())


def test_a_copy_exported_before_marimo_was_installed_gets_the_notebook_it_mentions(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            own = "0123456789abcdef"
            source = chat(("a",))
            source.messages.append(
                lh.AssistantMessage(
                    id="demo",
                    role="assistant",
                    content=[
                        lh.ToolCallBlock(
                            type="toolCall",
                            id="call",
                            name="update_visualizer",
                            arguments={"visualizerId": own},
                        )
                    ],
                    provider="fake",
                    model="fake",
                    stop_reason="toolUse",
                    timestamp=1796119200000,
                )
            )
            await seed(service, source)
            write_notebooks(service.data_dir, (own, "session", ["code"]))
            save_chat(folder, chat(("a", "divergent")))
            preview, _ = await apply(service, folder, "export")
            copy_id = preview.sessions[0].target_id
            copied = derived_id(copy_id, own)[:16]
            path = folder / "chats" / f"{copy_id}.json"
            assert copied in path.read_text() and notebooks_of(folder) == {}
            manifest = (
                folder / "plugins" / "marimo-visualizer" / "dist" / "manifest.json"
            )
            manifest.parent.mkdir(parents=True)
            manifest.write_text("{}")
            await apply(service, folder, "export")
            assert notebooks_of(folder) == {copied: (copy_id, 1)}
            assert copied in path.read_text() and own not in path.read_text()

    asyncio.run(scenario())


@pytest.mark.parametrize("notes", [False, True])
@pytest.mark.parametrize("existing", [None, "Mine"])
@pytest.mark.parametrize("direction", ["import", "export"])
def test_a_note_moves_only_when_notes_are_chosen(tmp_path, direction, existing, notes):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            importing = direction == "import"
            name = "learnharness-session.md" if importing else "local.md"
            local = service.data_dir / "notes" / name
            local.parent.mkdir()
            remote = lh_note(folder, "session")
            remote.parent.mkdir(parents=True)
            source, destination = (remote, local) if importing else (local, remote)
            source.write_text("Theirs")
            if importing:
                save_chat(folder, chat())
                if existing:
                    await seed(service, chat(("a",)))
            else:
                await seed(service, chat())
                if existing:
                    save_chat(folder, chat(("a",)))
            if existing:
                destination.write_text(existing)
            store = SessionNotesStore(service.database)
            if local.exists():
                await store.save(
                    "session",
                    SessionNotesState(paths=[str(local)], active_path=str(local)),
                )
            opened = await store.get("session")
            roots = (service.data_dir / "notes", remote.parent)
            before = files_under(*roots)
            preview, result = await apply(service, folder, direction, notes=notes)
            differs = existing is not None
            assert bool(differences(preview.note_warnings)) == differs
            assert not differences(preview.warnings)
            assert bool(differences(result.warnings)) == (differs and notes)
            if not notes:
                assert files_under(*roots) == before
                assert await store.get("session") == opened
            elif importing:
                state = await store.get("session")
                assert Path(state.active_path or "").read_text() == "Theirs"
                assert len(state.paths) == (2 if existing else 1)
            else:
                assert remote.read_text() == (existing or "Theirs")

    asyncio.run(scenario())


@pytest.mark.parametrize("incoming", ["Verstehen note", None])
@pytest.mark.parametrize("case", ["same id", "new id", "derived id"])
def test_overwrite_with_notes_off_keeps_the_replaced_note_on_the_replacing_chat(
    tmp_path, case, incoming
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            replaced = "session" if case == "same id" else "chosen"
            save_chat(folder, chat(("a", "fork"), id=replaced))
            if case == "derived id":
                save_chat(folder, chat(("other",)))
            if incoming:
                local = service.data_dir / "notes" / "local.md"
                local.parent.mkdir()
                local.write_text(incoming)
                await SessionNotesStore(service.database).save(
                    "session",
                    SessionNotesState(paths=[str(local)], active_path=str(local)),
                )
            old = lh_note(folder, replaced)
            old.parent.mkdir(parents=True)
            old.write_text("LearnHarness note")
            before = {chat.id for chat in read_folder(folder).chats} - {replaced}
            _, result = await apply(
                service,
                folder,
                "export",
                selected=["session"],
                overwrite={"session": replaced},
            )
            (written,) = {chat.id for chat in read_folder(folder).chats} - before
            if case == "same id":
                assert written == replaced
            elif case == "new id":
                assert written == "session"
            else:
                assert written not in (replaced, "session")
            assert lh_note(folder, written).read_text() == "LearnHarness note"
            assert old.read_text() == "LearnHarness note"
            assert set(old.parent.iterdir()) == {old, lh_note(folder, written)}
            assert not differences(result.warnings)

    asyncio.run(scenario())
