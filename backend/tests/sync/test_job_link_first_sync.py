import asyncio
import hashlib
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import httpx2
import pytest

from backend.tests.sync.test_rewind_sync import (
    Peer,
    add,
    lesson,
    pull,
    push,
    rewind,
    sync_cycle,
    two_peers,
)
from backend.tests.sync.test_sync import two_backends
from verstehen.store.database import open_database
from verstehen.store.entries import AssistantEntry, ToolCallPart
from verstehen.store.jobs import JobDelivery, JobPatch, JobsStore
from verstehen.store.migrate import migrate
from verstehen.store.usage import UsageRecord, UsageStore
from verstehen.sync.images import save_verified_image

DONE = JobPatch(
    status="done",
    activity="finished",
    result={"brief": "RESULT"},
    delivery=JobDelivery(kind="result", status="pending"),
)


@asynccontextmanager
async def third_peer(tmp_path: Path, name: str = "peer_b.db"):
    async with open_database(tmp_path / name) as database:
        await migrate(database)
        yield Peer(database)


async def create_job_lesson(peer: Peer, *, done: bool = True):
    sid, _ = await lesson(peer, "Start")
    jobs = JobsStore(peer.database)
    dispatch = AssistantEntry(
        parts=[
            ToolCallPart(
                tool_call_id="call-1",
                tool_name="research",
                arguments={"question": "Q"},
            )
        ]
    )
    job = await jobs.create(sid, "research", "call-1", {"question": "Q"})
    await peer.entries.append(sid, [dispatch])
    if done:
        await jobs.update(job.id, DONE)
    return sid, dispatch, job


async def remove_dispatch(
    peer: Peer, how: Literal["delete", "rewind"], sid: str, dispatch: AssistantEntry
) -> None:
    if how == "delete":
        assert await peer.sessions.delete(sid)
    else:
        await rewind(peer, sid, dispatch.entry_id, "r1")


async def linked_job_views(peer: Peer, job_id: str) -> list[tuple[str, str, str]]:
    async with peer.database.read() as connection:
        rows = await connection.execute_fetchall(
            "SELECT s.title, j.status, j.result FROM session_jobs l "
            "JOIN jobs j ON j.id = l.job_id JOIN sessions s ON s.id = l.session_id "
            "WHERE l.job_id = ? ORDER BY s.title",
            (job_id,),
        )
        tombstones = await connection.execute_fetchall(
            "SELECT 1 FROM sync_tombstones WHERE entity = 'job'"
        )
    assert not tombstones
    return [(str(r[0]), str(r[1]), str(r[2])) for r in rows]


@pytest.mark.parametrize("how", ["delete", "rewind"])
@pytest.mark.parametrize("third_kind", ["fresh", "behind", "current"])
def test_conflict_copy_revives_shared_job_for_third_device(
    tmp_path: Path,
    how: Literal["delete", "rewind"],
    third_kind: Literal["fresh", "behind", "current"],
):
    async def run() -> None:
        async with (
            two_peers(tmp_path) as (laptop_a, server),
            third_peer(tmp_path) as laptop_b,
        ):
            sid, dispatch, job = await create_job_lesson(laptop_a)
            await sync_cycle(laptop_a, server)
            if third_kind != "fresh":
                await pull(laptop_b, server)
            await remove_dispatch(server, how, sid, dispatch)
            if third_kind == "current":
                await pull(laptop_b, server)
            await add(laptop_a, sid, "Offline")
            for _ in range(3):
                await sync_cycle(laptop_a, server)
            await pull(laptop_b, server)
            await pull(laptop_b, server)

            for peer in (laptop_a, server, laptop_b):
                links = await linked_job_views(peer, job.id)
                assert len(links) == 1
                assert links[0][1] == "done"
                assert "RESULT" in links[0][2]

    asyncio.run(run())


