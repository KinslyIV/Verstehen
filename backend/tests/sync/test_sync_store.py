import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from verstehen.store.artifact_views import ArtifactViewsStore
from verstehen.store.database import Database, open_database
from verstehen.store.entries import EntriesStore, MarkerEntry, UserEntry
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
    state = await laptop.sync.read_state()
    changes, latest_seq, _ = await server.sync.list_changes_since(
        state.last_pulled_seq, exclude_device_id=state.device_id
    )
    await laptop.sync.apply_pulled_changes(changes, advance_pulled_seq=latest_seq)
    pending = await laptop.sync.list_pending_push()
    *_, summary = await server.sync.apply_server_push(
        pending, origin_device_id=state.device_id
    )
    await laptop.sync.mark_pushed_and_reconcile(pending, summary.accepted_changes)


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
                delivery=JobDelivery(kind="result", status="delivered"),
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
                assert fork_job.id != job.id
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
