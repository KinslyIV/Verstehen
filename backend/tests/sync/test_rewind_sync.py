import asyncio
from pathlib import Path

import pytest

from backend.tests.sync.test_sync_store import Peer, sync_cycle, texts, two_peers
from verstehen.store.artifact_views import ArtifactViewsStore
from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    TextPart,
    ToolCallPart,
    UserEntry,
)
from verstehen.store.jobs import JobDelivery, JobPatch, JobsStore
from verstehen.store.rewinds import RemovedContent, RewindsStore, discarded_tail
from verstehen.store.side_chats import (
    SideAnchor,
    SideChatsStore,
    SideExchange,
    SideThread,
)
from verstehen.store.sync import InvalidSyncPayloadError, SyncChange


async def lesson(peer: Peer, *words: str) -> tuple[str, list[UserEntry]]:
    session = await peer.sessions.create("Lesson")
    entries = [UserEntry(text=word) for word in words]
    await peer.entries.append(session.id, list[Entry](entries))
    return session.id, entries


async def add(peer: Peer, session_id: str, *words: str) -> list[UserEntry]:
    entries = [UserEntry(text=word) for word in words]
    await peer.entries.append(session_id, list[Entry](entries))
    return entries


async def rewind(peer: Peer, session_id: str, first_id: str, rewind_id: str) -> None:
    store = RewindsStore(peer.database)
    entries = await peer.entries.list(session_id)
    tail = discarded_tail(entries, first_id)
    removed = await store.removal_of(session_id, entries, tail)
    await store.apply(rewind_id, session_id, removed)


async def timelines(peer: Peer) -> dict[str, list[str]]:
    return {
        session.title: texts(await peer.entries.list(session.id))
        for session in await peer.sessions.list()
    }