@pytest.mark.parametrize("how", ["delete", "rewind"])
@pytest.mark.parametrize("third_kind", ["none", "fresh", "current"])
def test_split_push_between_link_and_job_revives_shared_job(
    tmp_path: Path,
    how: Literal["delete", "rewind"],
    third_kind: Literal["none", "fresh", "current"],
):
    async def run() -> None:
        async with (
            two_peers(tmp_path) as (laptop_a, server),
            third_peer(tmp_path) as laptop_b,
        ):
            sid, dispatch, job = await create_job_lesson(laptop_a)
            await sync_cycle(laptop_a, server)
            if third_kind == "current":
                await pull(laptop_b, server)
            await remove_dispatch(server, how, sid, dispatch)
            if third_kind == "current":
                await pull(laptop_b, server)
            await add(laptop_a, sid, "Offline")
            await pull(laptop_a, server)

            pending = await laptop_a.sync.list_pending_push()
            entities = [change.entity for change in pending]
            link_idx = entities.index("session_job")
            job_idx = entities.index("job")
            assert link_idx < job_idx
            await push(laptop_a, server, limit=job_idx, batches=1)
            await push(laptop_a, server)
            for _ in range(3):
                await sync_cycle(laptop_a, server)

            peers = [laptop_a, server]
            if third_kind != "none":
                await pull(laptop_b, server)
                peers.append(laptop_b)
            for peer in peers:
                links = await linked_job_views(peer, job.id)
                assert len(links) == 1
                assert links[0][1] == "done"
                assert "RESULT" in links[0][2]

    asyncio.run(run())


def test_split_pull_between_link_and_job_delivers_conflict_copy_job(tmp_path: Path):
    async def run() -> None:
        async with two_peers(tmp_path) as (laptop, server):
            sid, dispatch, job = await create_job_lesson(laptop)
            await sync_cycle(laptop, server)
            await rewind(laptop, sid, dispatch.entry_id, "r1")
            await add(server, sid, "Phone continued")
            await sync_cycle(laptop, server)

            since = (await laptop.sync.read_state()).last_pulled_seq
            device = await laptop.sync.device_id()
            rows, _, _ = await server.sync.list_changes_since(
                since, exclude_device_id=device
            )
            entities = [change.entity for change in rows]
            link_idx = entities.index("session_job")
            job_idx = entities.index("job")
            assert link_idx < job_idx

            for limit in (job_idx, 500):
                since = (await laptop.sync.read_state()).last_pulled_seq
                page, latest, _ = await server.sync.list_changes_since(
                    since, exclude_device_id=device, limit=limit
                )
                accepted = await server.sync.list_accepted(device, since, latest)
                await laptop.sync.apply_pulled_changes(
                    page, advance_pulled_seq=latest, accepted=accepted
                )

            for peer in (laptop, server):
                links = await linked_job_views(peer, job.id)
                assert len(links) == 1
                assert links[0][1] == "done"
                assert "RESULT" in links[0][2]

    asyncio.run(run())


def test_offline_job_finish_then_rewind_converges_over_http(tmp_path: Path):
    """Laptop finishes a job and rewinds past it offline while the phone continued."""

    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            laptop = Peer(laptop_app.state.database)
            server = Peer(server_app.state.database)
            sid, dispatch, job = await create_job_lesson(laptop, done=False)
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle", state.last_error

            await JobsStore(laptop.database).update(job.id, DONE)
            await rewind(laptop, sid, dispatch.entry_id, "r1")
            await add(server, sid, "Phone continued")
            for _ in range(4):
                state = await laptop_app.state.sync_service.sync_now()
                assert state.status == "idle", state.last_error

            await add(laptop, sid, "Later laptop work")
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle", state.last_error
            assert await laptop.sync.count_pending_push() == 0

    asyncio.run(run())


