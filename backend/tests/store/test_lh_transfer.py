import asyncio
import json
import os
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import pytest

from verstehen.lh_transfer import records as lh
from verstehen.lh_transfer.backup import FileChanges
from verstehen.lh_transfer.convert import convert
from verstehen.lh_transfer.matching import derived_id, match_sessions
from verstehen.lh_transfer.reader import LearnHarnessData, read_folder
from verstehen.lh_transfer.service import (
    ApplyInput,
    PreviewInput,
    StalePreview,
    TransferService,
    json_bytes,
    require_stopped,
)
from verstehen.session.runtime import RuntimeRegistry
from verstehen.store.database import open_database
from verstehen.store.entries import EntriesStore, UserEntry
from verstehen.store.migrate import migrate
from verstehen.store.sessions import SessionsStore
from verstehen.store.transfer import append_contents, snapshot

NOW = "2026-12-01T10:00:00Z"


def chat(
    ids=("a", "b"),
    *,
    id="session",
    title="Lesson",
    kind: Literal["teach", "practice"] = "teach",
):
    return lh.ChatRecord(
        id=id,
        title=title,
        kind=kind,
        created_at=NOW,
        updated_at=NOW,
        version=2,
        messages=[
            lh.UserMessage(
                id=mid, role="user", content=f"Message {mid}", timestamp=1796119200000
            )
            for mid in ids
        ],
    )


def save_chat(root, record):
    path = root / "chats" / f"{record.id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json_bytes(record))


@asynccontextmanager
async def transfer(tmp_path):
    local = tmp_path / "local"
    local.mkdir()
    remote = tmp_path / "lh"
    remote.mkdir()
    async with open_database(local / "verstehen.db") as database:
        await migrate(database)
        yield TransferService(database, local, RuntimeRegistry()), remote


async def seed(service, record):
    contents = convert(LearnHarnessData(chats=[record]), None).contents
    async with service.database.transaction() as connection:
        await append_contents(service.database, connection, contents)


async def apply(
    service,
    folder,
    direction,
    *,
    overwrite=None,
    selected=None,
    prompts=None,
    graph=True,
    notes=False,
):
    preview = await service.preview(
        PreviewInput(folder=str(folder), direction=direction)
    )
    result = await service.apply(
        ApplyInput(
            folder=str(folder),
            direction=direction,
            fingerprint=preview.fingerprint,
            sessions=selected
            if selected is not None
            else [r.id for r in preview.sessions if r.checked],
            overwrite=overwrite or {},
            prompts=prompts or [],
            graph=graph,
            notes=notes,
        )
    )
    return preview, result