def test_a_rewind_deletes_the_same_history_on_every_device(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [_, second, third] = await lesson(laptop, "One", "Two", "Three")
            side = SideChatsStore(laptop.database)
            thread = SideThread(id="side_x", anchor=SideAnchor(entry_id=third.entry_id))
            await side.append(sid, thread, SideExchange(role="user", text="Why?"))
            await ArtifactViewsStore(laptop.database).set(sid, third.entry_id, True)
            await sync_cycle(laptop, server)

            await rewind(laptop, sid, second.entry_id, "r1")
            await sync_cycle(laptop, server)
            await sync_cycle(laptop, server)

            for peer in (laptop, server):
                assert await timelines(peer) == {"Lesson": ["One"]}
                assert await SideChatsStore(peer.database).list(sid) == []
                assert await ArtifactViewsStore(peer.database).list(sid) == {}
                state = await RewindsStore(peer.database).state(sid)
                assert state.count == 1 and state.awaiting_learner
            assert await laptop.sync.count_pending_push() == 0

    asyncio.run(run())


def test_a_rewind_is_one_synced_change_however_much_it_deletes(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, entries = await lesson(laptop, *(str(i) for i in range(30)))
            await sync_cycle(laptop, server)
            await rewind(laptop, sid, entries[1].entry_id, "r1")
            assert [c.entity for c in await laptop.sync.list_pending_push()] == [
                "rewind"
            ]

    asyncio.run(run())


def test_content_rewound_before_its_first_push_never_leaves_the_device(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [first, *_] = await lesson(laptop, "Secret", "More")
            await rewind(laptop, sid, first.entry_id, "r1")
            pending = await laptop.sync.list_pending_push()
            assert [c.entity for c in pending] == ["session", "rewind"]
            await sync_cycle(laptop, server)
            assert await timelines(server) == {"Lesson": []}
            changes, *_ = await server.sync.list_changes_since(0)
            assert "Secret" not in str(changes)

    asyncio.run(run())


def test_a_late_write_cannot_restore_rewound_content(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, _):
            sid, [_, second] = await lesson(laptop, "One", "Two")
            side = SideChatsStore(laptop.database)
            thread = SideThread(
                id="side_x", anchor=SideAnchor(entry_id=second.entry_id)
            )
            await side.append(sid, thread, SideExchange(role="user", text="Why?"))
            await rewind(laptop, sid, second.entry_id, "r1")
            await laptop.entries.append(sid, [second])
            await side.append(sid, thread, SideExchange(role="assistant", text="Late"))
            assert await timelines(laptop) == {"Lesson": ["One"]}
            assert await side.list(sid) == []

    asyncio.run(run())


def test_an_offline_rewind_wins_and_newer_remote_work_gets_its_own_copy(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [_, second] = await lesson(laptop, "One", "Two")
            await sync_cycle(laptop, server)
            await rewind(laptop, sid, second.entry_id, "r1")
            await add(laptop, sid, "Two, better")
            await add(server, sid, "Three")
            for _ in range(3):
                await sync_cycle(laptop, server)
            expected = {
                "Lesson": ["One", "Two, better"],
                "Lesson (Conflict copy)": ["One", "Two", "Three"],
            }
            assert await timelines(server) == expected
            assert await timelines(laptop) == expected

    asyncio.run(run())


def test_a_remote_rewind_keeps_unpushed_local_work_in_a_copy(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [_, second] = await lesson(laptop, "One", "Two")
            await sync_cycle(laptop, server)
            await rewind(server, sid, second.entry_id, "r1")
            await add(laptop, sid, "Offline")
            for _ in range(3):
                await sync_cycle(laptop, server)
            expected = {
                "Lesson": ["One"],
                "Lesson (Conflict copy)": ["One", "Two", "Offline"],
            }
            assert await timelines(server) == expected
            assert await timelines(laptop) == expected

    asyncio.run(run())


def test_rewinds_of_both_devices_converge_without_losing_either_continuation(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, entries = await lesson(laptop, "One", "Two", "Three")
            await sync_cycle(laptop, server)
            await rewind(laptop, sid, entries[2].entry_id, "r-laptop")
            await add(laptop, sid, "From the laptop")
            await rewind(server, sid, entries[1].entry_id, "r-server")
            await add(server, sid, "From the server")
            for _ in range(3):
                await sync_cycle(laptop, server)
            assert await timelines(laptop) == await timelines(server)
            assert (await timelines(server))["Lesson"] == ["One", "From the server"]
            assert ["One", "Two", "From the laptop"] in (
                await timelines(server)
            ).values()

    asyncio.run(run())


def test_rewinding_only_unpushed_work_does_not_hide_remote_entries(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "One")
            await sync_cycle(laptop, server)
            [draft] = await add(laptop, sid, "Never pushed")
            await rewind(laptop, sid, draft.entry_id, "r1")
            await add(server, sid, "Remote")
            for _ in range(2):
                await sync_cycle(laptop, server)
            assert await timelines(laptop) == {"Lesson": ["One", "Remote"]}
            assert await timelines(server) == {"Lesson": ["One", "Remote"]}

    asyncio.run(run())


def test_an_offline_side_rewind_keeps_newer_remote_exchanges_in_a_copy(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [first] = await lesson(laptop, "One")
            thread = SideThread(id="side_x", anchor=SideAnchor(entry_id=first.entry_id))
            question = SideExchange(role="user", text="Why?")
            await SideChatsStore(laptop.database).append(sid, thread, question)
            await sync_cycle(laptop, server)
            await RewindsStore(laptop.database).apply(
                "r1", sid, RemovedContent(side_exchanges=[f"side_x:{question.id}"])
            )
            await SideChatsStore(server.database).append(
                sid, thread, SideExchange(role="user", text="And how?")
            )
            for _ in range(3):
                await sync_cycle(laptop, server)
            for peer in (laptop, server):
                by_title = {s.title: s.id for s in await peer.sessions.list()}
                side = SideChatsStore(peer.database)
                [original] = await side.list(sid)
                assert original.messages == []
                [copied] = await side.list(by_title["Lesson (Conflict copy)"])
                assert [m.text for m in copied.messages] == ["Why?", "And how?"]
                assert not (
                    await RewindsStore(peer.database).state(sid)
                ).awaiting_learner

    asyncio.run(run())


def test_rewinds_reach_a_new_server_through_the_initial_snapshot(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [_, second] = await lesson(laptop, "One", "Two")
            await rewind(laptop, sid, second.entry_id, "r1")
            assert await laptop.sync.seed_initial_snapshot() > 0
            await sync_cycle(laptop, server)
            assert await timelines(server) == {"Lesson": ["One"]}
            assert (await RewindsStore(server.database).state(sid)).count == 1

    asyncio.run(run())


def test_a_remote_delete_beats_an_unpushed_rewind(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [_, second] = await lesson(laptop, "One", "Two")
            await sync_cycle(laptop, server)
            await rewind(laptop, sid, second.entry_id, "r1")
            await add(laptop, sid, "Kept")
            await server.sessions.delete(sid)
            for _ in range(3):
                await sync_cycle(laptop, server)
            expected = {"Lesson (Laptop copy)": ["One", "Kept"]}
            assert await timelines(laptop) == expected
            assert await timelines(server) == expected

    asyncio.run(run())


def test_a_replayed_rewind_change_is_harmless_and_a_malformed_one_is_refused(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [_, second] = await lesson(laptop, "One", "Two")
            await sync_cycle(laptop, server)
            await rewind(laptop, sid, second.entry_id, "r1")
            device = await laptop.sync.device_id()
            pending = await laptop.sync.list_pending_push()
            for _ in range(2):
                await server.sync.apply_server_push(pending, origin_device_id=device)
            assert await timelines(server) == {"Lesson": ["One"]}
            bad = pending[0].model_copy(
                update={"origin_seq": 900, "payload": {"id": "r2", "session_id": sid}}
            )
            with pytest.raises(InvalidSyncPayloadError):
                await server.sync.apply_server_push([bad], origin_device_id=device)

    asyncio.run(run())


def test_a_late_exchange_for_a_rewound_thread_is_skipped_not_refused(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (_, server):
            sid, [first, second] = await lesson(server, "One", "Two")
            side = SideChatsStore(server.database)
            thread = SideThread(
                id="side_x", anchor=SideAnchor(entry_id=second.entry_id)
            )
            await side.append(sid, thread, None)
            await rewind(server, sid, second.entry_id, "r1")
            late = SideExchange(role="user", text="Late")
            change = SyncChange(
                change_seq=1,
                entity="side_exchange",
                op="upsert",
                entity_id=f"side_x:{late.id}",
                session_id=sid,
                payload={
                    **late.model_dump(mode="json", exclude={"pending"}),
                    "thread_id": "side_x",
                    "session_id": sid,
                },
                origin_device_id="other",
                origin_seq=1,
                created_at=late.created_at.isoformat(),
            )
            _, skipped, *_ = await server.sync.apply_server_push(
                [change], origin_device_id="other"
            )
            assert skipped == 1
            assert await side.list(sid) == []

    asyncio.run(run())


def test_a_surviving_job_is_delivered_again_and_a_discarded_one_is_gone(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "One")
            jobs = JobsStore(laptop.database)

            def dispatch(call_id: str) -> AssistantEntry:
                call = ToolCallPart(
                    tool_call_id=call_id, tool_name="research", arguments={}
                )
                return AssistantEntry(parts=[TextPart(text="On it"), call])

            async def delivered(call_id: str) -> tuple[str, MarkerEntry]:
                job = await jobs.create(sid, "research", call_id, {})
                await jobs.update(
                    job.id,
                    JobPatch(
                        status="done",
                        result={"brief": "x"},
                        delivery=JobDelivery(kind="result", status="pending"),
                    ),
                )
                return job.id, MarkerEntry(
                    entry_id=f"steer_{job.id}",
                    marker_type="subagent-steer",
                    content="done",
                    details={"job_id": job.id},
                )

            kept, kept_marker = await delivered("a")
            gone, gone_marker = await delivered("b")
            target = UserEntry(text="Two")
            await laptop.entries.append(
                sid, [dispatch("a"), target, kept_marker, dispatch("b"), gone_marker]
            )
            await sync_cycle(laptop, server)
            await rewind(laptop, sid, target.entry_id, "r1")
            await sync_cycle(laptop, server)
            for peer in (laptop, server):
                [job] = await JobsStore(peer.database).list(sid)
                assert job.id == kept and job.id != gone
                assert job.delivery is not None and job.delivery.status == "pending"

    asyncio.run(run())


def test_a_checkpoint_outlives_a_rewind_only_when_its_whole_snapshot_does():
    first, second, third = (UserEntry(text=word) for word in ("One", "Two", "Three"))

    def checkpoint(last: Entry) -> MarkerEntry:
        return MarkerEntry(
            marker_type="compaction",
            content="summary",
            details={
                "first_kept_entry_id": first.entry_id,
                "last_summarized_entry_id": last.entry_id,
            },
        )

    early, late = checkpoint(first), checkpoint(second)
    entries: list[Entry] = [first, second, early, third, late]
    assert discarded_tail(entries, second.entry_id) == [second, third, late]
    assert discarded_tail(entries, third.entry_id) == [third]