def test_fresh_laptop_syncs_revived_job_over_http(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            fresh = Peer(laptop_app.state.database)
            server = Peer(server_app.state.database)
            async with third_peer(tmp_path, "old.db") as old:
                sid, _, job = await create_job_lesson(old)
                await sync_cycle(old, server)
                await server.sessions.delete(sid)
                await add(old, sid, "Offline")
                for _ in range(3):
                    await sync_cycle(old, server)

            await laptop_app.state.sync_service.configure("http://server.local", token)
            for _ in range(3):
                state = await laptop_app.state.sync_service.sync_now()
                assert state.status == "idle", state.last_error
            links = await linked_job_views(fresh, job.id)
            assert len(links) == 1
            assert "RESULT" in links[0][2]

    asyncio.run(run())


@pytest.mark.parametrize("how", ["delete", "rewind"])
def test_late_job_result_stays_deleted_and_usage_counts_once(
    tmp_path: Path, how: Literal["delete", "rewind"]
):
    """A late result pushed after deletion or rewind is emptied and usage counts once."""

    async def run() -> None:
        async with (
            two_peers(tmp_path) as (laptop_a, server),
            third_peer(tmp_path) as laptop_b,
        ):
            sid, dispatch, job = await create_job_lesson(laptop_a, done=False)
            await sync_cycle(laptop_a, server)
            await pull(laptop_b, server)
            await remove_dispatch(server, how, sid, dispatch)

            await JobsStore(laptop_a.database).update(job.id, DONE)
            await UsageStore(laptop_a.database).append(
                UsageRecord(
                    request_id=f"{job.id}:1",
                    session_id=sid,
                    role="researcher",
                    account="fake",
                    model="fake",
                    input_tokens=1,
                    output_tokens=1,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    reasoning_tokens=0,
                    job_id=job.id,
                    job_attempt=1,
                )
            )
            await push(laptop_a, server)
            async with server.database.read() as connection:
                leaked = list(
                    await connection.execute_fetchall(
                        "SELECT entity FROM sync_log WHERE payload LIKE '%RESULT%'"
                    )
                ) + list(await connection.execute_fetchall("SELECT id FROM jobs"))
            assert leaked == []

            for _ in range(2):
                await sync_cycle(laptop_a, server)
                await pull(laptop_b, server)
            for peer in (laptop_a, server, laptop_b):
                assert await linked_job_views(peer, job.id) == []
                async with peer.database.read() as connection:
                    [count] = await connection.execute_fetchall(
                        "SELECT COUNT(*) FROM usage"
                    )
                    assert count[0] == 1

    asyncio.run(run())


def test_revived_visual_job_reuploads_image_blob_for_server_and_fresh_peer(
    tmp_path: Path,
):
    """Reviving a Visual job via conflict copy re-uploads its image blob after server deletion."""
    image_bytes = b"\x89PNG\r\n\x1a\n" + b"visual-revival-blob"
    digest = hashlib.sha256(image_bytes).hexdigest()

    async def run() -> None:
        pair1 = tmp_path / "pair1"
        pair1.mkdir()
        async with two_backends(pair1) as (
            server_app,
            laptop_app,
            token,
        ):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            laptop = Peer(laptop_app.state.database)
            server = Peer(server_app.state.database)

            sid, _ = await lesson(laptop, "Visual lesson")
            save_verified_image(laptop_app.state.data_dir, digest, "png", image_bytes)
            jobs = JobsStore(laptop.database)
            job = await jobs.create(sid, "visual", "call-vis", {"prompt": "Diagram"})
            await jobs.update(
                job.id,
                JobPatch(
                    status="done",
                    activity="finished",
                    result={
                        "title": "Wave",
                        "image": {
                            "sha256": digest,
                            "extension": "png",
                            "mime_type": "image/png",
                            "width": 100,
                            "height": 100,
                        },
                    },
                    delivery=JobDelivery(kind="result", status="pending"),
                ),
            )
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle", state.last_error
            server_blob = server_app.state.data_dir / "images" / f"{digest}.png"
            assert server_blob.is_file()

            # Server deletes the session and removes the unreferenced blob.
            assert await server.sessions.delete(sid)
            server_blob.unlink()
            assert not server_blob.exists()

            # Laptop continues offline, then syncs; conflict copy revives job and re-uploads blob.
            await add(laptop, sid, "Offline visual note")
            for _ in range(3):
                state = await laptop_app.state.sync_service.sync_now()
                assert state.status == "idle", state.last_error

            assert server_blob.is_file()
            assert server_blob.read_bytes() == image_bytes
            links = await linked_job_views(server, job.id)
            assert len(links) == 1
            assert digest in links[0][2]

            # A fresh laptop pulling from the server receives both the revived job and its blob.
            _, fresh_token = await server_app.state.devices_store.create("Fresh laptop")
            pair2 = tmp_path / "pair2"
            pair2.mkdir()
            async with two_backends(pair2) as (
                _,
                fresh_app,
                _,
            ):
                transport = httpx2.ASGITransport(app=server_app)
                fresh_app.state.sync_service._client_factory = lambda: (
                    httpx2.AsyncClient(transport=transport, trust_env=False)
                )
                await fresh_app.state.sync_service.configure(
                    "http://server.local", fresh_token
                )
                state = await fresh_app.state.sync_service.sync_now()
                assert state.status == "idle", state.last_error
                fresh_blob = fresh_app.state.data_dir / "images" / f"{digest}.png"
                assert fresh_blob.is_file()
                assert fresh_blob.read_bytes() == image_bytes
                fresh_links = await linked_job_views(
                    Peer(fresh_app.state.database), job.id
                )
                assert len(fresh_links) == 1
                assert digest in fresh_links[0][2]

    asyncio.run(run())


def test_link_without_job_row_tolerated_by_readers_and_announces_on_arrival(
    tmp_path: Path,
):
    """Readers tolerate a session_jobs link before its job arrives, and arrival announces it."""

    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            server = Peer(server_app.state.database)
            laptop = Peer(laptop_app.state.database)
            sid, dispatch, job = await create_job_lesson(server)
            await UsageStore(server.database).append(
                UsageRecord(
                    request_id=f"{job.id}:1",
                    session_id=sid,
                    role="researcher",
                    account="fake",
                    model="fake",
                    input_tokens=5,
                    output_tokens=3,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    reasoning_tokens=0,
                    job_id=job.id,
                    job_attempt=1,
                )
            )

            rows, _, _ = await server.sync.list_changes_since(0)
            entities = [change.entity for change in rows]
            job_idx = entities.index("job")
            assert "session_job" in entities[:job_idx]

            # Pull batch 1: session + entry + session_job + usage, without the job row.
            batch1 = [c for c in rows if c.entity != "job"]
            batch2 = [c for c in rows if c.entity == "job"]
            await laptop.sync.apply_pulled_changes(
                batch1, advance_pulled_seq=batch1[-1].change_seq
            )

            laptop_jobs = JobsStore(laptop.database)
            assert await laptop_jobs.list(sid) == []
            assert await laptop_jobs.get(job.id, sid) is None
            assert await laptop_jobs.running(sid) == []
            assert await laptop_jobs.pending_deliveries(sid) == []
            assert await laptop_jobs.sessions(job.id) == [sid]
            assert not await laptop_jobs.cancel(job)
            assert not await laptop_jobs.advance_attempt(job, "laptop", "restart")
            assert len(await UsageStore(laptop.database).list(sid)) == 1
            listed = await laptop_app.state.job_service.list(sid)
            assert not isinstance(listed, Exception)
            assert listed.jobs == []

            # Forking a session that has a link without its job row must not crash.
            await add(laptop, sid, "Offline before job arrives")
            await add(server, sid, "Server reply")

            # Pull batch 2: job row arrives and emits jobs-changed for every linked session.
            summary = await laptop.sync.apply_pulled_changes(
                batch2, advance_pulled_seq=batch2[-1].change_seq
            )
            assert sid in summary.jobs_changed
            arrived = await laptop_jobs.get(job.id, sid)
            assert arrived is not None and arrived.result == {"brief": "RESULT"}
            assert [j.id for j in await laptop_jobs.pending_deliveries(sid)] == [job.id]

    asyncio.run(run())


def test_busy_session_defers_job_on_push_and_split_pull_without_dropping(
    tmp_path: Path,
):
    """A busy session defers incoming jobs on push and split pull until it becomes idle."""
    from verstehen.session.runtime import TurnRun

    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            server = Peer(server_app.state.database)
            laptop = Peer(laptop_app.state.database)

            # Part A: busy session on server defers pushed link and job without acknowledging them.
            sid_push, _, job_push = await create_job_lesson(laptop)
            pending_push = await laptop.sync.list_pending_push()
            laptop_id = await laptop.sync.device_id()
            _, _, _, deferred_summary = await server.sync.apply_server_push(
                pending_push,
                origin_device_id=laptop_id,
                busy_sessions={sid_push},
            )
            assert sid_push in deferred_summary.deferred_session_ids
            assert deferred_summary.accepted_changes == []
            assert await JobsStore(server.database).get(job_push.id, sid_push) is None

            # Once idle, normal sync delivers both link and job.
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle", state.last_error
            assert (
                await JobsStore(server.database).get(job_push.id, sid_push) is not None
            )

            # Part B: busy session on laptop across a split pull (page 1 = link, page 2 = job).
            sid_pull, _, job_pull = await create_job_lesson(server)
            runtime = laptop_app.state.runtimes.get(sid_pull)
            runtime.run = TurnRun()
            try:
                since = (await laptop.sync.read_state()).last_pulled_seq
                laptop_dev = await laptop.sync.device_id()
                rows, _, _ = await server.sync.list_changes_since(
                    since, exclude_device_id=laptop_dev
                )
                job_idx = [c.entity for c in rows].index("job")
                assert "session_job" in [c.entity for c in rows[:job_idx]]

                # Serve page 1 (ending before job) and page 2 (containing job) via mock pull.
                orig_transport = httpx2.ASGITransport(app=server_app)
                page_calls = 0

                async def split_pull(request: httpx2.Request) -> httpx2.Response:
                    nonlocal page_calls
                    if request.url.path == "/api/sync/pull":
                        page_calls += 1
                        if page_calls == 1:
                            p1 = rows[:job_idx]
                            return httpx2.Response(
                                200,
                                json={
                                    "changes": [c.model_dump(mode="json") for c in p1],
                                    "accepted_changes": [],
                                    "latest_seq": p1[-1].change_seq,
                                    "schema_version": await server.sync.schema_version(),
                                    "has_more": True,
                                },
                            )
                        if page_calls == 2:
                            p2 = rows[job_idx:]
                            return httpx2.Response(
                                200,
                                json={
                                    "changes": [c.model_dump(mode="json") for c in p2],
                                    "accepted_changes": [],
                                    "latest_seq": p2[-1].change_seq,
                                    "schema_version": await server.sync.schema_version(),
                                    "has_more": False,
                                },
                            )
                    return await orig_transport.handle_async_request(request)

                laptop_app.state.sync_service._client_factory = lambda: (
                    httpx2.AsyncClient(
                        transport=httpx2.MockTransport(split_pull), trust_env=False
                    )
                )
                state = await laptop_app.state.sync_service.sync_now()
                assert state.status == "idle", state.last_error
                assert (
                    await JobsStore(laptop.database).get(job_pull.id, sid_pull) is None
                )
                first_pull_seq = next(
                    c.change_seq for c in rows if c.session_id == sid_pull
                )
                assert (await laptop.sync.read_state()).last_pulled_seq < first_pull_seq
            finally:
                runtime.run = None

            flushed = await laptop_app.state.sync_service.flush_deferred(sid_pull)
            assert flushed > 0
            arrived = await JobsStore(laptop.database).get(job_pull.id, sid_pull)
            assert arrived is not None and arrived.result == {"brief": "RESULT"}

    asyncio.run(run())
