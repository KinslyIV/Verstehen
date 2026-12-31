import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from verstehen.sidechat.delivery import side_conversation_entries
from verstehen.store.artifact_views import ArtifactViewsStore
from verstehen.store.database import Database, open_database
from verstehen.store.entries import (
    LOCAL_ONLY_SYNC_PLACEHOLDER,
    EntriesStore,
    MarkerEntry,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.jobs import JobDelivery, JobPatch, JobsStore
from verstehen.store.migrate import migrate
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import ModelPick, SettingsStore
from verstehen.store.side_chats import (
    SideAnchor,
    SideChatsStore,
    SideExchange,
    SideThread,
)
from verstehen.store.sync import (
    InvalidSyncPayloadError,
    SyncChange,
    SyncStore,
    validate_inbound_change,
)
from verstehen.store.usage import UsageRecord, UsageStore


class Peer:
    def __init__(self, database: Database):
        self.database = database
        self.sync = SyncStore(database)
        self.sessions = SessionsStore(database)
        self.entries = EntriesStore(database)


@asynccontextmanager
async def two_peers(tmp_path: Path):
    async with (
        open_database(tmp_path / "laptop.db") as laptop,
        open_database(tmp_path / "server.db") as server,
    ):
        await migrate(laptop)
        await migrate(server)
        yield Peer(laptop), Peer(server)


async def sync_cycle(laptop: Peer, server: Peer) -> None:
    await pull(laptop, server)
    await push(laptop, server)


async def pull(laptop: Peer, server: Peer) -> None:
    state = await laptop.sync.read_state()
    changes, latest_seq, _ = await server.sync.list_changes_since(
        state.last_pulled_seq, exclude_device_id=state.device_id
    )
    accepted = await server.sync.list_accepted(
        state.device_id, state.last_pulled_seq, latest_seq
    )
    await laptop.sync.apply_pulled_changes(
        changes, advance_pulled_seq=latest_seq, accepted=accepted
    )


async def push(
    laptop: Peer, server: Peer, *, limit: int = 500, batches: int | None = None
) -> None:
    """The push half of a cycle, in batches like the app; a conflict waits for the next pull."""
    deferred: set[str] = set()
    state = await laptop.sync.read_state()
    while pending := await laptop.sync.list_pending_push(
        exclude_sessions=deferred, limit=limit
    ):
        *_, summary = await server.sync.apply_server_push(
            pending,
            origin_device_id=state.device_id,
            pulled_seq=state.last_pulled_seq,
        )
        await laptop.sync.mark_pushed_and_reconcile(pending, summary.accepted_changes)
        deferred |= set(summary.deferred_session_ids)
        if batches is not None and (batches := batches - 1) == 0:
            return


async def view(peer: Peer) -> dict:
    return {
        s.id: (s.title, s.model_pick, await peer.entries.list(s.id))
        for s in await peer.sessions.list()
    }


def texts(entries: list) -> list[str]:
    return [e.text for e in entries if isinstance(e, UserEntry)]


def usage(session_id: str, request_id: str) -> UsageRecord:
    return UsageRecord(
        request_id=request_id,
        session_id=session_id,
        role="teacher",
        account="chatgpt:acc",
        model="gpt-5",
        input_tokens=1,
        output_tokens=2,
        cache_read_tokens=0,
        cache_write_tokens=0,
        reasoning_tokens=0,
    )


def test_concurrent_edits_fork_the_laptop_timeline_with_its_data_and_converge(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            session = await laptop.sessions.create("Rich")
            sid = session.id
            jobs = JobsStore(laptop.database)
            job = await jobs.create(sid, "research", "tc-1", {"q": "a"})
            done = JobPatch(
                status="done",
                activity="done",
                result={"summary": "ok"},
                delivery=JobDelivery(kind="result", status="pending"),
            )
            await jobs.update(job.id, done)
            user = UserEntry(text="Base")
            marker = MarkerEntry(
                marker_type="subagent-steer", content="done", details={"job_id": job.id}
            )
            await laptop.entries.append(sid, [user, marker])
            await ArtifactViewsStore(laptop.database).set(sid, user.entry_id, True)
            anchor = SideAnchor(entry_id=user.entry_id, block_text="q")
            await SideChatsStore(laptop.database).append(
                sid,
                SideThread(id="thread-1", anchor=anchor),
                SideExchange(role="user", text="Side", quotes=["q"]),
            )
            await UsageStore(laptop.database).append(usage(sid, "req-base"))
            await SettingsStore(laptop.database).set("quizzing", "free")

            assert await laptop.sync.seed_initial_snapshot() > 0
            await sync_cycle(laptop, server)
            assert await view(server) == await view(laptop)
            assert await SettingsStore(server.database).get("quizzing") == "free"
            # A baseline row left by an older version must not affect the fork.
            async with laptop.database.transaction() as connection:
                await connection.execute(
                    "INSERT INTO sync_session_baseline (session_id, payload) "
                    'VALUES (?, \'{"title": "Stale"}\')',
                    (sid,),
                )

            pick = ModelPick(account="chatgpt:laptop", model="gpt-5")
            await laptop.sessions.rename(sid, "Vectors")
            await laptop.sessions.update(sid, pick=pick)
            await laptop.entries.append(sid, [UserEntry(text="Laptop")])
            await UsageStore(laptop.database).append(usage(sid, "req-offline"))
            await SettingsStore(laptop.database).set("quizzing", "choice")
            await server.sessions.rename(sid, "Matrices")
            await server.entries.append(sid, [UserEntry(text="Server")])
            idle = await laptop.sync.list_pending_push(exclude_sessions={sid})
            assert [c.entity for c in idle] == ["setting"]
            await sync_cycle(laptop, server)
            await sync_cycle(laptop, server)

            converged = await view(laptop)
            assert converged == await view(server)
            (fork_id,) = converged.keys() - {sid}
            title, model, entries = converged[sid]
            assert (title, model, texts(entries)) == (
                "Vectors",
                pick,
                ["Base", "Server"],
            )
            title, model, entries = converged[fork_id]
            assert (title, model) == ("Vectors (Laptop copy)", pick)
            assert texts(entries) == ["Base", "Laptop"]
            assert await laptop.sync.count_pending_push() == 0

            entry_ids = {e.entry_id for e in entries}
            assert not entry_ids & {user.entry_id, marker.entry_id}
            (fork_marker,) = [e for e in entries if isinstance(e, MarkerEntry)]
            for peer in (laptop, server):
                (fork_job,) = await JobsStore(peer.database).list(fork_id)
                assert fork_marker.details == {"job_id": fork_job.id}
                assert fork_job.id == job.id and fork_job.session_id == fork_id
                assert fork_job.delivery and fork_job.delivery.status == "delivered"
                original = await JobsStore(peer.database).get(job.id, sid)
                assert (
                    original
                    and original.delivery
                    and original.delivery.status == "delivered"
                )
                assert fork_job.result == {"summary": "ok"}
                (thread,) = await SideChatsStore(peer.database).list(fork_id)
                assert thread.id != "thread-1"
                assert thread.anchor.entry_id == entries[0].entry_id
                assert [m.text for m in thread.messages] == ["Side"]
                views = await ArtifactViewsStore(peer.database).list(fork_id)
                assert views == {entries[0].entry_id: True}
                for owner, request_id in ((fork_id, "req-offline"), (sid, "req-base")):
                    records = await UsageStore(peer.database).list(owner)
                    assert [u.request_id for u in records] == [request_id]

            await sync_cycle(laptop, server)
            assert await view(laptop) == await view(server) == converged

    asyncio.run(run())


async def shared(peer: Peer, session_id: str) -> dict[str, tuple[bool, list[str]]]:
    threads = await SideChatsStore(peer.database).list(session_id)
    return {t.id: (t.share_with_tutor, [m.text for m in t.messages]) for t in threads}


async def add_side_thread(peer: Peer, session_id: str, id: str, share: bool) -> None:
    thread = SideThread(id=id, anchor=SideAnchor(entry_id="e"), share_with_tutor=share)
    question = SideExchange(role="user", text="Why?")
    await SideChatsStore(peer.database).append(session_id, thread, question)


def test_send_to_main_syncs_with_the_thread_and_the_last_toggle_wins(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid = (await laptop.sessions.create("Side")).id
            await add_side_thread(laptop, sid, "off", False)
            await add_side_thread(laptop, sid, "on", True)
            await sync_cycle(laptop, server)
            assert await shared(server, sid) == {
                "off": (False, ["Why?"]),
                "on": (True, ["Why?"]),
            }
            on_laptop = SideChatsStore(laptop.database)
            on_server = SideChatsStore(server.database)
            await on_laptop.set_share_with_tutor(sid, "off", True)
            await sync_cycle(laptop, server)
            assert (await shared(server, sid))["off"][0] is True

            await on_laptop.set_share_with_tutor(sid, "on", False)
            await on_server.set_share_with_tutor(sid, "on", False)
            await on_server.set_share_with_tutor(sid, "on", True)
            await sync_cycle(laptop, server)
            assert await shared(laptop, sid) == await shared(server, sid)
            assert (await shared(laptop, sid))["on"][0] is False

    asyncio.run(run())


def test_a_toggle_made_while_the_thread_is_being_pushed_is_not_undone(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid = (await laptop.sessions.create("Side")).id
            await add_side_thread(laptop, sid, "t", True)
            pending = await laptop.sync.list_pending_push()
            *_, summary = await server.sync.apply_server_push(
                pending, origin_device_id=await laptop.sync.device_id()
            )
            await SideChatsStore(laptop.database).set_share_with_tutor(sid, "t", False)
            await laptop.sync.mark_pushed_and_reconcile(
                pending, summary.accepted_changes
            )
            assert (await shared(laptop, sid))["t"][0] is False
            await sync_cycle(laptop, server)
            assert (await shared(server, sid))["t"][0] is False

    asyncio.run(run())


def test_a_fork_keeps_synced_side_threads_whose_send_to_main_changed_offline(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid = (await laptop.sessions.create("Side")).id
            await add_side_thread(laptop, sid, "synced", True)
            await sync_cycle(laptop, server)
            await SideChatsStore(laptop.database).set_share_with_tutor(
                sid, "synced", False
            )
            await add_side_thread(laptop, sid, "offline", False)
            await laptop.entries.append(sid, [UserEntry(text="Laptop")])
            await server.entries.append(sid, [UserEntry(text="Server")])
            await sync_cycle(laptop, server)
            await sync_cycle(laptop, server)

            (fork_id,) = {s.id for s in await laptop.sessions.list()} - {sid}
            for peer in (laptop, server):
                assert await shared(peer, sid) == {"synced": (False, ["Why?"])}
                copies = (await shared(peer, fork_id)).values()
                assert list(copies) == [(False, ["Why?"])] * 2
            assert await laptop.sync.count_pending_push() == 0

    asyncio.run(run())


def test_a_pull_does_not_overwrite_an_unpushed_side_thread_toggle(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid = (await laptop.sessions.create("Side")).id
            await add_side_thread(laptop, sid, "t", True)
            await sync_cycle(laptop, server)

            await SideChatsStore(laptop.database).set_share_with_tutor(sid, "t", False)
            await SideChatsStore(server.database).set_share_with_tutor(sid, "t", False)
            await SideChatsStore(server.database).set_share_with_tutor(sid, "t", True)

            state = await laptop.sync.read_state()
            pulled, cursor, _ = await server.sync.list_changes_since(
                state.last_pulled_seq, exclude_device_id=state.device_id
            )
            await laptop.sync.apply_pulled_changes(pulled, advance_pulled_seq=cursor)
            assert (await shared(laptop, sid))["t"][0] is False

    asyncio.run(run())


def test_a_forked_side_thread_does_not_redeliver_previously_delivered_exchanges(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid = (await laptop.sessions.create("Side")).id
            await add_side_thread(laptop, sid, "t", True)
            threads = await SideChatsStore(laptop.database).list(sid)
            markers = side_conversation_entries([], threads)
            assert len(markers) == 1
            await laptop.entries.append(sid, [*markers])
            await sync_cycle(laptop, server)

            await laptop.entries.append(sid, [UserEntry(text="Laptop")])
            await server.entries.append(sid, [UserEntry(text="Server")])
            await sync_cycle(laptop, server)

            (fork_id,) = {s.id for s in await laptop.sessions.list()} - {sid}
            fork_entries = await laptop.entries.list(fork_id)
            fork_threads = await SideChatsStore(laptop.database).list(fork_id)
            assert len(fork_threads) == 1
            assert side_conversation_entries(fork_entries, fork_threads) == []

    asyncio.run(run())


def test_a_side_thread_from_before_the_toggle_is_sent_to_main(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid = (await laptop.sessions.create("Side")).id
            await add_side_thread(laptop, sid, "t", False)
            pending = await laptop.sync.list_pending_push()
            for change in pending:
                change.payload.pop("share_with_tutor", None)
            await server.sync.apply_server_push(
                pending, origin_device_id=await laptop.sync.device_id()
            )
            assert (await shared(server, sid))["t"][0] is True

    asyncio.run(run())


def test_a_remote_delete_leaves_only_the_forked_copy_on_every_peer(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            session = await laptop.sessions.create("Doomed")
            await laptop.entries.append(session.id, [UserEntry(text="Base")])
            await sync_cycle(laptop, server)

            await server.sessions.delete(session.id)
            await laptop.sessions.rename(session.id, "Renamed offline")
            await laptop.entries.append(session.id, [UserEntry(text="Offline")])
            await sync_cycle(laptop, server)
            await sync_cycle(laptop, server)

            converged = await view(laptop)
            assert converged == await view(server)
            ((title, _, entries),) = converged.values()
            assert title == "Renamed offline (Laptop copy)"
            assert texts(entries) == ["Base", "Offline"]
            assert await laptop.sync.count_pending_push() == 0

    asyncio.run(run())


def test_a_fork_keeps_local_only_text_here_and_sends_only_the_placeholder(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            session = await laptop.sessions.create("Chat", kind="chat")
            await laptop.entries.append(session.id, [UserEntry(text="Base")])
            await sync_cycle(laptop, server)

            await server.entries.append(session.id, [UserEntry(text="Elsewhere")])
            result = ToolResultEntry(
                tool_call_id="c1",
                tool_name="read_session",
                text="private code prose",
                details={"local_only": True},
            )
            await laptop.entries.append(session.id, [result])
            await sync_cycle(laptop, server)
            await sync_cycle(laptop, server)

            async def results(peer: Peer) -> list[tuple[str, object]]:
                return [
                    (entry.text, entry.details)
                    for saved in await peer.sessions.list()
                    for entry in await peer.entries.list(saved.id)
                    if isinstance(entry, ToolResultEntry)
                ]

            assert len(await laptop.sessions.list()) == 2
            assert await results(laptop) == [
                ("private code prose", {"local_only": True})
            ]
            assert await results(server) == [
                (LOCAL_ONLY_SYNC_PLACEHOLDER, {"local_only": True})
            ]

    asyncio.run(run())


def test_session_archive_and_restore_sync_between_peers(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            session = await laptop.sessions.create("Calculus")
            await sync_cycle(laptop, server)

            await laptop.sessions.update(session.id, archived=True)
            await sync_cycle(laptop, server)
            on_server = await server.sessions.get(session.id)
            assert on_server is not None and on_server.archived is True

            await server.sessions.update(session.id, archived=False)
            await sync_cycle(laptop, server)
            on_laptop = await laptop.sessions.get(session.id)
            assert on_laptop is not None and on_laptop.archived is False

    asyncio.run(run())


ENTRY = {"session_id": "s1", "entry_id": "e1", "kind": "user", "created_at": "t"}
JOB = {"id": "j1", "session_id": "s1", "kind": "research", "tool_call_id": "tc"}
JOB |= {"status": "done", "activity": "", "created_at": "t", "updated_at": "t"}


@pytest.mark.parametrize(
    ("entity", "op", "payload"),
    [
        ("nonsense", "upsert", {}),
        ("entry", "delete", {"entry_id": "e1"}),
        ("session", "delete", {"id": ""}),
        ("setting", "upsert", {"key": "quizzing", "value": None}),
        ("setting", "upsert", {"key": "agent.prompts", "value": {"a.md": "yes"}}),
        ("prompt_override", "upsert", {"path": "../a.md", "content": "x"}),
        ("prompt_override", "upsert", {"path": "a.md", "content": 1}),
        ("graph_nodes", "upsert", {"sync_id": "n1", "payload": "[1]"}),
        ("graph_source_placement", "upsert", {"id": "p", "payload": "{bad"}),
        ("entry", "upsert", {**ENTRY, "payload": {}}),
        ("job", "upsert", {**JOB, "input": '{"q": 1}'}),
    ],
)
def test_malformed_inbound_changes_are_refused(entity, op, payload):
    change = SyncChange(
        change_seq=1,
        entity=entity,
        op=op,
        entity_id="x",
        payload=payload,
        origin_device_id="dev",
        origin_seq=1,
        created_at="t",
    )
    with pytest.raises(InvalidSyncPayloadError):
        validate_inbound_change(change)
