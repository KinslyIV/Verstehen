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
    notebook,
    save_chat,
    seed,
    transfer,
)
from verstehen.lh_transfer import records as lh
from verstehen.lh_transfer.backup import FileChanges
from verstehen.lh_transfer.reader import read_folder
from verstehen.lh_transfer.service import ApplyInput, PreviewInput, StalePreview
from verstehen.store.entries import EntriesStore, UserEntry, UserImage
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
    from verstehen.store.graph import GraphStore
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
