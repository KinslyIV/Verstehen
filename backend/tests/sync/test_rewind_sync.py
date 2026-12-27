import asyncio
from functools import partial
from pathlib import Path
from typing import Literal

import httpx2
import pytest

from backend.tests.sync.test_sync import two_backends
from backend.tests.sync.test_sync_store import (
    Peer,
    pull,
    push,
    sync_cycle,
    texts,
    two_peers,
)
from verstehen.graph.merge import EmissionStats
from verstehen.store.artifact_views import ArtifactViewsStore
from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.graph import GraphNode, GraphStore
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
                [change], origin_device_id="other", pulled_seq=99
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


async def side_texts(peer: Peer, session_id: str) -> list[list[str]]:
    threads = await SideChatsStore(peer.database).list(session_id)
    return [[message.text for message in thread.messages] for thread in threads]


def test_two_replacements_of_the_same_message_converge_with_one_in_a_copy(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [_, second] = await lesson(laptop, "One", "Two")
            await sync_cycle(laptop, server)
            for peer, word in ((laptop, "Laptop"), (server, "Server")):
                await rewind(peer, sid, second.entry_id, f"r-{word}")
                await add(peer, sid, word)
            for _ in range(3):
                await sync_cycle(laptop, server)
            expected = {
                "Lesson": ["One", "Server"],
                "Lesson (Laptop copy)": ["One", "Laptop"],
            }
            assert await timelines(laptop) == expected
            assert await timelines(server) == expected
            assert await laptop.entries.list(sid) == await server.entries.list(sid)

    asyncio.run(run())


def test_a_draft_rewound_before_the_replacements_does_not_hide_the_remote_one(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "One")
            await sync_cycle(laptop, server)
            [draft] = await add(laptop, sid, "Never pushed")
            await rewind(laptop, sid, draft.entry_id, "r1")
            await add(laptop, sid, "Laptop")
            await add(server, sid, "Server")
            for _ in range(3):
                await sync_cycle(laptop, server)
            assert await timelines(laptop) == await timelines(server)
            assert (await timelines(laptop))["Lesson"] == ["One", "Server"]

    asyncio.run(run())


def test_two_replacements_of_the_same_side_question_converge_with_one_in_a_copy(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [first] = await lesson(laptop, "One")
            anchor = SideAnchor(entry_id=first.entry_id)
            thread, other = (SideThread(id=i, anchor=anchor) for i in ("a", "b"))
            kept, question = (SideExchange(role="user", text=t) for t in ("Q1", "Q2"))
            side = SideChatsStore(laptop.database)
            for exchange in (kept, question):
                await side.append(sid, thread, exchange)
            await sync_cycle(laptop, server)
            gone = RemovedContent(side_exchanges=[f"a:{question.id}"])
            for peer, word in ((laptop, "Laptop"), (server, "Server")):
                await RewindsStore(peer.database).apply(f"r-{word}", sid, gone)
                await SideChatsStore(peer.database).append(
                    sid, thread, SideExchange(role="user", text=word)
                )
            await side.append(sid, other, SideExchange(role="user", text="Unrelated"))
            await add(laptop, sid, "Unrelated message")
            for _ in range(3):
                await sync_cycle(laptop, server)
            for peer in (laptop, server):
                by_title = {s.title: s.id for s in await peer.sessions.list()}
                assert set(by_title) == {"Lesson", "Lesson (Conflict copy)"}
                assert await side_texts(peer, sid) == [["Q1", "Server"], ["Unrelated"]]
                copy = by_title["Lesson (Conflict copy)"]
                assert await side_texts(peer, copy) == [["Q1", "Laptop"], ["Unrelated"]]
                assert (await timelines(peer))["Lesson"] == ["One", "Unrelated message"]

    asyncio.run(run())


def proposal_result() -> ToolResultEntry:
    return ToolResultEntry(
        tool_call_id="p", tool_name="propose_settings_change", text="Shown"
    )


def decided(call_id: str = "p") -> MarkerEntry:
    return MarkerEntry(
        marker_type="settings-proposal-outcome",
        content="applied",
        details={"tool_call_id": call_id, "items": []},
    )


@pytest.mark.parametrize("replaced", [False, True])
def test_a_remote_decision_on_a_surviving_proposal_reaches_the_rewinding_device(
    tmp_path: Path, replaced: bool
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "One")
            proposal, second, outcome = (
                proposal_result(),
                UserEntry(text="Two"),
                decided(),
            )
            await laptop.entries.append(sid, [proposal, second])
            await sync_cycle(laptop, server)
            await rewind(laptop, sid, second.entry_id, "r1")
            if replaced:
                await add(laptop, sid, "Better")
            await server.entries.append(sid, [outcome])
            for _ in range(3):
                await sync_cycle(laptop, server)
            entries = await laptop.entries.list(sid)
            assert entries == await server.entries.list(sid)
            assert [entry.entry_id for entry in entries][1:] == [
                proposal.entry_id,
                outcome.entry_id,
            ]
            copies = {"Lesson (Laptop copy)": ["One", "Better"]} if replaced else {}
            assert await timelines(laptop) == {"Lesson": ["One"], **copies}
            assert await timelines(server) == await timelines(laptop)

    asyncio.run(run())


async def stored_payloads(peer: Peer) -> str:
    async with peer.database.read() as connection:
        rows = await connection.execute_fetchall("SELECT payload FROM sync_log")
    return "".join(row[0] for row in rows)


def test_rewound_content_leaves_the_change_log_of_every_device(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [_, second] = await lesson(laptop, "Kept words", "Secret message")
            thread = SideThread(
                id="side_x",
                anchor=SideAnchor(entry_id=second.entry_id, block_text="Secret anchor"),
            )
            await SideChatsStore(laptop.database).append(
                sid, thread, SideExchange(role="user", text="Secret question")
            )
            unpushed = await laptop.sync.list_pending_push()
            await sync_cycle(laptop, server)
            before = [await stored_payloads(peer) for peer in (laptop, server)]
            assert all("Secret" in payloads for payloads in before)

            await rewind(laptop, sid, second.entry_id, "r1")
            assert "Secret" not in await stored_payloads(laptop)
            await sync_cycle(laptop, server)
            device = await laptop.sync.device_id()
            # A retried push keeps its first answer and stores nothing again.
            *_, retried = await server.sync.apply_server_push(
                unpushed, origin_device_id=device
            )
            assert len(retried.accepted_changes) == len(unpushed)
            late = [
                change.model_copy(update={"origin_seq": change.origin_seq + 500})
                for change in unpushed
            ]
            await server.sync.apply_server_push(late, origin_device_id=device)
            for peer in (laptop, server):
                payloads = await stored_payloads(peer)
                assert "Secret" not in payloads and "Kept words" in payloads

            await add(laptop, sid, "After")
            await sync_cycle(laptop, server)
            assert await timelines(server) == {"Lesson": ["Kept words", "After"]}
            changes, *_ = await server.sync.list_changes_since(0)
            assert all(change.payload for change in changes)

    asyncio.run(run())


def test_a_conflict_copy_still_reaches_other_devices_after_the_log_is_emptied(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [_, second] = await lesson(laptop, "One", "Two")
            await sync_cycle(laptop, server)
            await rewind(laptop, sid, second.entry_id, "r1")
            [unseen] = await add(server, sid, "Three")
            for _ in range(2):
                await sync_cycle(laptop, server)
            copied = (await timelines(laptop))["Lesson (Conflict copy)"]
            assert copied == ["One", "Two", "Three"]
            async with server.database.read() as connection:
                rows = await connection.execute_fetchall(
                    "SELECT payload FROM sync_log WHERE entity_id IN (?, ?)",
                    (second.entry_id, unseen.entry_id),
                )
            assert [row[0] for row in rows] == ["{}", "{}"]

    asyncio.run(run())


def graph_node(node_id: str) -> GraphNode:
    return GraphNode(
        id=node_id, name=node_id, statement=node_id, created_at="2026-12-17T00:00:00Z"
    )


@pytest.mark.parametrize("receiver", ["laptop", "server"])
@pytest.mark.parametrize("stubborn", [False, True])
def test_a_synced_rewind_first_ends_the_extraction_of_the_deleted_history(
    tmp_path: Path, receiver: str, stubborn: bool
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            sync_service = laptop_app.state.sync_service
            await sync_service.configure("http://server.local", token)
            laptop, server = (
                Peer(laptop_app.state.database),
                Peer(server_app.state.database),
            )
            sid, [_, second] = await lesson(laptop, "One", "Two")
            await sync_service.sync_now()
            here, there = (laptop, server) if receiver == "laptop" else (server, laptop)
            state = (laptop_app if receiver == "laptop" else server_app).state
            extraction, graph_store = (
                state.extraction_service,
                GraphStore(here.database),
            )
            first_saved, release = asyncio.Event(), asyncio.Event()
            seen_at_merge: list[list[str]] = []

            async def save(node_id: str) -> None:
                async with graph_store.transaction() as ledger:
                    ledger.nodes.append(graph_node(node_id))

            async def batches() -> EmissionStats:
                await save("n_first")
                first_saved.set()
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    if not stubborn:
                        raise
                    await release.wait()
                await save("n_second")
                seen_at_merge.append(texts(await here.entries.list(sid)))
                return EmissionStats()

            if stubborn:
                extraction.deleting_source = partial(
                    extraction.deleting_source, timeout=0.01
                )
            running = extraction.launch(sid, batches)
            await first_saved.wait()
            await rewind(there, sid, second.entry_id, "r1")
            await sync_service.sync_now()
            if stubborn:
                assert texts(await here.entries.list(sid)) == ["One", "Two"]
            release.set()
            await asyncio.wait([running])
            await sync_service.sync_now()

            assert texts(await here.entries.list(sid)) == ["One"]
            nodes = [node.id for node in (await graph_store.read()).nodes]
            assert nodes == (["n_first", "n_second"] if stubborn else ["n_first"])
            assert seen_at_merge == ([["One", "Two"]] if stubborn else [])
            assert not extraction.deleting

    asyncio.run(asyncio.wait_for(run(), 30))


async def assert_converged(laptop: Peer, server: Peer) -> dict[str, list[str]]:
    """Three cycles later both devices hold the same sessions, in the same order."""
    for _ in range(3):
        await sync_cycle(laptop, server)
    assert await laptop.sync.count_pending_push() == 0
    here, there = await timelines(laptop), await timelines(server)
    assert here == there
    for session in await laptop.sessions.list():
        entries = await laptop.entries.list(session.id)
        assert entries == await server.entries.list(session.id)
        assert await side_texts(laptop, session.id) == await side_texts(
            server, session.id
        )
    return here


@pytest.mark.parametrize(
    ("laptop_cut", "server_cut", "expected", "sent_before"),
    [
        (2, 1, {"": ["A", "S"], " (Laptop copy)": ["A", "B", "L"]}, 0),
        (2, 1, {"": ["A", "S"], " (Laptop copy)": ["A", "B", "L"]}, 1),
        (2, 2, {"": ["A", "B", "S"], " (Laptop copy)": ["A", "B", "L"]}, 0),
        (None, 1, {"": ["A", "S"], " (Laptop copy)": ["A", "B", "C", "L"]}, 0),
        (1, 2, {"": ["A", "L"], " (Conflict copy)": ["A", "B", "S"]}, 0),
    ],
)
def test_a_server_rewind_the_laptop_has_not_pulled_holds_back_its_push(
    tmp_path: Path,
    laptop_cut: int | None,
    server_cut: int,
    expected: dict[str, list[str]],
    sent_before: int,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, entries = await lesson(laptop, "A", "B", "C")
            await sync_cycle(laptop, server)
            if laptop_cut is not None:
                await rewind(laptop, sid, entries[laptop_cut].entry_id, "r-laptop")
            await add(laptop, sid, "L")
            await pull(laptop, server)
            if sent_before:
                await push(laptop, server, limit=1, batches=sent_before)
            await rewind(server, sid, entries[server_cut].entry_id, "r-server")
            await add(server, sid, "S")
            await push(laptop, server, limit=1)
            assert (await timelines(server))["Lesson"][-1] == "S"
            assert await laptop.sync.count_pending_push() > 0
            titled = {f"Lesson{label}": words for label, words in expected.items()}
            assert await assert_converged(laptop, server) == titled

    asyncio.run(run())


@pytest.mark.parametrize("laptop_rewinds", [False, True])
@pytest.mark.parametrize("server_cut", [0, 1])
def test_a_side_rewind_the_laptop_has_not_pulled_holds_back_its_push(
    tmp_path: Path, laptop_rewinds: bool, server_cut: int
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [first] = await lesson(laptop, "One")
            thread = SideThread(id="a", anchor=SideAnchor(entry_id=first.entry_id))
            asked = [SideExchange(role="user", text=t) for t in ("Q1", "Q2")]
            here, there = (SideChatsStore(p.database) for p in (laptop, server))
            for exchange in asked:
                await here.append(sid, thread, exchange)
            await sync_cycle(laptop, server)

            def cut(start: int) -> RemovedContent:
                return RemovedContent(
                    side_exchanges=[f"a:{e.id}" for e in asked[start:]]
                )

            if laptop_rewinds:
                await RewindsStore(laptop.database).apply("r-laptop", sid, cut(1))
            await here.append(sid, thread, SideExchange(role="user", text="L"))
            await pull(laptop, server)
            await RewindsStore(server.database).apply("r-server", sid, cut(server_cut))
            await there.append(sid, thread, SideExchange(role="user", text="S"))
            await push(laptop, server)
            await assert_converged(laptop, server)
            by_title = {s.title: s.id for s in await laptop.sessions.list()}
            assert set(by_title) == {"Lesson", "Lesson (Conflict copy)"}
            kept = [e.text for e in asked]
            assert await side_texts(laptop, sid) == [[*kept[:server_cut], "S"]]
            copy = by_title["Lesson (Conflict copy)"]
            own = kept[:1] if laptop_rewinds else kept
            assert await side_texts(laptop, copy) == [[*own, "L"]]

    asyncio.run(run())


def test_a_held_back_session_does_not_hold_back_another(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, [_, second] = await lesson(laptop, "One", "Two")
            other = await laptop.sessions.create("Other")
            await sync_cycle(laptop, server)
            await add(laptop, sid, "Held")
            await laptop.entries.append(other.id, [UserEntry(text="Sent")])
            await pull(laptop, server)
            await rewind(server, sid, second.entry_id, "r1")
            await push(laptop, server)
            assert await timelines(server) == {"Lesson": ["One"], "Other": ["Sent"]}
            assert (await assert_converged(laptop, server))["Other"] == ["Sent"]

    asyncio.run(run())


def test_work_for_a_lesson_deleted_after_the_pull_is_kept_in_a_copy(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "One")
            await sync_cycle(laptop, server)
            await add(laptop, sid, "Offline")
            await pull(laptop, server)
            await server.sessions.delete(sid)
            await push(laptop, server)
            expected = {"Lesson (Laptop copy)": ["One", "Offline"]}
            assert await assert_converged(laptop, server) == expected

    asyncio.run(run())


@pytest.mark.parametrize("lost", ["request", "response"])
def test_the_app_converges_when_a_push_meets_a_rewind_or_loses_its_response(
    tmp_path: Path, lost: str
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            service = laptop_app.state.sync_service
            await service.configure("http://server.local", token)
            laptop, server = (
                Peer(laptop_app.state.database),
                Peer(server_app.state.database),
            )
            sid, [_, second, third] = await lesson(laptop, "A", "B", "C")
            await service.sync_now()
            await rewind(laptop, sid, third.entry_id, "r-laptop")
            await add(laptop, sid, "L")
            app, armed = httpx2.ASGITransport(app=server_app), [True]

            async def handle(request: httpx2.Request) -> httpx2.Response:
                if request.url.path != "/api/sync/push" or not armed:
                    return await app.handle_async_request(request)
                armed.clear()
                if lost == "response":
                    await app.handle_async_request(request)
                    await add(server, sid, "S")
                    raise httpx2.ReadError("connection lost", request=request)
                await rewind(server, sid, second.entry_id, "r-server")
                await add(server, sid, "S")
                return await app.handle_async_request(request)

            service._client_factory = lambda: httpx2.AsyncClient(
                transport=httpx2.MockTransport(handle), trust_env=False
            )
            first = await service.sync_now()
            assert first.status == ("offline" if lost == "response" else "idle")
            for _ in range(2):
                await service.sync_now()
            assert await service.sync_store.count_pending_push() == 0
            expected = (
                {"Lesson": ["A", "B", "L", "S"]}
                if lost == "response"
                else {"Lesson": ["A", "S"], "Lesson (Laptop copy)": ["A", "B", "L"]}
            )
            assert await timelines(laptop) == await timelines(server) == expected

    asyncio.run(run())


@pytest.mark.parametrize("pulled_first", [False, True])
@pytest.mark.parametrize("more_work", [False, True])
@pytest.mark.parametrize(
    "marker", ["settings-proposal-outcome", "graph-proposal-outcome"]
)
def test_a_local_decision_stays_with_its_card_when_the_server_replaced_later_history(
    tmp_path: Path,
    pulled_first: bool,
    more_work: bool,
    marker: Literal["settings-proposal-outcome", "graph-proposal-outcome"],
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "A")
            card, second = proposal_result(), UserEntry(text="B")
            await laptop.entries.append(sid, [card, second])
            await sync_cycle(laptop, server)
            outcome = decided()
            outcome.marker_type = marker
            await laptop.entries.append(sid, [outcome])
            if more_work:
                await add(laptop, sid, "L")
            if pulled_first:
                await pull(laptop, server)
            await rewind(server, sid, second.entry_id, "r1")
            [replacement] = await add(server, sid, "S")
            if pulled_first:
                await push(laptop, server)
            copies = {"Lesson (Laptop copy)": ["A", "B", "L"]} if more_work else {}
            timeline = await assert_converged(laptop, server)
            assert timeline == {"Lesson": ["A", "S"], **copies}
            ids = [entry.entry_id for entry in await server.entries.list(sid)]
            assert ids[1:] == [card.entry_id, replacement.entry_id, outcome.entry_id]

    asyncio.run(run())


def test_the_server_decision_on_a_card_wins_over_an_unpushed_one(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "A")
            await laptop.entries.append(sid, [proposal_result()])
            await sync_cycle(laptop, server)
            for peer, content in ((laptop, "dismissed"), (server, "applied")):
                outcome = decided().model_copy(
                    update={"entry_id": "outcome", "content": content}
                )
                await peer.entries.append(sid, [outcome])
            assert set(await assert_converged(laptop, server)) == {
                "Lesson",
                "Lesson (Laptop copy)",
            }
            last = (await laptop.entries.list(sid))[-1]
            assert isinstance(last, MarkerEntry) and last.content == "applied"

    asyncio.run(run())


def test_conflict_copy_shares_execution_but_cancels_and_rewinds_independently(
    tmp_path: Path,
):
    from verstehen.store.usage import UsageRecord, UsageStore

    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "Start")
            jobs = JobsStore(laptop.database)
            dispatch = AssistantEntry(
                parts=[
                    ToolCallPart(
                        tool_call_id="job-call", tool_name="research", arguments={}
                    )
                ]
            )
            await laptop.entries.append(sid, [dispatch])
            job = await jobs.create(sid, "research", "job-call", {})
            await sync_cycle(laptop, server)

            await add(laptop, sid, "Laptop continuation")
            await add(server, sid, "Server continuation")
            await sync_cycle(laptop, server)
            [copy] = [
                session for session in await laptop.sessions.list() if session.id != sid
            ]
            assert (await jobs.list(copy.id))[0].id == job.id

            original = await jobs.get(job.id, sid)
            assert original and await jobs.cancel(original)
            assert (await jobs.list(sid))[0].activity == "aborted"
            assert (await jobs.list(copy.id))[0].status == "running"
            await UsageStore(laptop.database).append(
                UsageRecord(
                    request_id="recorded-attempt-step",
                    session_id=sid,
                    role="researcher",
                    account="fake",
                    model="fake",
                    input_tokens=7,
                    output_tokens=2,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    reasoning_tokens=0,
                    job_id=job.id,
                    job_attempt=job.attempt,
                )
            )
            assert await jobs.update_running(
                job.id,
                JobPatch(
                    status="done",
                    result={"brief": "Shared result"},
                    delivery=JobDelivery(kind="result", status="pending"),
                ),
                worker=job,
            )
            await sync_cycle(laptop, server)

            remote_jobs = JobsStore(server.database)
            assert (await remote_jobs.pending_deliveries(copy.id))[0].result == {
                "brief": "Shared result"
            }
            cancelled = (await remote_jobs.pending_deliveries(sid))[0]
            assert cancelled.delivery and cancelled.delivery.kind == "abort"
            assert len(await UsageStore(server.database).list(sid)) == 1
            assert await UsageStore(server.database).list(copy.id) == []

            assert await laptop.sessions.delete(sid)
            await sync_cycle(laptop, server)
            assert len(await UsageStore(server.database).list(copy.id)) == 1
            assert await remote_jobs.get(job.id, sid) is None
            assert (await remote_jobs.list(copy.id))[0].status == "done"

            copied_dispatch = next(
                entry
                for entry in await laptop.entries.list(copy.id)
                if isinstance(entry, AssistantEntry)
            )
            await rewind(laptop, copy.id, copied_dispatch.entry_id, "copy-rewind")
            await sync_cycle(laptop, server)
            assert await remote_jobs.list(copy.id) == []

    asyncio.run(run())


def test_stale_synced_progress_and_terminal_results_cannot_replace_the_new_attempt(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "Start")
            local_jobs = JobsStore(laptop.database)
            remote_jobs = JobsStore(server.database)
            job = await local_jobs.create(sid, "research", "job-call", {})
            await sync_cycle(laptop, server)
            server_id = await server.sync.device_id()
            assert await remote_jobs.advance_attempt(job, server_id, "replacement")
            assert await remote_jobs.update_running(
                job.id,
                JobPatch(
                    status="error",
                    activity="replacement failed",
                    error="failed",
                    delivery=JobDelivery(kind="failure", status="pending"),
                ),
            )
            assert await local_jobs.update_running(
                job.id, JobPatch(activity="stale progress"), worker=job
            )
            assert await local_jobs.update_running(
                job.id,
                JobPatch(status="done", result={"brief": "Old result"}),
                worker=job,
            )
            # Push first to exercise stale writes against a replacement already on the server.
            await push(laptop, server)
            await pull(laptop, server)
            for jobs in (local_jobs, remote_jobs):
                saved = await jobs.get(job.id)
                assert (
                    saved and saved.attempt == 2 and saved.owner_device_id == server_id
                )
                assert (
                    saved.status == "error" and saved.activity == "replacement failed"
                )
                assert saved.result is None

    asyncio.run(run())


def test_a_rewound_dispatch_rejects_a_job_link_the_rewinding_peer_never_saw(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "Start")
            dispatch = AssistantEntry(
                parts=[
                    ToolCallPart(
                        tool_call_id="late-call", tool_name="research", arguments={}
                    )
                ]
            )
            await laptop.entries.append(sid, [dispatch])
            await sync_cycle(laptop, server)
            jobs = JobsStore(server.database)
            job = await jobs.create(sid, "research", "late-call", {})
            changes, _, _ = await server.sync.list_changes_since(0)
            [link] = [change for change in changes if change.entity == "session_job"]

            await rewind(laptop, sid, dispatch.entry_id, "discard-before-link")
            await push(laptop, server)
            assert await jobs.get(job.id, sid) is None
            applied, skipped, _, _ = await server.sync.apply_server_push(
                [link], origin_device_id="late-peer"
            )
            assert (applied, skipped) == (0, 1)
            assert await jobs.get(job.id, sid) is None
            changes, _, _ = await server.sync.list_changes_since(0)
            assert link.entity_id not in {change.entity_id for change in changes}

    asyncio.run(run())


def test_peer_pulling_between_job_and_link_batches_catches_up_without_fk_error(
    tmp_path: Path,
):
    from verstehen.store.database import open_database
    from verstehen.store.migrate import migrate

    async def run() -> None:
        async with two_peers(tmp_path) as (laptop_a, server):
            peer_b_dir = tmp_path / "laptop_b"
            peer_b_dir.mkdir()
            async with open_database(peer_b_dir / "verstehen.db") as db_b:
                await migrate(db_b)
                laptop_b = Peer(db_b)
                # Build an initial snapshot on laptop A where the job lands in batch 1
                # and its session_job link lands in batch 2.
                sid, _ = await lesson(laptop_a, "Start")
                jobs_a = JobsStore(laptop_a.database)
                job = await jobs_a.create(
                    sid, "research", "call-split", {"question": "Split batch?"}
                )
                await jobs_a.update(
                    job.id,
                    JobPatch(
                        status="done",
                        activity="finished",
                        result={"brief": "Split result"},
                        delivery=JobDelivery(kind="result", status="pending"),
                    ),
                )
                await laptop_a.entries.append(
                    sid, [UserEntry(text=f"Msg {i}") for i in range(6)]
                )
                # Rebuild clean dependency-ordered snapshot: session, entries..., session_job, job.
                await laptop_a.sync.clear_config()
                await laptop_a.sync.seed_initial_snapshot()

                # Push batch 1 so session_job arrives, while job waits for batch 2.
                laptop_a_id = await laptop_a.sync.device_id()
                pending = await laptop_a.sync.list_pending_push()
                ents = [c.entity for c in pending]
                cut = ents.index("job")
                assert "session_job" in ents[:cut]
                batch1 = pending[:cut]
                _, _, _, summary1 = await server.sync.apply_server_push(
                    batch1, origin_device_id=laptop_a_id, pulled_seq=0
                )
                await laptop_a.sync.mark_pushed_and_reconcile(
                    batch1, summary1.accepted_changes
                )

                # Laptop B pulls between batch 1 and batch 2, receiving session_job without job.
                await pull(laptop_b, server)
                state_b = await laptop_b.sync.read_state()
                assert state_b.last_pulled_seq >= 2
                assert await JobsStore(laptop_b.database).get(job.id) is None

                # Laptop A pushes the remaining batch containing job.
                await push(laptop_a, server)

                # Laptop B catches up without error and sees the job result.
                await pull(laptop_b, server)
                synced_job = await JobsStore(laptop_b.database).get(job.id, sid)
                assert synced_job is not None
                assert synced_job.result == {"brief": "Split result"}

    asyncio.run(run())


def test_rewinding_dispatch_deletes_unlinked_job_redacts_logs_and_keeps_usage(
    tmp_path: Path,
):
    from verstehen.store.usage import UsageRecord, UsageStore

    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, _ = await lesson(laptop, "Start")
            jobs = JobsStore(laptop.database)
            secret_q = "Secret rewound question?"
            secret_brief = "Secret rewound brief"
            job = await jobs.create(
                sid, "research", "call-secret", {"question": secret_q}
            )
            await jobs.update(
                job.id,
                JobPatch(
                    status="done",
                    activity="finished",
                    result={"brief": secret_brief},
                    delivery=JobDelivery(kind="result", status="pending"),
                ),
            )
            await UsageStore(laptop.database).append(
                UsageRecord(
                    request_id=f"{job.id}:1",
                    session_id=sid,
                    role="researcher",
                    account="fake",
                    model="fake",
                    input_tokens=120,
                    output_tokens=45,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    reasoning_tokens=0,
                    job_id=job.id,
                    job_attempt=1,
                )
            )
            dispatch = AssistantEntry(
                parts=[
                    ToolCallPart(
                        tool_call_id="call-secret",
                        tool_name="research",
                        arguments={"question": secret_q},
                    )
                ]
            )
            await laptop.entries.append(sid, [dispatch])
            await sync_cycle(laptop, server)

            # Capture raw job and link sync rows before rewind to test late replay.
            pre_changes, _, _ = await server.sync.list_changes_since(0)
            job_change = [
                c for c in pre_changes if c.entity == "job" and c.entity_id == job.id
            ][-1]
            link_change = [
                c
                for c in pre_changes
                if c.entity == "session_job" and c.payload["job_id"] == job.id
            ][-1]

            await rewind(laptop, sid, dispatch.entry_id, "r-secret")
            await sync_cycle(laptop, server)

            for peer in (laptop, server):
                async with peer.database.read() as connection:
                    assert not await connection.execute_fetchall(
                        "SELECT 1 FROM jobs WHERE id = ?", (job.id,)
                    )
                    log_rows = await connection.execute_fetchall(
                        "SELECT payload FROM sync_log WHERE entity = 'job' AND entity_id = ?",
                        (job.id,),
                    )
                    assert log_rows
                    assert all(row[0] == "{}" for row in log_rows)
                    all_payloads = await connection.execute_fetchall(
                        "SELECT payload FROM sync_log WHERE payload LIKE ? OR payload LIKE ?",
                        (f"%{secret_q}%", f"%{secret_brief}%"),
                    )
                    assert not all_payloads
                usage = await UsageStore(peer.database).list(sid)
                assert [u.request_id for u in usage] == [f"{job.id}:1"]

            # Late/replayed job and link rows must neither resurrect content nor fail FK.
            late_job = job_change.model_copy(update={"origin_seq": 9001})
            late_link = link_change.model_copy(update={"origin_seq": 9002})
            applied, skipped, _, _ = await server.sync.apply_server_push(
                [late_job, late_link], origin_device_id="late-peer"
            )
            assert (applied, skipped) == (0, 2)
            async with server.database.read() as connection:
                assert not await connection.execute_fetchall(
                    "SELECT 1 FROM jobs WHERE id = ?", (job.id,)
                )
                assert not await connection.execute_fetchall(
                    "SELECT payload FROM sync_log WHERE payload LIKE ? OR payload LIKE ?",
                    (f"%{secret_q}%", f"%{secret_brief}%"),
                )

    asyncio.run(run())


def test_deleting_lesson_prunes_exclusive_job_but_keeps_shared_link_on_both_peers(
    tmp_path: Path,
):
    from verstehen.store.jobs import JobLink, log_job_link
    from verstehen.store.usage import UsageRecord, UsageStore

    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            s1, _ = await lesson(laptop, "Lesson 1")
            s2, _ = await lesson(laptop, "Lesson 2")
            jobs = JobsStore(laptop.database)
            exclusive = await jobs.create(
                s1, "research", "call-excl", {"question": "Exclusive secret?"}
            )
            shared = await jobs.create(
                s1, "research", "call-shared", {"question": "Shared kept?"}
            )
            shared_link = JobLink(
                id=f"{s2}:{shared.id}",
                session_id=s2,
                job_id=shared.id,
                tool_call_id="call-shared",
            )
            async with laptop.database.transaction() as connection:
                await connection.execute(
                    "INSERT INTO session_jobs (id, session_id, job_id, tool_call_id) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        shared_link.id,
                        shared_link.session_id,
                        shared_link.job_id,
                        shared_link.tool_call_id,
                    ),
                )
                await log_job_link(connection, shared_link)
            await UsageStore(laptop.database).append(
                UsageRecord(
                    request_id=f"{shared.id}:1",
                    session_id=s1,
                    role="researcher",
                    account="fake",
                    model="fake",
                    input_tokens=50,
                    output_tokens=20,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    reasoning_tokens=0,
                    job_id=shared.id,
                    job_attempt=1,
                )
            )
            await sync_cycle(laptop, server)

            assert await laptop.sessions.delete(s1)
            await sync_cycle(laptop, server)

            for peer in (laptop, server):
                async with peer.database.read() as connection:
                    assert not await connection.execute_fetchall(
                        "SELECT 1 FROM jobs WHERE id = ?", (exclusive.id,)
                    )
                    excl_logs = await connection.execute_fetchall(
                        "SELECT payload FROM sync_log WHERE entity = 'job' AND entity_id = ?",
                        (exclusive.id,),
                    )
                    assert excl_logs and all(row[0] == "{}" for row in excl_logs)
                    assert await connection.execute_fetchall(
                        "SELECT 1 FROM jobs WHERE id = ?", (shared.id,)
                    )
                kept = await JobsStore(peer.database).get(shared.id, s2)
                assert kept is not None and kept.input == {"question": "Shared kept?"}
                usage = await UsageStore(peer.database).list(s2)
                assert [u.request_id for u in usage] == [f"{shared.id}:1"]

    asyncio.run(run())