@pytest.mark.parametrize(
    "incoming,destination,action",
    [
        (("a", "b"), None, "new"),
        (("a", "b"), ("a",), "extend"),
        (("a", "b"), ("a", "b"), "up-to-date"),
        (("a",), ("a", "b"), "ahead"),
        (("a", "c"), ("a", "b"), "copy"),
    ],
)
@pytest.mark.parametrize("direction", ["import", "export"])
def test_every_matching_row_is_applied_in_both_directions(
    tmp_path, incoming, destination, action, direction
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            record = chat(incoming)
            if direction == "import":
                save_chat(folder, record)
                if destination is not None:
                    await seed(service, chat(destination))
            else:
                await seed(service, record)
                if destination is not None:
                    save_chat(folder, chat(destination))
            preview, result = await apply(service, folder, direction)
            assert preview.sessions[0].action == action
            if direction == "import":
                saved = (await snapshot(service.database)).sessions
                ids = {s.session.id: [e.entry_id for e in s.entries] for s in saved}
            else:
                ids = {
                    c.id: [m.id for m in c.messages] for c in read_folder(folder).chats
                }
            if action == "copy":
                copy = derived_id("session", "c")
                assert ids["session"] == list(destination)
                assert ids[copy] == [derived_id(copy, mid) for mid in incoming]
            else:
                assert ids["session"] == list(
                    destination if action == "ahead" else incoming
                )
            assert Path(result.backup_path).is_dir()

    asyncio.run(scenario())


@pytest.mark.parametrize("direction", ["import", "export"])
def test_transferring_the_same_fork_twice_finds_and_extends_its_copy(
    tmp_path, direction
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            if direction == "import":
                await seed(service, chat(("a", "b")))
                save_chat(folder, chat(("a", "c")))
            else:
                await seed(service, chat(("a", "c")))
                save_chat(folder, chat(("a", "b")))
            first, _ = await apply(service, folder, direction)
            second, _ = await apply(service, folder, direction)
            assert first.sessions[0].action == "copy"
            assert second.sessions[0].action == "up-to-date"
            assert first.sessions[0].target_id == second.sessions[0].target_id
            if direction == "import":
                save_chat(folder, chat(("a", "c", "d")))
            else:
                await EntriesStore(service.database).append(
                    "session", [UserEntry(entry_id="d", text="new")]
                )
            third, _ = await apply(service, folder, direction)
            assert third.sessions[0].action == "extend"
            assert third.sessions[0].target_id == first.sessions[0].target_id

    asyncio.run(scenario())


def test_titles_are_normalized_and_ambiguous_overwrite_candidates_are_explicit():
    incoming = chat(id="source", title="  My   LESSON ")
    rows = match_sessions(
        [incoming],
        [chat(id="one", title="my lesson"), chat(id="two", title="My lesson")],
        "Verstehen",
    )
    assert rows[0].action == "copy"
    assert [c.id for c in rows[0].overwrite_candidates] == ["one", "two"]
    assert rows[0].target_id not in ("one", "two")


@pytest.mark.parametrize(
    "existing",
    [
        chat(("a", "fork")),
        chat(("a", "b", "ahead")),
        chat(("old",), id="other"),
    ],
)
def test_explicit_export_overwrite_replaces_a_fork_ahead_or_same_title(
    tmp_path, existing
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            save_chat(folder, existing)
            note = folder / "core-plugin-data" / "session-notes" / f"{existing.id}.md"
            note.parent.mkdir(parents=True)
            note.write_text("Destination note")
            preview, result = await apply(
                service,
                folder,
                "export",
                overwrite={"session": existing.id},
                selected=["session"],
            )
            assert preview.sessions[0].overwrite_candidates
            saved = read_folder(folder).chats
            assert len(saved) == 1 and saved[0].id == "session"
            assert [m.id for m in saved[0].messages] == ["a", "b"]
            assert note.read_text() == "Destination note"
            manifest = json.loads(
                (Path(result.backup_path) / "manifest.json").read_text()
            )
            assert str(folder / "chats" / f"{existing.id}.json") in manifest

    asyncio.run(scenario())


def test_import_rejects_an_overwrite_even_with_a_valid_fingerprint(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            with pytest.raises(ValueError, match="never overwrites"):
                await apply(service, folder, "import", overwrite={"session": "session"})
            assert await SessionsStore(service.database).list() == []

    asyncio.run(scenario())


@pytest.mark.parametrize("direction", ["import", "export"])
def test_preview_refuses_changes_to_either_side(tmp_path, direction):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            save_chat(folder, chat())
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction=direction)
            )
            save_chat(folder, chat(("a", "b", "changed")))
            with pytest.raises(StalePreview):
                await service.apply(
                    ApplyInput(
                        folder=str(folder),
                        direction=direction,
                        fingerprint=preview.fingerprint,
                        sessions=["session"],
                    )
                )

    asyncio.run(scenario())


def test_export_refuses_a_live_electron_lock(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    (tmp_path / "SingletonLock").symlink_to(f"{socket.gethostname()}-{os.getpid()}")
    with pytest.raises(ValueError, match="running"):
        require_stopped(folder)


@pytest.mark.parametrize("direction", ["import", "export"])
def test_failed_writes_restore_files_and_database_including_explicit_overwrite(
    tmp_path, monkeypatch, direction
):
    original = FileChanges.apply

    def fail_after_writing(self):
        original(self)
        raise OSError("synthetic write failure")

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat(("a", "local")))
            save_chat(folder, chat(("a", "remote")))
            before = (folder / "chats" / "session.json").read_bytes()
            monkeypatch.setattr(FileChanges, "apply", fail_after_writing)
            with pytest.raises(OSError, match="synthetic"):
                await apply(
                    service,
                    folder,
                    direction,
                    overwrite={"session": "session"} if direction == "export" else {},
                )
            assert (folder / "chats" / "session.json").read_bytes() == before
            sessions = (await snapshot(service.database)).sessions
            assert len(sessions) == 1
            assert [e.entry_id for e in sessions[0].entries] == ["a", "local"]

    asyncio.run(scenario())


def test_teaching_and_practice_round_trip_adds_no_sessions_or_entries_the_second_time(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            await seed(
                service,
                chat(("p1", "p2"), id="practice", title="Practice", kind="practice"),
            )
            await apply(service, folder, "export")
            before = await snapshot(service.database)
            await apply(service, folder, "import")
            await apply(service, folder, "export")
            await apply(service, folder, "import")
            after = await snapshot(service.database)
            assert [(s.session.id, s.entries) for s in before.sessions] == [
                (s.session.id, s.entries) for s in after.sessions
            ]
            assert len(read_folder(folder).chats) == 2

    asyncio.run(scenario())


def test_a_second_divergence_never_replaces_an_existing_derived_copy():
    root = chat(("a", "b"))
    fork = chat(("a", "c", "d"))
    first = match_sessions([fork], [root], "LearnHarness")[0]
    saved = fork.model_copy(deep=True)
    saved.id = first.target_id
    for message in saved.messages:
        message.id = derived_id(saved.id, message.id)
    second = match_sessions([chat(("a", "c", "other"))], [root, saved], "LearnHarness")[
        0
    ]
    assert second.action == "copy"
    assert second.target_id not in ("session", saved.id)


def test_graph_union_keeps_destination_wording_positions_and_placement(tmp_path):
    from verstehen.lh_transfer.merge import merge_graph
    from verstehen.store.graph import (
        GraphLedger,
        GraphNode,
        Position,
        ProvenancePoint,
        SourceFolder,
        SourcePlacement,
    )

    destination = GraphLedger(
        nodes=[
            GraphNode(id="node", name="Destination", statement="Saved", aliases=["old"])
        ],
        positions={"node": Position(x=1, y=2)},
    )
    destination.organization.folders = [
        SourceFolder(id="dest", name="Course", parent_id=None, created_at=NOW)
    ]
    destination.organization.placements = {"session": SourcePlacement(folder_id="dest")}
    incoming = GraphLedger(
        nodes=[
            GraphNode(
                id="node",
                name="Incoming",
                statement="Other",
                aliases=["new"],
                provenance=[ProvenancePoint(session_id="session", message_id="a")],
            )
        ],
        positions={"node": Position(x=3, y=4)},
    )
    incoming.organization.folders = [
        SourceFolder(
            id="source",
            name="Course",
            parent_id=None,
            created_at=NOW,
            instructions="Not transferred",
        )
    ]
    incoming.organization.placements = {
        "session": SourcePlacement(folder_id=None),
        "other": SourcePlacement(folder_id="source"),
    }
    result = merge_graph(destination, incoming)
    assert (
        result.nodes[0].name == "Destination" and result.nodes[0].statement == "Saved"
    )
    assert result.nodes[0].aliases == ["old", "new"]
    assert result.nodes[0].provenance[0].message_id == "a"
    assert result.positions["node"] == Position(x=1, y=2)
    assert len(result.organization.folders) == 1
    assert result.organization.placements["session"].folder_id == "dest"
    assert result.organization.placements["other"].folder_id == "dest"


def test_copy_remaps_compaction_jobs_side_chats_plan_and_graph_coverage(tmp_path):
    from verstehen.graph.coverage import coverage_of
    from verstehen.lh_transfer.merge import copy_chat
    from verstehen.store.graph import (
        CoverageEntry,
        GraphNode,
        GraphStore,
        ProvenancePoint,
    )

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            record = chat(("a", "b"))
            record.messages.append(
                lh.AssistantMessage(
                    id="reply",
                    role="assistant",
                    provider="test",
                    model="test",
                    timestamp=1796119200000,
                    stop_reason="stop",
                    content=[lh.TextBlock(type="text", text="Covered lesson")],
                )
            )
            await seed(service, record)
            entries = await EntriesStore(service.database).list("session")
            slot = coverage_of(entries, [], "session").slots[-1]
            async with GraphStore(service.database).transaction() as ledger:
                ledger.nodes = [
                    GraphNode(
                        id="n",
                        name="N",
                        statement="Statement",
                        provenance=[
                            ProvenancePoint(session_id="session", message_id="reply")
                        ],
                    )
                ]
                ledger.coverage = [
                    CoverageEntry(
                        session_id="session",
                        fp=slot.fp,
                        tokens=slot.tokens,
                        folded_at=NOW,
                    )
                ]
            save_chat(folder, chat(("a", "fork")))
            preview, _ = await apply(service, folder, "export")
            copied = read_folder(folder)
            target = preview.sessions[0].target_id
            converted = convert(copied, None)
            item = next(
                s for s in converted.contents.sessions if s.session.id == target
            )
            coverage = coverage_of(
                item.entries, converted.contents.ledger.coverage, target
            )
            assert coverage.covered_count == 1 and coverage.uncovered_count == 0
            assert copied.nodes[0].provenance[0].chat_id == target
            assert copied.nodes[0].provenance[0].message_id == derived_id(
                target, "reply"
            )

    asyncio.run(scenario())
    source = chat()
    source.messages.append(
        lh.MarkerMessage(
            id="compact",
            role="custom",
            custom_type="compaction",
            content="summary",
            display=True,
            details={"firstKeptMessageId": "a", "tokensBefore": 20, "at": NOW},
            timestamp=1,
        )
    )
    source.side_chats = [
        lh.SideChatThread(
            id="thread",
            anchor=lh.SideChatAnchor(
                message_id="b", part_id="b-t0", block_index=0, block_text="Anchor"
            ),
            open=False,
            created_at=NOW,
            messages=[
                lh.SideChatMessage(
                    id="side",
                    role="assistant",
                    text="Reply",
                    at=NOW,
                    request_id="request",
                )
            ],
        )
    ]
    copied, mapping = copy_chat(
        source,
        "copy",
        "Copied",
        [{"id": "job", "toolCallId": "call", "chatId": "session"}],
    )
    marker = copied.messages[-1]
    assert isinstance(marker, lh.MarkerMessage) and isinstance(marker.details, dict)
    assert marker.details["firstKeptMessageId"] == mapping["a"]
    assert copied.side_chats is not None
    assert copied.side_chats[0].anchor.part_id == mapping["b"] + "-t0"
    assert copied.side_chats[0].messages[0].request_id == mapping["request"]
    assert mapping["job"] == derived_id("copy", "job")


def test_notes_extend_preserve_conflicts_and_reimport_without_extra_files(tmp_path):
    from verstehen.store.session_notes import SessionNotesStore

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            path = folder / "core-plugin-data" / "session-notes" / "session.md"
            path.parent.mkdir(parents=True)
            path.write_text("First")
            await apply(service, folder, "import", notes=True)
            store = SessionNotesStore(service.database)
            first = (await store.get("session")).paths[0]
            assert Path(first).read_text() == "First"
            path.write_text("First\nMore")
            await apply(service, folder, "import", notes=True)
            assert Path(first).read_text() == "First\nMore"
            path.write_text("Different")
            preview, _ = await apply(service, folder, "import", notes=True)
            state = await store.get("session")
            assert len(state.paths) == 2 and Path(first).read_text() == "First\nMore"
            assert state.active_path is not None
            assert Path(state.active_path).read_text() == "Different"
            assert any("new note" in w for w in preview.note_warnings)
            await apply(service, folder, "import", notes=True)
            assert len((await store.get("session")).paths) == 2

    asyncio.run(scenario())


def test_prompts_compare_conflicts_and_only_selected_shared_keys_replace(tmp_path):
    from verstehen.store.settings import SettingsStore

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            source = service.data_dir / "prompts" / "teacher"
            source.mkdir(parents=True)
            (source / "10-planning.md").write_text("New prompt")
            other = service.data_dir / "prompts" / "chat"
            other.mkdir()
            (other / "00-base.md").write_text("Not shared")
            target = folder / "prompts" / "teacher"
            target.mkdir(parents=True)
            (target / "10-planning.md").write_text("Destination prompt")
            await SettingsStore(service.database).set(
                "agent.prompts", {"teacher/10-planning.md": True}
            )
            preview = await service.preview(
                PreviewInput(folder=str(folder), direction="export")
            )
            assert len(preview.prompts) == 1 and not preview.prompts[0].checked
            await apply(service, folder, "export")
            assert (target / "10-planning.md").read_text() == "Destination prompt"
            await apply(service, folder, "export", prompts=["teacher/10-planning.md"])
            assert (target / "10-planning.md").read_text() == "New prompt"
            assert (
                json.loads((folder / "settings.json").read_text())["agent"]["prompts"][
                    "teacher/10-planning.md"
                ]
                is True
            )
            assert not (folder / "prompts" / "chat").exists()

    asyncio.run(scenario())


def notebook(
    root,
    *,
    id="0123456789abcdef",
    session="session",
    revision=1,
    code="print(1)",
    fork=None,
):
    directory = root / "plugins" / "marimo-visualizer" / "data"
    (directory / "notebooks").mkdir(parents=True, exist_ok=True)
    file = f"demo-{id}-v{revision}.py"
    raw = {
        "id": id,
        "revision": revision,
        "slug": "demo",
        "title": "Demo",
        "summary": "Summary",
        "sessionId": session,
        "packages": [],
        "file": file,
        "routeSlug": file[:-3],
        "createdAt": NOW,
        "updatedAt": NOW,
    }
    if fork is not None:
        raw["forkOf"] = fork
    (directory / "notebooks" / file).write_text(code)
    (directory / "visualizers.json").write_text(
        json.dumps({"version": 1, "items": [raw]})
    )
    return directory


def test_notebooks_move_revisions_preserve_fork_of_and_never_change_trust(tmp_path):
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
            settings = directory / "settings.json"
            settings.write_text('{"trustLocalPython":false}')
            await apply(service, folder, "import")
            records = json.loads((directory / "visualizers.json").read_text())["items"]
            saved = next(
                record for record in records if record["id"] == "0123456789abcdef"
            )
            fork = next(
                record for record in records if record["id"] == "fedcba9876543210"
            )
            assert fork["forkOf"] == {"id": "0123456789abcdef", "revision": 1}
            assert fork["sessionId"] is None
            assert (directory / "notebooks" / saved["file"]).read_text() == "print(1)"
            assert settings.read_text() == '{"trustLocalPython":false}'
            notebook(folder, code="print(2)")
            preview, _ = await apply(service, folder, "import")
            assert any("notebook revisions differ" in w for w in preview.warnings)
            assert (directory / "notebooks" / saved["file"]).read_text() == "print(1)"

    asyncio.run(scenario())


def test_unsupported_sessions_do_not_block_other_sessions_and_active_jobs_are_refused(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            broken = chat(("p",), id="plugin", title="Plugin")
            broken.messages[0].lh_questions = {"plugin": "unsupported"}
            save_chat(folder, broken)
            preview, _ = await apply(service, folder, "import")
            assert [r.action for r in preview.sessions] == ["unavailable", "new"]
            assert len(await SessionsStore(service.database).list()) == 1

    asyncio.run(scenario())


def test_paired_import_logs_new_sessions_extensions_graph_and_images_to_the_peer(
    tmp_path,
):
    import base64

    from backend.tests.sync.test_sync import two_backends
    from verstehen.store.graph import GraphStore

    async def scenario():
        async with two_backends(tmp_path) as (server, laptop, token):
            await laptop.state.sync_service.configure("http://server.local", token)
            folder = tmp_path / "lh"
            folder.mkdir()
            record = chat(("a",))
            user = record.messages[0]
            assert isinstance(user, lh.UserMessage)
            attached = lh.ImageBlock(
                type="image",
                mime_type="image/png",
                data="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jA1sAAAAASUVORK5CYII=",
            )
            user.content = [
                lh.ImageBlock(
                    type="image",
                    mime_type="image/png",
                    data="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jA1sAAAAASUVORK5CYII=",
                )
            ]
            save_chat(folder, record)
            graph = folder / "graph"
            graph.mkdir()
            (graph / "nodes.jsonl").write_text(
                json.dumps(
                    {
                        "id": "n",
                        "name": "Node",
                        "statement": "Statement",
                        "aliases": [],
                        "createdAt": NOW,
                        "provenance": [{"chatId": "session", "messageId": "a"}],
                    }
                )
                + "\n"
            )
            service = laptop.state.lh_transfer_service
            preview, _ = await apply(service, folder, "import")
            assert "Notes and notebooks stay on this device" in preview.warnings
            await laptop.state.sync_service.sync_now()
            entries = await EntriesStore(server.state.database).list("session")
            assert (
                len(entries) == 1
                and entries[0].kind == "user"
                and len(entries[0].images) == 1
            )
            image = entries[0].images[0]
            assert (
                server.state.data_dir / "images" / f"{image.sha256}.png"
            ).read_bytes() == base64.b64decode(attached.data)
            assert (await GraphStore(server.state.database).read()).nodes[0].id == "n"
            record.messages.append(
                lh.UserMessage(
                    id="extension", role="user", content="New", timestamp=1796119201000
                )
            )
            save_chat(folder, record)
            preview, _ = await apply(service, folder, "import")
            assert preview.sessions[0].action == "extend"
            changes, _, _ = await laptop.state.sync_store.list_changes_since(0)
            assert any(
                c.entity == "session" and c.entity_id == "session" for c in changes
            )
            assert any(
                c.entity == "entry" and c.entity_id == "extension" for c in changes
            )
            assert any(c.entity == "graph_nodes" for c in changes)
            await laptop.state.sync_service.sync_now()
            assert [
                e.entry_id
                for e in await EntriesStore(server.state.database).list("session")
            ] == ["a", "extension"]

    asyncio.run(scenario())


def test_failed_paired_import_never_publishes_uncommitted_sync_rows(
    tmp_path, monkeypatch
):
    from backend.tests.sync.test_sync import two_backends

    def fail(_):
        raise OSError("synthetic failure")

    async def scenario():
        async with two_backends(tmp_path) as (server, laptop, token):
            await laptop.state.sync_service.configure("http://server.local", token)
            folder = tmp_path / "lh"
            folder.mkdir()
            save_chat(folder, chat(("a",)))
            service = laptop.state.lh_transfer_service
            await apply(service, folder, "import")
            await laptop.state.sync_service.sync_now()
            previous, _, _ = await laptop.state.sync_store.list_changes_since(0)
            save_chat(folder, chat(("a", "b")))
            monkeypatch.setattr(FileChanges, "apply", fail)
            with pytest.raises(OSError, match="synthetic"):
                await apply(service, folder, "import")
            after, _, _ = await laptop.state.sync_store.list_changes_since(0)
            assert after == previous
            assert [
                e.entry_id
                for e in await EntriesStore(laptop.state.database).list("session")
            ] == ["a"]
            await laptop.state.sync_service.sync_now()
            assert [
                e.entry_id
                for e in await EntriesStore(server.state.database).list("session")
            ] == ["a"]

    asyncio.run(scenario())


def test_multiple_same_title_targets_only_replace_the_explicit_choice_and_backup_jobs_and_note(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            save_chat(folder, chat(("one",), id="one"))
            save_chat(folder, chat(("two",), id="two"))
            untouched = (folder / "chats" / "one.json").read_bytes()
            job = lh.JobRecord(
                id="old-job",
                chat_id="two",
                tool_call_id="old-call",
                kind="research",
                input={"question": "old"},
                status="done",
                activity="finished",
                created_at=NOW,
                updated_at=NOW,
                result={"brief": "old", "sources": []},
            )
            path = folder / "jobs" / "old-job.json"
            path.parent.mkdir()
            path.write_bytes(json_bytes(job))
            note = folder / "core-plugin-data" / "session-notes" / "two.md"
            note.parent.mkdir(parents=True)
            note.write_text("Old note")
            preview, result = await apply(
                service,
                folder,
                "export",
                overwrite={"session": "two"},
                selected=["session"],
                notes=True,
            )
            assert {c.id for c in preview.sessions[0].overwrite_candidates} == {
                "one",
                "two",
            }
            assert (folder / "chats" / "one.json").read_bytes() == untouched
            assert not (folder / "chats" / "two.json").exists()
            assert not path.exists()
            assert (
                folder / "core-plugin-data" / "session-notes" / "session.md"
            ).read_text() == "Old note"
            manifest = json.loads(
                (Path(result.backup_path) / "manifest.json").read_text()
            )
            assert (
                Path(result.backup_path) / manifest[str(note)]
            ).read_text() == "Old note"
            assert (
                json.loads(
                    (Path(result.backup_path) / manifest[str(path)]).read_text()
                )["id"]
                == "old-job"
            )

    asyncio.run(scenario())


def test_a_changed_destination_file_is_never_restored_over_a_concurrent_edit(tmp_path):
    path = tmp_path / "note.md"
    path.write_text("old")
    changes = FileChanges()
    changes.put(path, b"new")
    changes.backup(tmp_path / "backups")
    path.write_text("concurrent")
    with pytest.raises(ValueError, match="changed"):
        changes.apply()
    changes.restore()
    assert path.read_text() == "concurrent"


def test_rich_fixture_round_trip_preserves_usage_graph_and_existing_message_content(
    tmp_path,
):
    from dataclasses import asdict

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            import shutil

            fixture = Path(__file__).parents[1] / "fixtures" / "learnharness" / "basic"
            shutil.copytree(fixture, folder, dirs_exist_ok=True)
            for path in (folder / "jobs").glob("*.json"):
                value = json.loads(path.read_text())
                if value["status"] == "running":
                    value["status"] = "error"
                    value["error"] = "stopped"
                    path.write_text(json.dumps(value))
            await apply(service, folder, "import")
            before = await snapshot(service.database)
            output = tmp_path / "output"
            output.mkdir()
            await apply(service, output, "export")
            await apply(service, output, "import")
            after = await snapshot(service.database)
            assert asdict(before) == asdict(after)

    asyncio.run(scenario())


def test_native_usage_round_trip_does_not_double_count_calls(tmp_path):
    from datetime import UTC, datetime

    from verstehen.store.usage import UsageRecord, UsageStore

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            usage = UsageStore(service.database)
            for id, role in [
                ("native-turn", "prober"),
                ("native-extraction", "extractor"),
            ]:
                await usage.append(
                    UsageRecord(
                        request_id=id,
                        role=role,
                        session_id="session",
                        account="chatgpt:local",
                        model="model",
                        input_tokens=100,
                        output_tokens=30,
                        cache_read_tokens=20,
                        cache_write_tokens=10,
                        reasoning_tokens=5,
                        created_at=datetime(2026, 12, 1, 10, 0, 1, tzinfo=UTC),
                    )
                )
            before = await usage.list("session")
            await apply(service, folder, "export")
            await apply(service, folder, "import")
            assert await usage.list("session") == before

    asyncio.run(scenario())


def test_093_native_metadata_and_resume_references_are_accepted(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            record = chat()
            record.antigravity_resume = {
                "sessionId": "native",
                "messageCount": 2,
                "fingerprint": "a" * 64,
            }
            record.messages[0].cli_context_used = 120
            save_chat(folder, record)
            preview, _ = await apply(service, folder, "import")
            assert preview.sessions[0].action == "new"
            assert len(await EntriesStore(service.database).list("session")) == 2

    asyncio.run(scenario())


@pytest.mark.parametrize("direction", ["import", "export"])
def test_graph_selection_moves_the_whole_graph_without_sessions_and_filters_only_missing_messages(
    tmp_path, direction
):
    from verstehen.graph.coverage import coverage_of
    from verstehen.store.graph import (
        CoverageEntry,
        GraphNode,
        GraphStore,
        ProvenancePoint,
    )

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            source = chat(("kept",))
            source.messages.append(
                lh.AssistantMessage(
                    id="missing",
                    role="assistant",
                    provider="test",
                    model="m",
                    timestamp=1,
                    stop_reason="stop",
                    content=[lh.TextBlock(type="text", text="Knowledge")],
                )
            )
            ledger = convert(LearnHarnessData(chats=[source]), None).contents
            slot = coverage_of(ledger.sessions[0].entries, [], "session").slots[-1]
            nodes = [
                GraphNode(
                    id="node",
                    name="Node",
                    statement="Saved knowledge",
                    provenance=[
                        ProvenancePoint(session_id="session", message_id="kept"),
                        ProvenancePoint(session_id="session", message_id="missing"),
                        ProvenancePoint(session_id="deleted", message_id="ghost"),
                    ],
                )
            ]
            coverage = [
                CoverageEntry(
                    session_id="session", fp=slot.fp, tokens=slot.tokens, folded_at=NOW
                ),
                CoverageEntry(
                    session_id="deleted", fp="unknown", tokens=2, folded_at=NOW
                ),
            ]
            if direction == "export":
                await seed(service, source)
                save_chat(folder, chat(("kept",)))
                async with GraphStore(service.database).transaction() as graph:
                    graph.nodes = nodes
                    graph.coverage = coverage
            else:
                await seed(service, chat(("kept",)))
                save_chat(folder, source)
                from verstehen.lh_transfer.service import graph_files
                from verstehen.store.graph import GraphLedger

                for name, encoded in graph_files(
                    GraphLedger(nodes=nodes, coverage=coverage), [], []
                ).items():
                    path = folder / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(encoded)
            await apply(service, folder, direction, selected=[], graph=True)
            result = (
                await GraphStore(service.database).read()
                if direction == "import"
                else convert(read_folder(folder), None).contents.ledger
            )
            assert len(result.nodes) == 1
            assert [
                (p.session_id, p.message_id) for p in result.nodes[0].provenance
            ] == [("session", "kept"), ("deleted", "ghost")]
            assert [r.session_id for r in result.coverage] == ["deleted"]

    asyncio.run(scenario())


@pytest.mark.parametrize("direction", ["import", "export"])
def test_unchecked_graph_transfers_only_selected_sessions_folder_ancestry(
    tmp_path, direction
):
    from verstehen.store.graph import (
        GraphNode,
        GraphStore,
        SourceFolder,
        SourcePlacement,
    )

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            if direction == "export":
                await seed(service, chat())
                async with GraphStore(service.database).transaction() as graph:
                    graph.nodes = [
                        GraphNode(
                            id="excluded", name="Excluded", statement="Not selected"
                        )
                    ]
                    graph.organization.folders = [
                        SourceFolder(
                            id="root", name="Root", parent_id=None, created_at=NOW
                        ),
                        SourceFolder(
                            id="child", name="Child", parent_id="root", created_at=NOW
                        ),
                        SourceFolder(
                            id="other", name="Other", parent_id=None, created_at=NOW
                        ),
                    ]
                    graph.organization.placements = {
                        "session": SourcePlacement(folder_id="child")
                    }
            else:
                save_chat(folder, chat())
                from verstehen.lh_transfer.service import graph_files
                from verstehen.store.graph import GraphLedger, SourceOrganization

                graph = GraphLedger(
                    nodes=[
                        GraphNode(
                            id="excluded", name="Excluded", statement="Not selected"
                        )
                    ],
                    organization=SourceOrganization(
                        folders=[
                            SourceFolder(
                                id="root", name="Root", parent_id=None, created_at=NOW
                            ),
                            SourceFolder(
                                id="child",
                                name="Child",
                                parent_id="root",
                                created_at=NOW,
                            ),
                            SourceFolder(
                                id="other", name="Other", parent_id=None, created_at=NOW
                            ),
                        ],
                        placements={"session": SourcePlacement(folder_id="child")},
                    ),
                )
                for name, encoded in graph_files(graph, [], []).items():
                    path = folder / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(encoded)
            await apply(service, folder, direction, graph=False)
            saved = (
                await GraphStore(service.database).read()
                if direction == "import"
                else convert(read_folder(folder), None).contents.ledger
            )
            assert saved.nodes == []
            assert {f.id for f in saved.organization.folders} == {"root", "child"}
            assert saved.organization.placements["session"].folder_id == "child"

    asyncio.run(scenario())


def test_extraction_usage_bucket_counts_keep_two_identical_calls_and_reimport_adds_none(
    tmp_path,
):
    from datetime import UTC, datetime

    from verstehen.store.usage import UsageRecord, UsageStore

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            usage = UsageStore(service.database)
            for id in ("first", "second"):
                await usage.append(
                    UsageRecord(
                        request_id=id,
                        role="extractor",
                        session_id="session",
                        account="chatgpt:local",
                        model="m",
                        input_tokens=5,
                        output_tokens=2,
                        cache_read_tokens=0,
                        cache_write_tokens=0,
                        reasoning_tokens=0,
                        created_at=datetime(2026, 12, 1, 10, 0, 1, tzinfo=UTC),
                    )
                )
            await apply(service, folder, "export")
            exported = read_folder(folder).chats[0]
            assert exported.extractions is not None
            assert len(exported.extractions[0].stages.extractor.steps) == 2
            await apply(service, folder, "import")
            await apply(service, folder, "import")
            assert len(await usage.list("session")) == 2

    asyncio.run(scenario())


def test_custom_endpoint_usage_exports_the_model_without_the_local_account_id(tmp_path):
    from datetime import UTC, datetime

    from verstehen.store.usage import UsageRecord, UsageStore

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            for role in ("prober", "extractor"):
                await UsageStore(service.database).append(
                    UsageRecord(
                        request_id=role,
                        role=role,
                        session_id="session",
                        account="custom:3f2c",
                        model="qwen:8b",
                        input_tokens=5,
                        output_tokens=2,
                        cache_read_tokens=0,
                        cache_write_tokens=0,
                        reasoning_tokens=0,
                        created_at=datetime(2026, 12, 1, 10, 0, 1, tzinfo=UTC),
                    )
                )
            await apply(service, folder, "export")
            exported = read_folder(folder).chats[0]
            assert exported.turns is not None and exported.extractions is not None
            assert [turn.model for turn in exported.turns] == ["custom:qwen:8b"]
            assert exported.extractions[0].stages.extractor.model == "custom:qwen:8b"

    asyncio.run(scenario())


def test_shared_jobs_export_as_independent_lh_records_and_reimport_reuses_original_links(
    tmp_path,
):
    from verstehen.store.jobs import JobPatch, JobsStore

    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            await seed(service, chat(("c", "d"), id="second", title="Second"))
            jobs = JobsStore(service.database)
            job = await jobs.create(
                "session", "research", "call", {"question": "Explain slope"}
            )
            await jobs.update(
                job.id,
                JobPatch(
                    status="done",
                    activity="finished",
                    result={"brief": "Slope", "sources": []},
                ),
            )
            async with service.database.transaction() as connection:
                await connection.execute(
                    "INSERT INTO session_jobs (id,session_id,job_id,tool_call_id) VALUES (?,?,?,?)",
                    ("second:" + job.id, "second", job.id, "other-call"),
                )
            await apply(service, folder, "export")
            exported = read_folder(folder)
            assert len(exported.jobs) == 2
            assert len({j.id for j in exported.jobs}) == 2
            assert {j.chat_id for j in exported.jobs} == {"session", "second"}
            assert all(j.id != job.id for j in exported.jobs)
            await apply(service, folder, "import")
            assert [j.id for j in await jobs.list("session")] == [job.id]
            assert [j.id for j in await jobs.list("second")] == [job.id]

    asyncio.run(scenario())


def test_a_derived_copy_is_found_even_if_the_original_destination_was_removed_or_renamed():
    incoming = chat(("a", "fork"))
    first = match_sessions([incoming], [chat(("a", "other"))], "LearnHarness")[0]
    from verstehen.lh_transfer.merge import copy_chat

    saved, _ = copy_chat(incoming, first.target_id, first.target_title, [])
    repeated = match_sessions([incoming], [saved], "LearnHarness")[0]
    assert repeated.action == "up-to-date"
    assert repeated.target_id == saved.id
