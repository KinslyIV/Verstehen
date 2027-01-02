import asyncio
import hashlib
import json
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2
import pytest

from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.graph.merge import EmissionStats
from verstehen.session.events import Notification
from verstehen.session.runtime import TurnRun
from verstehen.store.artifact_views import ArtifactViewsStore
from verstehen.store.code_sessions import CodeSessionsStore
from verstehen.store.database import Database
from verstehen.store.entries import (
    AssistantEntry,
    EntriesStore,
    FileReference,
    MarkerEntry,
    TextPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.graph import (
    GraphChain,
    GraphNode,
    GraphStore,
    Position,
    SourcePlacement,
)
from verstehen.store.jobs import JobDelivery, JobPatch, JobsStore
from verstehen.store.session_files import AttachedPath, SessionFilesStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import (
    FileAccessSettings,
    ModelPick,
    ModelSlots,
    SettingsStore,
    TerminalSettings,
)
from verstehen.store.settings import (
    Settings as AppSettings,
)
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
from verstehen.sync.images import save_verified_image
from verstehen.sync.prompts import apply_prompt_change
from verstehen.teaching.practice.state import new_thinking_message


@asynccontextmanager
async def two_backends(tmp_path: Path, *, scripts: tuple[Path, Path] | None = None):
    """Spin up a real server FastAPI app and laptop FastAPI app wired via ASGITransport."""
    server_dir = tmp_path / "server"
    laptop_dir = tmp_path / "laptop"
    server_dir.mkdir()
    laptop_dir.mkdir()

    server_app = create_app(
        Settings(
            data_dir=server_dir,
            server=True,
            host="127.0.0.1",
            fake_model_script=scripts[0] if scripts else None,
        )
    )
    laptop_app = create_app(
        Settings(
            data_dir=laptop_dir,
            server=False,
            fake_model_script=scripts[1] if scripts else None,
        )
    )

    async with server_app.router.lifespan_context(server_app):
        async with laptop_app.router.lifespan_context(laptop_app):
            # Cancel laptop background loops so tests drive sync_now() deterministically.
            await laptop_app.state.sync_service.close()
            laptop_app.state.sync_service._client_factory = lambda: httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                trust_env=False,
            )
            _, token = await server_app.state.devices_store.create("Laptop")
            yield server_app, laptop_app, token


def test_two_way_sync_all_entities_images_and_prompts(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)

            l_db = laptop_app.state.database
            s_db = server_app.state.database

            # 1. Laptop creates session, entries (with image), side chat, settled & running jobs,
            #    artifact view, usage, graph data, synced & local-only settings, and a prompt override.
            l_sessions = SessionsStore(l_db)
            l_entries = EntriesStore(l_db)
            l_side = SideChatsStore(l_db)
            l_jobs = JobsStore(l_db)
            l_views = ArtifactViewsStore(l_db)
            l_usage = UsageStore(l_db)
            l_graph = GraphStore(l_db)
            l_settings = SettingsStore(l_db)

            session = await l_sessions.create("Quantum Mechanics")
            chat_session = await l_sessions.create("General Chat", kind="chat")
            img_bytes = b"\x89PNG\r\n\x1a\nfake-png-payload-for-sync"
            img_sha = hashlib.sha256(img_bytes).hexdigest()
            save_verified_image(laptop_app.state.data_dir, img_sha, "png", img_bytes)

            user_entry = UserEntry(text="Explain wave-particle duality.")
            tool_entry = ToolResultEntry(
                tool_call_id="call-img-1",
                tool_name="show_image",
                text="Shown image",
                details={"sha256": img_sha, "mime_type": "image/png"},
            )
            await l_entries.append(session.id, [user_entry, tool_entry])
            await l_views.set(session.id, tool_entry.entry_id, True)

            thread = SideThread(
                id="st-1",
                anchor=SideAnchor(entry_id=user_entry.entry_id, block_text="wave"),
            )
            exchange = SideExchange(role="user", text="Quick side question?")
            await l_side.append(session.id, thread, exchange)

            running_job = await l_jobs.create(
                session.id, "research", "tc-run", {"q": "a"}
            )
            done_job = await l_jobs.create(
                session.id, "research", "tc-done", {"q": "b"}
            )
            await l_jobs.update(
                done_job.id,
                JobPatch(
                    status="done",
                    activity="done",
                    result={"summary": "found it"},
                    delivery=JobDelivery(kind="result", status="pending"),
                ),
            )

            await l_entries.append(
                session.id,
                [
                    MarkerEntry(
                        marker_type="subagent-steer",
                        content="found it",
                        details={"job_id": done_job.id},
                    )
                ],
            )

            await l_usage.append(
                UsageRecord(
                    request_id="req-1",
                    session_id=session.id,
                    role="teacher",
                    account="chatgpt:acc-1",
                    model="gpt-5",
                    input_tokens=100,
                    output_tokens=50,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    reasoning_tokens=10,
                )
            )

            async with l_graph.transaction() as ledger:
                ledger.nodes.append(
                    GraphNode(id="n1", name="Wave", statement="Particles act as waves")
                )
                ledger.chains.append(
                    GraphChain(id="c1", premises=["n1"], conclusion="n1")
                )
                ledger.positions["n1"] = Position(x=12.5, y=34.0)
                ledger.organization.placements[session.id] = SourcePlacement(
                    name="Physics"
                )

            await l_settings.write(
                AppSettings(
                    quizzing="free",
                    compaction_limit=64_000,
                    models=ModelSlots(
                        strong=ModelPick(account="chatgpt:local-only", model="gpt-5")
                    ),
                    file_access=FileAccessSettings(
                        restricted=True, folders=["/home/secret/laptop-docs"]
                    ),
                    demo_browser="/usr/bin/local-chromium",
                    terminal=TerminalSettings(font_family="Laptop Mono", font_size=20),
                )
            )
            await l_settings.set("agent.prompts", {"system-prompt.md": True})

            prompt_file = (
                laptop_app.state.data_dir / "prompts" / "teacher" / "10-custom.md"
            )
            prompt_file.parent.mkdir(parents=True, exist_ok=True)
            prompt_file.write_text("# Custom laptop prompt\n", encoding="utf-8")

            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"
            assert state.last_error is None

            # Verify server received everything synced, image blob, and prompt override.
            s_sessions = SessionsStore(s_db)
            s_entries = EntriesStore(s_db)
            s_side = SideChatsStore(s_db)
            s_jobs = JobsStore(s_db)
            s_views = ArtifactViewsStore(s_db)
            s_usage = UsageStore(s_db)
            s_graph = GraphStore(s_db)
            s_settings = SettingsStore(s_db)

            synced_session = await s_sessions.get(session.id)
            assert synced_session is not None
            assert synced_session.title == "Quantum Mechanics"
            synced_chat = await s_sessions.get(chat_session.id)
            assert synced_chat is not None
            assert (synced_chat.title, synced_chat.kind) == ("General Chat", "chat")
            assert len(await s_entries.list(session.id)) == 3
            assert (await s_views.list(session.id)) == {tool_entry.entry_id: True}
            assert len(await s_side.list(session.id)) == 1
            assert len((await s_side.list(session.id))[0].messages) == 1

            # Both running and settled jobs retain the laptop execution owner.
            synced_running = await s_jobs.get(running_job.id)
            assert synced_running is not None and synced_running.status == "running"
            assert synced_running.owner_device_id == running_job.owner_device_id
            synced_job = await s_jobs.get(done_job.id)
            assert synced_job is not None
            assert synced_job.status == "done"
            assert synced_job.owner_device_id == state.device_id

            assert len(await s_usage.list(session.id)) == 1
            s_ledger = await s_graph.read()
            assert [n.id for n in s_ledger.nodes] == ["n1"]
            assert [c.id for c in s_ledger.chains] == ["c1"]
            assert s_ledger.positions["n1"] == Position(x=12.5, y=34.0)
            assert s_ledger.organization.placements[session.id].name == "Physics"

            # Verify image blob exists on server.
            server_img = server_app.state.data_dir / "images" / f"{img_sha}.png"
            assert server_img.read_bytes() == img_bytes

            # Verify prompt override exists on server.
            server_prompt = (
                server_app.state.data_dir / "prompts" / "teacher" / "10-custom.md"
            )
            assert (
                server_prompt.read_text(encoding="utf-8") == "# Custom laptop prompt\n"
            )

            # Verify synced settings arrived, while local-only settings NEVER leaked!
            srv_cfg = await s_settings.read()
            assert srv_cfg.quizzing == "free"
            assert srv_cfg.compaction_limit == 64_000
            assert await s_settings.get("agent.prompts") == {"system-prompt.md": True}
            assert srv_cfg.models.strong is None
            assert srv_cfg.file_access.folders == []
            assert srv_cfg.demo_browser is None
            assert srv_cfg.terminal == TerminalSettings()

            # 2. Reverse direction: server adds an assistant reply with a new image and renames session.
            srv_img_bytes = b"\xff\xd8\xff\xe0server-jpeg-bytes"
            srv_img_sha = hashlib.sha256(srv_img_bytes).hexdigest()
            save_verified_image(
                server_app.state.data_dir, srv_img_sha, "jpeg", srv_img_bytes
            )
            await s_sessions.rename(session.id, "Quantum Mechanics II")
            await s_entries.append(
                session.id,
                [
                    AssistantEntry(parts=[TextPart(text="Server reply")]),
                    ToolResultEntry(
                        tool_call_id="call-img-2",
                        tool_name="show_image",
                        text="Server image",
                        details={"sha256": srv_img_sha, "mime_type": "image/jpeg"},
                    ),
                ],
            )
            server_prompt.write_text("# Updated on server\n", encoding="utf-8")

            await laptop_app.state.sync_service.sync_now()

            updated_session = await l_sessions.get(session.id)
            assert updated_session is not None
            assert updated_session.title == "Quantum Mechanics II"
            assert len(await l_entries.list(session.id)) == 5
            assert (
                laptop_app.state.data_dir / "images" / f"{srv_img_sha}.jpeg"
            ).read_bytes() == srv_img_bytes
            assert prompt_file.read_text(encoding="utf-8") == "# Updated on server\n"

            # Sync-applied writes must NOT echo back into laptop's pending push queue.
            assert await laptop_app.state.sync_store.count_pending_push() == 0

    asyncio.run(run())


def test_initial_snapshot_backfills_preexisting_data(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            l_db = laptop_app.state.database
            # Simulate pre-migration rows inserted directly without sync_log entries.
            async with l_db.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('pre-1', 'Pre-existing', 'teach', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
                )
                entry = UserEntry(entry_id="pre-e1", text="Hello before sync")
                await conn.execute(
                    "INSERT INTO entries (session_id, seq, entry_id, kind, payload, created_at) "
                    "VALUES ('pre-1', 1, 'pre-e1', 'user', ?, '2026-01-01T00:00:00+00:00')",
                    (entry.model_dump_json(),),
                )
            assert await laptop_app.state.sync_store.count_pending_push() == 0

            await laptop_app.state.sync_service.configure("http://server.local", token)
            assert await laptop_app.state.sync_store.count_pending_push() >= 2

            await laptop_app.state.sync_service.sync_now()
            s_session = await SessionsStore(server_app.state.database).get("pre-1")
            assert s_session is not None
            assert s_session.title == "Pre-existing"
            s_entries = await EntriesStore(server_app.state.database).list("pre-1")
            assert [e.entry_id for e in s_entries] == ["pre-e1"]

    asyncio.run(run())


def test_duplicate_push_is_idempotent_and_offline_recovers(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_sessions = SessionsStore(laptop_app.state.database)
            l_entries = EntriesStore(laptop_app.state.database)
            session = await l_sessions.create("Flaky WiFi")
            await l_entries.append(session.id, [UserEntry(text="Msg 1")])

            # Simulate offline transport.
            def failing_client() -> httpx2.AsyncClient:
                def raise_err(req: httpx2.Request) -> httpx2.Response:
                    raise httpx2.ConnectError("offline", request=req)

                return httpx2.AsyncClient(transport=httpx2.MockTransport(raise_err))

            laptop_app.state.sync_service._client_factory = failing_client
            offline_state = await laptop_app.state.sync_service.sync_now()
            assert offline_state.status == "offline"
            assert await laptop_app.state.sync_store.count_pending_push() == 2

            # Restore transport and sync.
            laptop_app.state.sync_service._client_factory = lambda: httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                trust_env=False,
            )
            ok_state = await laptop_app.state.sync_service.sync_now()
            assert ok_state.status == "idle"
            assert (
                len(await EntriesStore(server_app.state.database).list(session.id)) == 1
            )

            # Force re-pushing the exact same changes (simulating lost ACK on flaky Wi-Fi).
            async with laptop_app.state.database.transaction() as conn:
                await conn.execute("UPDATE sync_log SET pushed = 0")
            await laptop_app.state.sync_store.update_state(last_pushed_seq=0)
            ok_state_2 = await laptop_app.state.sync_service.sync_now()
            assert ok_state_2.status == "idle"
            assert (
                len(await EntriesStore(server_app.state.database).list(session.id)) == 1
            )

    asyncio.run(run())


def test_schema_version_mismatch_pauses_with_update_required(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            # Bump server schema_migrations to simulate newer server.
            async with server_app.state.database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO schema_migrations VALUES (999, '0999_future.sql', '2026-11-22T00:00:00Z')"
                )
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "update_required"
            assert state.last_error is not None
            assert "999" in state.last_error

    asyncio.run(run())


def test_immediate_delete_propagation_and_tombstone_prevents_resurrection(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_sessions = SessionsStore(laptop_app.state.database)
            s_sessions = SessionsStore(server_app.state.database)

            session = await l_sessions.create("To Delete")
            await laptop_app.state.sync_service.sync_now()
            assert await s_sessions.get(session.id) is not None

            # Delete on server -> pulls tombstone to laptop.
            await s_sessions.delete(session.id)
            await laptop_app.state.sync_service.sync_now()
            assert await l_sessions.get(session.id) is None

            # Late stale upsert for the tombstoned session must not resurrect it.
            stale = SyncChange(
                change_seq=999,
                entity="session",
                op="upsert",
                entity_id=session.id,
                session_id=session.id,
                payload=session.model_dump(mode="json"),
                origin_device_id="other-device",
                origin_seq=1,
                created_at="2026-11-22T00:00:00Z",
            )
            summary = await laptop_app.state.sync_store.apply_pulled_changes([stale])
            assert summary.applied == 0
            assert await l_sessions.get(session.id) is None

    asyncio.run(run())


def test_active_turn_deferral_on_laptop_pull_and_server_push(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_sessions = SessionsStore(laptop_app.state.database)
            s_entries = EntriesStore(server_app.state.database)
            l_entries = EntriesStore(laptop_app.state.database)

            s_busy = await l_sessions.create("Busy Session")
            s_idle = await l_sessions.create("Idle Session")
            await laptop_app.state.sync_service.sync_now()

            # 1. Laptop pull deferral: mark s_busy as having an active TurnRun on laptop.
            l_rt = laptop_app.state.runtimes.get(s_busy.id)
            l_rt.run = TurnRun()

            await s_entries.append(s_busy.id, [UserEntry(text="Remote while busy")])
            await s_entries.append(s_idle.id, [UserEntry(text="Remote while idle")])

            await laptop_app.state.sync_service.sync_now()
            assert len(await l_entries.list(s_idle.id)) == 1
            assert len(await l_entries.list(s_busy.id)) == 0
            assert laptop_app.state.sync_service.deferred_sessions == [s_busy.id]

            # Release laptop turn and flush deferred queue.
            l_rt.run = None
            flushed = await laptop_app.state.sync_service.flush_deferred(s_busy.id)
            assert flushed == 1
            assert len(await l_entries.list(s_busy.id)) == 1
            assert laptop_app.state.sync_service.deferred_sessions == []

            # 2. Server push deferral: mark s_busy as active on server while laptop pushes.
            s_rt = server_app.state.runtimes.get(s_busy.id)
            s_rt.run = TurnRun()
            await l_entries.append(
                s_busy.id, [UserEntry(text="Laptop while server busy")]
            )
            await l_entries.append(s_idle.id, [UserEntry(text="Laptop idle push")])

            await laptop_app.state.sync_service.sync_now()
            assert len(await s_entries.list(s_idle.id)) == 2
            assert len(await s_entries.list(s_busy.id)) == 1  # Not injected mid-turn!

            # Once server turn finishes, next sync pushes s_busy cleanly.
            s_rt.run = None
            await laptop_app.state.sync_service.sync_now()
            assert len(await s_entries.list(s_busy.id)) == 2

    asyncio.run(run())


def test_offline_same_session_divergence_forks_laptop_copy(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_sessions = SessionsStore(laptop_app.state.database)
            s_sessions = SessionsStore(server_app.state.database)
            l_entries = EntriesStore(laptop_app.state.database)
            s_entries = EntriesStore(server_app.state.database)

            session = await l_sessions.create("Linear Algebra")
            await l_entries.append(
                session.id,
                [
                    UserEntry(text="Base Q"),
                    AssistantEntry(parts=[TextPart(text="Base A")]),
                ],
            )
            await laptop_app.state.sync_service.sync_now()

            # Both sides diverge offline on the same session.
            await l_entries.append(session.id, [UserEntry(text="Laptop offline msg")])
            await s_entries.append(session.id, [UserEntry(text="Phone server msg")])

            await laptop_app.state.sync_service.sync_now()

            # Original session keeps server timeline on both sides.
            l_orig = await l_entries.list(session.id)
            s_orig = await s_entries.list(session.id)
            assert [e.text if isinstance(e, UserEntry) else "A" for e in l_orig] == [
                "Base Q",
                "A",
                "Phone server msg",
            ]
            assert [e.text if isinstance(e, UserEntry) else "A" for e in s_orig] == [
                "Base Q",
                "A",
                "Phone server msg",
            ]

            # Forked session "<Title> (Laptop copy)" exists on both sides with laptop branch.
            l_all = await l_sessions.list()
            s_all = await s_sessions.list()
            l_fork = next(s for s in l_all if s.title == "Linear Algebra (Laptop copy)")
            s_fork = next(s for s in s_all if s.title == "Linear Algebra (Laptop copy)")
            assert l_fork.id == s_fork.id
            l_fork_entries = await l_entries.list(l_fork.id)
            s_fork_entries = await s_entries.list(s_fork.id)
            assert [
                e.text if isinstance(e, UserEntry) else "A" for e in l_fork_entries
            ] == ["Base Q", "A", "Laptop offline msg"]
            assert [
                e.text if isinstance(e, UserEntry) else "A" for e in s_fork_entries
            ] == ["Base Q", "A", "Laptop offline msg"]

    asyncio.run(run())


def test_synced_jobs_can_deliver_locally_without_becoming_local_execution(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            s_sessions = SessionsStore(server_app.state.database)
            s_jobs = JobsStore(server_app.state.database)

            session = await s_sessions.create("Server Job Session")
            job = await s_jobs.create(session.id, "research", "tc-srv", {"q": "x"})
            await s_jobs.update(
                job.id,
                JobPatch(
                    status="done",
                    activity="done",
                    result={"summary": "ok"},
                    delivery=JobDelivery(kind="result", status="pending"),
                ),
            )
            await laptop_app.state.sync_service.sync_now()

            # A received result belongs to the lesson even though the other backend ran it.
            l_jobs = JobsStore(laptop_app.state.database)
            synced = await l_jobs.get(job.id)
            assert synced is not None
            laptop_device_id = await laptop_app.state.sync_store.device_id()
            assert synced.owner_device_id != laptop_device_id
            assert await l_jobs.unfinished(owner_device_id=laptop_device_id) == []
            assert await l_jobs.pending_deliveries(session.id) == [synced]

            # Notification with from_sync=True does not serialize from_sync into SSE JSON.
            notif = Notification(
                type="chats-changed", session_id=session.id, from_sync=True
            )
            dumped = notif.model_dump(exclude={"type"}, exclude_none=True)
            assert "from_sync" not in dumped

    asyncio.run(run())


def test_a_peer_before_the_code_stub_schema_is_refused_at_the_handshake(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            assert await server_app.state.sync_store.schema_version() >= 15
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                pushed = await client.post(
                    "/api/sync/push",
                    json={"device_id": "old", "schema_version": 14, "changes": []},
                )
                pulled = await client.get(
                    "/api/sync/pull", params={"since": 0, "schema_version": 14}
                )
            for refusal in (pushed, pulled):
                assert refusal.status_code == 409
                assert refusal.json()["code"] == "schema_mismatch"
                assert refusal.json()["client_schema_version"] == 14

    asyncio.run(run())


def test_a_peer_before_session_files_is_refused_at_the_handshake(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                pushed = await client.post(
                    "/api/sync/push",
                    json={"device_id": "old", "schema_version": 15, "changes": []},
                )
            assert pushed.status_code == 409
            assert pushed.json()["code"] == "schema_mismatch"

    asyncio.run(run())


def test_a_peer_before_the_custom_background_switch_is_refused_at_the_handshake(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            assert await server_app.state.sync_store.schema_version() >= 38
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                pushed = await client.post(
                    "/api/sync/push",
                    json={"device_id": "old", "schema_version": 37, "changes": []},
                )
            assert pushed.status_code == 409
            assert pushed.json()["code"] == "schema_mismatch"

    asyncio.run(run())


def test_a_peer_before_the_codex_background_switch_is_refused_at_the_handshake(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            assert await server_app.state.sync_store.schema_version() >= 25
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                pushed = await client.post(
                    "/api/sync/push",
                    json={"device_id": "old", "schema_version": 24, "changes": []},
                )
            assert pushed.status_code == 409
            assert pushed.json()["code"] == "schema_mismatch"

    asyncio.run(run())


def test_a_peer_before_the_session_tools_switch_is_refused_at_the_handshake(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            assert await server_app.state.sync_store.schema_version() >= 27
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                pushed = await client.post(
                    "/api/sync/push",
                    json={"device_id": "old", "schema_version": 26, "changes": []},
                )
            assert pushed.status_code == 409
            assert pushed.json()["code"] == "schema_mismatch"

    asyncio.run(run())


def test_references_sync_with_entries_and_session_files_stay_on_the_laptop(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            database = laptop_app.state.database
            session = await SessionsStore(database).create("Reading")
            files_store = SessionFilesStore(database)
            await files_store.save_attachments(
                session.id, [AttachedPath(path="/books", kind="folder")]
            )
            entry = UserEntry(
                text="Why?",
                references=[
                    FileReference(path="/books/a.pdf", name="a.pdf", page=3, quote="q")
                ],
            )
            await EntriesStore(database).append(session.id, [entry])
            assert "session_files" not in await logged_entities(database, session.id)

            await laptop_app.state.sync_service.sync_now()
            synced = await EntriesStore(server_app.state.database).list(session.id)
            assert synced == [entry]
            assert (
                await SessionFilesStore(server_app.state.database).get(session.id)
                is None
            )
            assert await logged_entities(server_app.state.database, session.id) == {
                "entry",
                "session",
            }

            await SessionsStore(database).delete(session.id)
            assert "session_files" not in await logged_entities(database, session.id)
            assert await files_store.get(session.id) is None

    asyncio.run(run())


def test_a_peer_on_schema_11_is_refused_at_the_handshake(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            assert await server_app.state.sync_store.schema_version() > 11
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                pushed = await client.post(
                    "/api/sync/push",
                    json={"device_id": "old", "schema_version": 11, "changes": []},
                )
                pulled = await client.get(
                    "/api/sync/pull", params={"since": 0, "schema_version": 11}
                )
            for refusal in (pushed, pulled):
                assert refusal.status_code == 409
                assert refusal.json()["code"] == "schema_mismatch"
                assert refusal.json()["client_schema_version"] == 11
            # The same refusal pauses a laptop that has not applied 0012.
            async with laptop_app.state.database.transaction() as conn:
                await conn.execute("DELETE FROM schema_migrations WHERE number > 11")
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "update_required"

    asyncio.run(run())


def test_sync_routes_auth_mode_gating_and_security(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            async with (
                httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=server_app),
                    base_url="http://127.0.0.1",
                ) as s_client,
                httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=laptop_app),
                    base_url="http://127.0.0.1",
                ) as l_client,
            ):
                # Server sync routes reject unauthenticated requests.
                assert (await s_client.get("/api/sync/pull")).status_code == 401
                assert (
                    await s_client.post(
                        "/api/sync/push",
                        json={"device_id": "x", "schema_version": 8, "changes": []},
                    )
                ).status_code == 401
                # Server mode rejects laptop-only /api/sync/now.
                assert (
                    await s_client.post(
                        "/api/sync/now", headers={"Authorization": f"Bearer {token}"}
                    )
                ).status_code == 404

                # Laptop mode rejects server-only sync routes.
                assert (await l_client.get("/api/sync/pull")).status_code == 404
                assert (
                    await l_client.post(
                        "/api/sync/push",
                        json={"device_id": "x", "schema_version": 8, "changes": []},
                    )
                ).status_code == 404

                # Unconfigured laptop status & /api/sync/now refusal.
                status_resp = await l_client.get("/api/sync/status")
                assert status_resp.status_code == 200
                assert status_resp.json()["enabled"] is False
                assert (await l_client.post("/api/sync/now")).status_code == 400

                # Forged non-allowlisted setting push is rejected/ignored by server.
                forged = SyncChange(
                    change_seq=1,
                    entity="setting",
                    op="upsert",
                    entity_id="file_access",
                    payload={
                        "key": "file_access",
                        "value": {"restricted": False, "folders": ["/etc"]},
                    },
                    origin_device_id="attacker",
                    origin_seq=1,
                    created_at="2026-11-22T00:00:00Z",
                )
                schema = await server_app.state.sync_store.schema_version()
                push_resp = await s_client.post(
                    "/api/sync/push",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "device_id": "attacker",
                        "schema_version": schema,
                        "changes": [forged.model_dump(mode="json")],
                    },
                )
                assert push_resp.status_code == 400
                assert push_resp.json()["code"] == "invalid_sync_payload"
                assert (
                    await SettingsStore(server_app.state.database).read_file_access()
                ).folders == []

                # Path traversal in prompt_override is rejected.
                bad_prompt = SyncChange(
                    change_seq=2,
                    entity="prompt_override",
                    op="upsert",
                    entity_id="../credentials.json",
                    payload={"path": "../credentials.json", "content": "pwned"},
                    origin_device_id="attacker",
                    origin_seq=2,
                    created_at="2026-11-22T00:00:00Z",
                )
                with pytest.raises(ValueError):
                    apply_prompt_change(tmp_path / "server", bad_prompt)

                # Image digest mismatch is rejected with 400.
                bad_hash = "0" * 64
                img_resp = await s_client.post(
                    f"/api/sync/images/{bad_hash}.png",
                    headers={"Authorization": f"Bearer {token}"},
                    content=b"wrong-content",
                )
                assert img_resp.status_code == 400

                # Valid JSON dump sanity check on /api/sync/status after configure.
                await laptop_app.state.sync_service.configure(
                    "http://server.local", token
                )
                configured = await l_client.get("/api/sync/status")
                assert configured.status_code == 200
                body = json.loads(configured.text)
                assert body["enabled"] is True
                assert body["server_url"] == "http://server.local"

                # Pull requires schema_version (missing -> 400 validation error).
                missing_schema = await s_client.get(
                    "/api/sync/pull",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert missing_schema.status_code == 400

    asyncio.run(run())


def test_concurrent_renames_converge_and_legacy_post_migration_backfill_succeeds(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            l_db = laptop_app.state.database
            s_db = server_app.state.database
            l_sessions = SessionsStore(l_db)
            s_sessions = SessionsStore(s_db)
            l_entries = EntriesStore(l_db)

            # Reproduce legacy session (pre-migration) + post-migration entry before configure().
            async with l_db.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('legacy-1', 'Legacy', 'teach', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')"
                )
            await l_entries.append("legacy-1", [UserEntry(text="Post-migration entry")])

            await laptop_app.state.sync_service.configure("http://server.local", token)
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"
            assert await s_sessions.get("legacy-1") is not None
            assert len(await EntriesStore(s_db).list("legacy-1")) == 1

            # Concurrent renames on laptop and server must converge on both sides.
            await s_sessions.rename("legacy-1", "Server rename")
            await l_sessions.rename("legacy-1", "Laptop rename")
            await laptop_app.state.sync_service.sync_now()
            await laptop_app.state.sync_service.sync_now()

            l_final = await l_sessions.get("legacy-1")
            s_final = await s_sessions.get("legacy-1")
            assert l_final is not None and s_final is not None
            assert l_final.title == s_final.title == "Laptop rename"

    asyncio.run(run())


def test_remote_delete_preserves_unpushed_laptop_work_and_missing_images_block_commit(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_sessions = SessionsStore(laptop_app.state.database)
            s_sessions = SessionsStore(server_app.state.database)
            l_entries = EntriesStore(laptop_app.state.database)

            session = await l_sessions.create("Keep Offline Work")
            await l_entries.append(session.id, [UserEntry(text="Synced base")])
            await laptop_app.state.sync_service.sync_now()

            # Server deletes session while laptop adds an offline entry.
            await s_sessions.delete(session.id)
            await l_entries.append(session.id, [UserEntry(text="Unsaved offline note")])

            await laptop_app.state.sync_service.sync_now()
            assert await l_sessions.get(session.id) is None
            forks = [
                s
                for s in await l_sessions.list()
                if s.title == "Keep Offline Work (Laptop copy)"
            ]
            assert len(forks) == 1
            assert len(await l_entries.list(forks[0].id)) == 2
            assert await s_sessions.get(forks[0].id) is not None

            # Server rejects push referencing an image blob that was not uploaded first.
            missing_sha = "a" * 64
            bad_entry = ToolResultEntry(
                tool_call_id="tc-missing-img",
                tool_name="show_image",
                text="Missing image",
                details={"sha256": missing_sha, "mime_type": "image/png"},
            )
            bad_change = SyncChange(
                change_seq=1,
                entity="entry",
                op="upsert",
                entity_id=bad_entry.entry_id,
                session_id=forks[0].id,
                payload={
                    "session_id": forks[0].id,
                    "entry_id": bad_entry.entry_id,
                    "kind": "tool_result",
                    "payload": json.loads(bad_entry.model_dump_json()),
                    "created_at": bad_entry.created_at.isoformat(),
                },
                origin_device_id="spoofed",
                origin_seq=999,
                created_at=bad_entry.created_at.isoformat(),
            )
            schema = await server_app.state.sync_store.schema_version()
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                base_url="http://127.0.0.1",
            ) as s_client:
                resp = await s_client.post(
                    "/api/sync/push",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "device_id": "laptop",
                        "schema_version": schema,
                        "changes": [bad_change.model_dump(mode="json")],
                    },
                )
                assert resp.status_code == 409
                assert resp.json()["code"] == "missing_images"

    asyncio.run(run())


def test_symlinked_prompts_root_is_rejected_and_graph_source_update_keeps_usage(
    tmp_path: Path,
):
    from verstehen.store.graph import NotesSource
    from verstehen.sync.prompts import scan_prompts

    async def run() -> None:
        # Symlinked prompts directory must be ignored/rejected.
        outside = tmp_path / "outside"
        outside.mkdir()
        (outside / "secret.md").write_text("secret", encoding="utf-8")
        fake_data = tmp_path / "fake_data"
        fake_data.mkdir()
        (fake_data / "prompts").symlink_to(outside)
        scan = scan_prompts(fake_data)
        assert scan.skipped_all is True
        assert scan.files == {}
        with pytest.raises(ValueError):
            apply_prompt_change(
                fake_data,
                SyncChange(
                    change_seq=1,
                    entity="prompt_override",
                    op="upsert",
                    entity_id="secret.md",
                    payload={"path": "secret.md", "content": "x"},
                    origin_device_id="dev",
                    origin_seq=1,
                    created_at="2026-11-22T00:00:00Z",
                ),
            )

        # Updating a graph source's metadata must NOT delete its usage on the peer.
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_graph = GraphStore(laptop_app.state.database)
            l_usage = UsageStore(laptop_app.state.database)
            s_usage = UsageStore(server_app.state.database)

            async with l_graph.transaction() as ledger:
                ledger.sources.append(
                    NotesSource(
                        id="src-1",
                        file_path="/notes/a.md",
                        imported_at="2026-11-22T00:00:00Z",
                    )
                )
            await l_usage.append(
                UsageRecord(
                    request_id="req-src-1",
                    session_id="src-1",
                    role="extractor",
                    account="chatgpt:a",
                    model="gpt-5",
                    input_tokens=10,
                    output_tokens=5,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    reasoning_tokens=0,
                )
            )
            await laptop_app.state.sync_service.sync_now()
            assert len(await s_usage.list("src-1")) == 1

            # Update source metadata (same logical id, new file_path).
            async with l_graph.transaction() as ledger:
                ledger.sources[0].file_path = "/notes/renamed.md"
            await laptop_app.state.sync_service.sync_now()
            assert len(await s_usage.list("src-1")) == 1

    asyncio.run(run())


def test_round2_prompt_replay_recreated_position_visual_blob_and_ownership(
    tmp_path: Path,
):
    from verstehen.jobs.contracts import VisualImage, VisualResult

    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            l_db = laptop_app.state.database
            s_db = server_app.state.database
            l_graph = GraphStore(l_db)
            s_graph = GraphStore(s_db)

            # #2: Create, delete, and recreate a graph position before configuring sync.
            async with l_graph.transaction() as ledger:
                ledger.positions["n-pos"] = Position(x=1.0, y=2.0)
            async with l_graph.transaction() as ledger:
                del ledger.positions["n-pos"]
            async with l_graph.transaction() as ledger:
                ledger.positions["n-pos"] = Position(x=9.0, y=10.0)

            await laptop_app.state.sync_service.configure("http://server.local", token)
            await laptop_app.state.sync_service.sync_now()
            assert (await s_graph.read()).positions["n-pos"] == Position(x=9.0, y=10.0)
            assert (await l_graph.read()).positions["n-pos"] == Position(x=9.0, y=10.0)

            # #7: Replaying an acknowledged prompt push must NOT overwrite a newer server edit.
            l_prompt = laptop_app.state.data_dir / "prompts" / "teacher" / "custom.md"
            l_prompt.parent.mkdir(parents=True, exist_ok=True)
            l_prompt.write_text("v1 from laptop", encoding="utf-8")
            await laptop_app.state.sync_service.sync_now()
            s_prompt = server_app.state.data_dir / "prompts" / "teacher" / "custom.md"
            assert s_prompt.read_text(encoding="utf-8") == "v1 from laptop"

            # Newer edit on server.
            s_prompt.write_text("v2 from server", encoding="utf-8")
            # Replay the old laptop prompt push directly.
            async with l_db.read() as conn:
                async with conn.execute(
                    "SELECT change_seq, entity, op, entity_id, session_id, payload, "
                    "origin_device_id, origin_seq, created_at FROM sync_log "
                    "WHERE entity = 'prompt_override' ORDER BY change_seq DESC LIMIT 1"
                ) as cursor:
                    row = await cursor.fetchone()
                    assert row is not None
            old_prompt_change = SyncChange(
                change_seq=int(row[0]),
                entity=str(row[1]),
                op=row[2],
                entity_id=str(row[3]),
                session_id=row[4],
                payload=json.loads(row[5]),
                origin_device_id=str(row[6]),
                origin_seq=int(row[7]),
                created_at=str(row[8]),
            )
            schema = await server_app.state.sync_store.schema_version()
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                base_url="http://127.0.0.1",
            ) as s_client:
                replay = await s_client.post(
                    "/api/sync/push",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "device_id": "laptop",
                        "schema_version": schema,
                        "changes": [old_prompt_change.model_dump(mode="json")],
                    },
                )
                assert replay.status_code == 200
                assert replay.json()["accepted"] == 0
                assert s_prompt.read_text(encoding="utf-8") == "v2 from server"

                # #6: Visual job result referencing a missing snapshot_id must be blocked with 409.
                s1 = await SessionsStore(s_db).create("Visual S1")
                s2 = await SessionsStore(s_db).create("Other S2")
                missing_snap = "b" * 64
                visual_result = VisualResult(
                    svg="<svg/>",
                    image=VisualImage(
                        path="/tmp/a.png", snapshot_id=missing_snap, extension="png"
                    ),
                )
                visual_job_change = SyncChange(
                    change_seq=10,
                    entity="job",
                    op="upsert",
                    entity_id="job-vis-1",
                    session_id=s1.id,
                    payload={
                        "id": "job-vis-1",
                        "session_id": s1.id,
                        "kind": "visual",
                        "tool_call_id": "tc-vis-1",
                        "input": {"brief": "draw"},
                        "status": "done",
                        "activity": "done",
                        "result": visual_result.model_dump(mode="json"),
                        "error": None,
                        "delivery_kind": "result",
                        "attempt": 1,
                        "revision": 1,
                        "usage": None,
                        "created_at": "2026-11-22T00:00:00Z",
                        "updated_at": "2026-11-22T00:00:00Z",
                        "owner_device_id": "dev",
                    },
                    origin_device_id="dev",
                    origin_seq=500,
                    created_at="2026-11-22T00:00:00Z",
                )
                vis_resp = await s_client.post(
                    "/api/sync/push",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "device_id": "laptop",
                        "schema_version": schema,
                        "changes": [visual_job_change.model_dump(mode="json")],
                    },
                )
                assert vis_resp.status_code == 409
                assert vis_resp.json()["code"] == "missing_images"

                # #9: side_exchange referencing a thread owned by a different session is rejected with 400.
                await SideChatsStore(s_db).append(
                    s1.id,
                    SideThread(id="th-s1", anchor=SideAnchor(entry_id="e1")),
                    None,
                )
                cross_ex = SyncChange(
                    change_seq=11,
                    entity="side_exchange",
                    op="upsert",
                    entity_id="th-s1:ex-bad",
                    session_id=s2.id,
                    payload={
                        "id": "ex-bad",
                        "thread_id": "th-s1",
                        "session_id": s2.id,
                        "role": "user",
                        "text": "cross-session injection",
                        "quotes": [],
                        "created_at": "2026-11-22T00:00:00Z",
                    },
                    origin_device_id="dev",
                    origin_seq=501,
                    created_at="2026-11-22T00:00:00Z",
                )
                cross_resp = await s_client.post(
                    "/api/sync/push",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "device_id": "laptop",
                        "schema_version": schema,
                        "changes": [cross_ex.model_dump(mode="json")],
                    },
                )
                assert cross_resp.status_code == 400
                assert cross_resp.json()["code"] == "invalid_sync_payload"

                # #9: Invalid typed setting value is rejected with 400.
                bad_setting = SyncChange(
                    change_seq=12,
                    entity="setting",
                    op="upsert",
                    entity_id="quizzing",
                    payload={"key": "quizzing", "value": 12345},
                    origin_device_id="dev",
                    origin_seq=502,
                    created_at="2026-11-22T00:00:00Z",
                )
                bad_set_resp = await s_client.post(
                    "/api/sync/push",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "device_id": "laptop",
                        "schema_version": schema,
                        "changes": [bad_setting.model_dump(mode="json")],
                    },
                )
                assert bad_set_resp.status_code == 400
                assert bad_set_resp.json()["code"] == "invalid_sync_payload"

    asyncio.run(run())


def test_round3_legacy_jpeg_visual_and_server_created_fork_title(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_sessions = SessionsStore(laptop_app.state.database)
            s_sessions = SessionsStore(server_app.state.database)
            l_entries = EntriesStore(laptop_app.state.database)
            s_entries = EntriesStore(server_app.state.database)
            l_jobs = JobsStore(laptop_app.state.database)

            # #5: Server-created session forked after laptop offline rename + entry.
            srv_session = await s_sessions.create("Server Original Title")
            await s_entries.append(srv_session.id, [UserEntry(text="Base")])
            await laptop_app.state.sync_service.sync_now()

            await l_sessions.rename(srv_session.id, "Laptop Local Rename")
            await l_entries.append(srv_session.id, [UserEntry(text="Laptop msg")])
            await s_entries.append(srv_session.id, [UserEntry(text="Server msg")])
            await laptop_app.state.sync_service.sync_now()

            l_orig = await l_sessions.get(srv_session.id)
            s_orig = await s_sessions.get(srv_session.id)
            assert l_orig is not None and s_orig is not None
            assert l_orig.title == s_orig.title == "Laptop Local Rename"
            forks = [
                s
                for s in await l_sessions.list()
                if s.title == "Laptop Local Rename (Laptop copy)"
            ]
            assert len(forks) == 1
            assert forks[0].id != srv_session.id
            s_fork = await s_sessions.get(forks[0].id)
            assert s_fork is not None and s_fork.title == forks[0].title

            # #6: Legacy visual job without extension syncs its .jpeg blob cleanly.
            jpg_bytes = b"\xff\xd8\xff\xe0legacy-jpeg-blob"
            jpg_sha = hashlib.sha256(jpg_bytes).hexdigest()
            save_verified_image(laptop_app.state.data_dir, jpg_sha, "jpeg", jpg_bytes)
            job = await l_jobs.create(
                srv_session.id, "visual", "tc-legacy-jpg", {"brief": "x"}
            )
            await l_jobs.update(
                job.id,
                JobPatch(
                    status="done",
                    activity="done",
                    result={
                        "svg": "<svg/>",
                        "image": {"path": "/tmp/x.jpg", "snapshot_id": jpg_sha},
                    },
                    delivery=JobDelivery(kind="result", status="delivered"),
                ),
            )
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"
            assert (
                server_app.state.data_dir / "images" / f"{jpg_sha}.jpeg"
            ).read_bytes() == jpg_bytes

    asyncio.run(run())


def test_sync_practice_session_round_trip_and_fork(tmp_path: Path):
    """A practice session syncs its kind across devices and preserves kind='practice' on conflict fork."""

    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_sessions = SessionsStore(laptop_app.state.database)
            s_sessions = SessionsStore(server_app.state.database)
            l_entries = EntriesStore(laptop_app.state.database)
            s_entries = EntriesStore(server_app.state.database)

            session = await l_sessions.create("Practice derivatives", kind="practice")
            assert session.kind == "practice"
            thinking = new_thinking_message("call_p1", "Using the chain rule...")
            await l_entries.append(
                session.id,
                [
                    UserEntry(entry_id="u_1", text="Give me a derivative drill."),
                    thinking,
                ],
            )
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"

            pulled = await s_sessions.get(session.id)
            assert pulled is not None
            assert pulled.kind == "practice"
            assert pulled.title == "Practice derivatives"
            s_list = await s_entries.list(session.id)
            assert [e.entry_id for e in s_list] == ["u_1", thinking.entry_id]
            assert isinstance(s_list[1], MarkerEntry)
            assert s_list[1].marker_type == "practice-thinking"

            await l_entries.append(
                session.id, [UserEntry(entry_id="u_2a", text="From Laptop")]
            )
            await s_entries.append(
                session.id, [UserEntry(entry_id="u_2b", text="From Server")]
            )
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"

            l_all = await l_sessions.list()
            assert len(l_all) == 2
            assert all(s.kind == "practice" for s in l_all)

    asyncio.run(run())


def test_concurrent_folder_delete_and_move_reconcile_on_both_replicas(tmp_path: Path):
    """A synced folder deletion clears concurrent remote child/placement links instead of failing."""

    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            s_sessions = SessionsStore(server_app.state.database)
            l_sessions = SessionsStore(laptop_app.state.database)
            s_graph = server_app.state.graph_service
            l_graph = laptop_app.state.graph_service

            # Case 1: laptop deletes F1 while server moves S1 into F1 and creates subfolder C1 under F1.
            s1 = await s_sessions.create("Server session")
            f1 = (
                await s_graph.organize(
                    {"action": "create-folder", "name": "F1", "parent_id": None}
                )
            ).created_folder_id
            assert f1 is not None
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"

            await l_graph.organize({"action": "delete-folder-tree", "id": f1})
            c1 = (
                await s_graph.organize(
                    {"action": "create-folder", "name": "C1", "parent_id": f1}
                )
            ).created_folder_id
            assert c1 is not None
            await s_graph.organize(
                {"action": "move", "kind": "source", "id": s1.id, "parent_id": f1}
            )

            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"
            for dir_view in (await s_graph.directory(), await l_graph.directory()):
                folders = {f.id: f for f in dir_view.organization.folders}
                assert f1 not in folders
                assert c1 in folders and folders[c1].parent_id is None
                assert dir_view.organization.placements[s1.id].folder_id is None

            # Case 2: server deletes F2 while laptop moves S2 into F2 (exercises mark_pushed_and_reconcile).
            s2 = await l_sessions.create("Laptop session")
            f2 = (
                await l_graph.organize(
                    {"action": "create-folder", "name": "F2", "parent_id": None}
                )
            ).created_folder_id
            assert f2 is not None
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"

            await s_graph.organize({"action": "delete-folder-tree", "id": f2})
            await l_graph.organize(
                {"action": "move", "kind": "source", "id": s2.id, "parent_id": f2}
            )

            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"
            for dir_view in (await s_graph.directory(), await l_graph.directory()):
                folders = {f.id: f for f in dir_view.organization.folders}
                assert f2 not in folders
                assert dir_view.organization.placements[s2.id].folder_id is None

    asyncio.run(run())


def test_folder_rename_split_across_sync_pages_preserves_links(tmp_path: Path):
    """Splitting a folder rename across 500-item pull or push pages never clears valid links."""

    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            s_sessions = SessionsStore(server_app.state.database)
            s_entries = EntriesStore(server_app.state.database)
            l_entries = EntriesStore(laptop_app.state.database)
            s_graph = server_app.state.graph_service
            l_graph = laptop_app.state.graph_service

            session = await s_sessions.create("Split session")
            folder = (
                await s_graph.organize(
                    {"action": "create-folder", "name": "Maths", "parent_id": None}
                )
            ).created_folder_id
            assert folder is not None
            child = (
                await s_graph.organize(
                    {"action": "create-folder", "name": "Algebra", "parent_id": folder}
                )
            ).created_folder_id
            assert child is not None
            await s_graph.organize(
                {
                    "action": "move",
                    "kind": "source",
                    "id": session.id,
                    "parent_id": folder,
                }
            )
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"

            # Pull split: put the replacement upsert at index 499 of page 1 and the delete on page 2.
            l_state = await laptop_app.state.sync_store.read_state()
            existing, _, _ = await server_app.state.sync_store.list_changes_since(
                l_state.last_pulled_seq, exclude_device_id=l_state.device_id
            )
            await s_entries.append(
                session.id,
                [UserEntry(text=f"pull-pad-{i}") for i in range(499 - len(existing))],
            )
            await s_graph.organize(
                {"action": "rename-folder", "id": folder, "name": "Renamed on server"}
            )
            page1, _, has_more = await server_app.state.sync_store.list_changes_since(
                l_state.last_pulled_seq, exclude_device_id=l_state.device_id
            )
            assert has_more is True and len(page1) == 500
            assert (page1[-1].entity, page1[-1].op) == (
                "graph_source_folders",
                "upsert",
            )

            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"
            for dir_view in (await s_graph.directory(), await l_graph.directory()):
                folders = {entry.id: entry for entry in dir_view.organization.folders}
                assert folders[folder].name == "Renamed on server"
                assert folders[child].parent_id == folder
                assert dir_view.organization.placements[session.id].folder_id == folder

            # Push split: put the replacement upsert at index 499 of batch 1 and the delete in batch 2.
            pending_count = len(await laptop_app.state.sync_store.list_pending_push())
            await l_entries.append(
                session.id,
                [UserEntry(text=f"push-pad-{i}") for i in range(499 - pending_count)],
            )
            await l_graph.organize(
                {"action": "rename-folder", "id": folder, "name": "Renamed on laptop"}
            )
            batch1 = await laptop_app.state.sync_store.list_pending_push(limit=500)
            assert len(batch1) == 500
            assert (batch1[-1].entity, batch1[-1].op) == (
                "graph_source_folders",
                "upsert",
            )

            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"
            for dir_view in (await s_graph.directory(), await l_graph.directory()):
                folders = {entry.id: entry for entry in dir_view.organization.folders}
                assert folders[folder].name == "Renamed on laptop"
                assert folders[child].parent_id == folder
                assert dir_view.organization.placements[session.id].folder_id == folder

    asyncio.run(run())


def test_initial_snapshot_sync_preserves_nested_folders_across_pages(tmp_path: Path):
    """First sync emits parent folders before children and survives page boundaries."""

    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            l_sessions = SessionsStore(laptop_app.state.database)
            l_entries = EntriesStore(laptop_app.state.database)
            s_graph = server_app.state.graph_service
            l_graph = laptop_app.state.graph_service

            session = await l_sessions.create("Initial snapshot session")
            await l_entries.append(
                session.id,
                [UserEntry(text=f"seed-pad-{i}") for i in range(498)],
            )
            child = (
                await l_graph.organize(
                    {"action": "create-folder", "name": "Child", "parent_id": None}
                )
            ).created_folder_id
            parent = (
                await l_graph.organize(
                    {"action": "create-folder", "name": "Parent", "parent_id": None}
                )
            ).created_folder_id
            assert child is not None and parent is not None
            await l_graph.organize(
                {
                    "action": "move",
                    "kind": "folder",
                    "id": child,
                    "parent_id": parent,
                }
            )
            await l_graph.organize(
                {
                    "action": "move",
                    "kind": "source",
                    "id": session.id,
                    "parent_id": child,
                }
            )

            await laptop_app.state.sync_service.configure("http://server.local", token)
            batch1 = await laptop_app.state.sync_store.list_pending_push(limit=500)
            assert len(batch1) == 500
            assert batch1[-1].entity == "graph_source_folders"
            assert batch1[-1].payload["payload"]["id"] == parent

            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"
            for dir_view in (await s_graph.directory(), await l_graph.directory()):
                folders = {entry.id: entry for entry in dir_view.organization.folders}
                assert folders[parent].parent_id is None
                assert folders[child].parent_id == parent
                assert dir_view.organization.placements[session.id].folder_id == child

    asyncio.run(run())


def test_paged_push_preserves_child_link_when_parent_arrives_on_later_page(
    tmp_path: Path,
):
    """Paged receiver sync does not clear folder links whose parent arrives later."""

    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, _laptop_app, _token):
            now = "2026-11-23T00:00:00+00:00"
            await server_app.state.sync_store.apply_server_push(
                [
                    SyncChange(
                        change_seq=1,
                        entity="graph_source_folders",
                        op="upsert",
                        entity_id="sync-child",
                        payload={
                            "sync_id": "sync-child",
                            "payload": {
                                "id": "folder_child",
                                "name": "Child",
                                "parent_id": "folder_parent",
                                "created_at": now,
                            },
                        },
                        origin_device_id="remote-device",
                        origin_seq=1,
                        created_at=now,
                    )
                ],
                origin_device_id="remote-device",
            )
            await server_app.state.sync_store.apply_server_push(
                [
                    SyncChange(
                        change_seq=2,
                        entity="graph_source_folders",
                        op="upsert",
                        entity_id="sync-parent",
                        payload={
                            "sync_id": "sync-parent",
                            "payload": {
                                "id": "folder_parent",
                                "name": "Parent",
                                "parent_id": None,
                                "created_at": now,
                            },
                        },
                        origin_device_id="remote-device",
                        origin_seq=2,
                        created_at=now,
                    )
                ],
                origin_device_id="remote-device",
            )
            dir_view = await server_app.state.graph_service.directory()
            folders = {entry.id: entry for entry in dir_view.organization.folders}
            assert folders["folder_child"].parent_id == "folder_parent"

    asyncio.run(run())


async def mentions_of(database: Database, session_id: str) -> list[str]:
    """Every sync_log, tombstone, or placement row that names the session."""
    found = []
    async with database.read() as connection:
        for table, column in (
            ("sync_log", "session_id"),
            ("sync_log", "entity_id"),
            ("sync_log", "payload"),
            ("sync_tombstones", "entity_id"),
        ):
            async with connection.execute(
                f"SELECT entity FROM {table} WHERE {column} LIKE ?",
                (f"%{session_id}%",),
            ) as cursor:
                found += [
                    f"{table}.{column}: {row[0]}" for row in await cursor.fetchall()
                ]
    return found


async def logged_entities(database: Database, session_id: str) -> set[str]:
    """The entities of every sync_log row that names the session."""
    async with database.read() as connection:
        async with connection.execute(
            "SELECT DISTINCT entity FROM sync_log "
            "WHERE session_id = ? OR entity_id = ? OR payload LIKE ?",
            (session_id, session_id, f"%{session_id}%"),
        ) as cursor:
            return {row[0] for row in await cursor.fetchall()}


def test_code_session_syncs_only_its_stub_row(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            database = laptop_app.state.database
            sessions_store = SessionsStore(database)
            teach = await sessions_store.create("Algebra")

            code = sessions_store.new_session("app", kind="code")
            async with database.transaction() as connection:
                await sessions_store.insert(connection, code)
                await CodeSessionsStore(database).create(
                    connection, code.id, "/work/app"
                )
            await sessions_store.rename(code.id, "app (renamed)")
            await EntriesStore(database).append(
                code.id, [UserEntry(text="hello from a Code session")]
            )
            await UsageStore(database).append(
                UsageRecord(
                    request_id="req-code",
                    session_id=code.id,
                    role="chat",
                    account="chatgpt:acc-1",
                    model="gpt-5",
                    input_tokens=1,
                    output_tokens=1,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    reasoning_tokens=0,
                )
            )
            async with GraphStore(database).transaction() as ledger:
                ledger.organization.placements[code.id] = SourcePlacement(name="Work")

            pending = await laptop_app.state.sync_store.list_pending_push()
            assert [c.entity_id for c in pending if c.entity == "session"] == [
                teach.id,
                code.id,
                code.id,
            ]
            assert await logged_entities(database, code.id) == {"session"}

            await laptop_app.state.sync_service.sync_now()
            server_store = SessionsStore(server_app.state.database)
            stub = await server_store.get(code.id)
            assert stub is not None
            assert (stub.title, stub.kind) == ("app (renamed)", "code")
            assert (
                await CodeSessionsStore(server_app.state.database).get(code.id) is None
            )
            assert await EntriesStore(server_app.state.database).list(code.id) == []
            assert await UsageStore(server_app.state.database).list(code.id) == []
            assert await logged_entities(server_app.state.database, code.id) == {
                "session"
            }

            assert await sessions_store.delete(code.id)
            await laptop_app.state.sync_service.sync_now()
            assert await server_store.get(code.id) is None
            assert await CodeSessionsStore(database).get(code.id) is None

    asyncio.run(run())


def test_initial_snapshot_sends_a_code_session_as_a_stub_and_nothing_hanging_off_it(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            database = laptop_app.state.database
            stamp = "2026-01-01T00:00:00+00:00"
            entry = UserEntry(entry_id="code-e1", text="typed in a Code session")
            async with database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('teach-1', 'Algebra', 'teach', ?, ?), ('code-1', 'app', 'code', ?, ?)",
                    (stamp, stamp, stamp, stamp),
                )
                await conn.execute(
                    "INSERT INTO entries (session_id, seq, entry_id, kind, payload, created_at) "
                    "VALUES ('code-1', 1, 'code-e1', 'user', ?, ?)",
                    (entry.model_dump_json(), stamp),
                )
                await conn.execute(
                    "INSERT INTO side_threads (id, session_id, anchor, created_at) "
                    "VALUES ('code-thread', 'code-1', '{\"entry_id\": \"code-e1\"}', ?)",
                    (stamp,),
                )
                await conn.execute(
                    "INSERT INTO usage (request_id, session_id, role, account, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, created_at) "
                    "VALUES ('req-code', 'code-1', 'chat', 'acc', 'gpt-5', 1, 1, 0, 0, 0, ?)",
                    (stamp,),
                )
                await conn.execute(
                    "INSERT INTO graph_source_placements (id, payload, updated_at) "
                    "VALUES ('code-1', '{\"folder_id\": null}', ?)",
                    (stamp,),
                )
                await conn.execute(
                    "INSERT INTO code_sessions (session_id, folder) VALUES ('code-1', '/work/app')"
                )
                await conn.execute(
                    "INSERT INTO code_agent_conversations "
                    "(session_id, pane_id, agent, conversation_id, updated_at) "
                    "VALUES ('code-1', 'pane-1', 'claude', 'conv-1', ?)",
                    (stamp,),
                )

            await laptop_app.state.sync_service.configure("http://server.local", token)
            logged = await laptop_app.state.sync_store.list_pending_push()
            assert sorted(c.entity_id for c in logged if c.entity == "session") == [
                "code-1",
                "teach-1",
            ]
            assert await logged_entities(database, "code-1") == {"session"}
            assert await mentions_of(database, "code-e1") == []

            await laptop_app.state.sync_service.sync_now()
            server_sessions = await SessionsStore(server_app.state.database).list()
            assert sorted(s.id for s in server_sessions) == ["code-1", "teach-1"]
            assert await EntriesStore(server_app.state.database).list("code-1") == []

    asyncio.run(run())


def test_an_incoming_code_session_is_kept_as_a_stub_and_its_entries_are_refused(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            stamp = "2026-11-26T00:00:00+00:00"
            session = SyncChange(
                change_seq=1,
                entity="session",
                op="upsert",
                entity_id="code-1",
                session_id="code-1",
                payload={
                    "id": "code-1",
                    "title": "app",
                    "kind": "code",
                    "created_at": stamp,
                    "updated_at": stamp,
                },
                origin_device_id="other-device",
                origin_seq=1,
                created_at="2026-11-26T00:00:00Z",
            )
            entry = SyncChange(
                change_seq=2,
                entity="entry",
                op="upsert",
                entity_id="code-e1",
                session_id="code-1",
                payload={
                    "session_id": "code-1",
                    "entry_id": "code-e1",
                    "kind": "user",
                    "payload": UserEntry(entry_id="code-e1", text="hi").model_dump(
                        mode="json"
                    ),
                    "created_at": stamp,
                },
                origin_device_id="other-device",
                origin_seq=2,
                created_at="2026-11-26T00:00:00Z",
            )
            assert validate_inbound_change(session) == "code-1"
            await server_app.state.sync_store.apply_server_push(
                [session], origin_device_id="other-device"
            )
            with pytest.raises(InvalidSyncPayloadError, match="Code sessions"):
                await server_app.state.sync_store.apply_server_push(
                    [entry], origin_device_id="other-device"
                )
            summary = await laptop_app.state.sync_store.apply_pulled_changes([session])

            assert summary.applied == 1
            for app in (server_app, laptop_app):
                stub = await SessionsStore(app.state.database).get("code-1")
                assert stub is not None and stub.kind == "code"
                assert await CodeSessionsStore(app.state.database).get("code-1") is None

    asyncio.run(run())


async def run_until_cancelled() -> EmissionStats:
    await asyncio.sleep(60)
    return EmissionStats()


def test_a_code_session_deleted_elsewhere_closes_its_terminals_and_extraction_here(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            database = laptop_app.state.database
            sessions_store = SessionsStore(database)
            code = sessions_store.new_session("app", kind="code")
            async with database.transaction() as connection:
                await sessions_store.insert(connection, code)
                await CodeSessionsStore(database).create(
                    connection, code.id, "/work/app"
                )
            await laptop_app.state.sync_service.sync_now()

            closed: list[str] = []

            async def close_session(session_id: str) -> None:
                closed.append(session_id)

            laptop_app.state.terminal_service.close_session = close_session
            extraction = laptop_app.state.extraction_service
            running = asyncio.create_task(run_until_cancelled())
            extraction.tasks[code.id] = running

            assert await SessionsStore(server_app.state.database).delete(code.id)
            await laptop_app.state.sync_service.sync_now()

            assert await sessions_store.get(code.id) is None
            assert closed == [code.id]
            assert running.cancelled() or running.cancelling()
            assert laptop_app.state.session_service.runtimes.get(code.id).deleted

    asyncio.run(run())


def test_cancelling_a_sync_during_the_release_of_a_deleted_code_session_still_finishes_it(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            database = laptop_app.state.database
            sessions_store = SessionsStore(database)
            code = sessions_store.new_session("app", kind="code")
            async with database.transaction() as connection:
                await sessions_store.insert(connection, code)
                await CodeSessionsStore(database).create(
                    connection, code.id, "/work/app"
                )
            await laptop_app.state.sync_service.sync_now()

            started, proceed = asyncio.Event(), asyncio.Event()
            closed: list[str] = []

            async def close_session(session_id: str) -> None:
                started.set()
                await proceed.wait()
                closed.append(session_id)

            laptop_app.state.terminal_service.close_session = close_session
            assert await SessionsStore(server_app.state.database).delete(code.id)
            syncing = asyncio.create_task(laptop_app.state.sync_service.sync_now())
            await started.wait()
            syncing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await syncing
            assert closed == []

            proceed.set()
            await laptop_app.state.sync_service.close()
            assert closed == [code.id]
            assert await sessions_store.get(code.id) is None

    asyncio.run(run())


def test_an_incoming_delete_of_a_code_session_removes_its_local_placement_like_a_local_delete(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            database = laptop_app.state.database
            sessions_store = SessionsStore(database)
            code = sessions_store.new_session("app", kind="code")
            async with database.transaction() as connection:
                await sessions_store.insert(connection, code)
                await CodeSessionsStore(database).create(
                    connection, code.id, "/work/app"
                )
            graph_store = GraphStore(database)
            async with graph_store.transaction() as ledger:
                ledger.organization.placements[code.id] = SourcePlacement(name="Work")
            delete = SyncChange(
                change_seq=1,
                entity="session",
                op="delete",
                entity_id=code.id,
                session_id=code.id,
                payload={"id": code.id},
                origin_device_id="other-device",
                origin_seq=1,
                created_at="2026-11-26T00:00:00Z",
            )

            summary = await laptop_app.state.sync_store.apply_pulled_changes([delete])

            assert summary.deleted_code_sessions == {code.id}
            assert code.id not in (await graph_store.read()).organization.placements
            assert await laptop_app.state.sync_store.list_pending_push() == []
            assert await laptop_app.state.sync_store.count_pending_push() == 0

    asyncio.run(run())


def test_a_cancelled_sync_keeps_its_locks_until_the_commit_settles_and_still_releases_a_deleted_code_session(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            database = laptop_app.state.database
            sessions_store = SessionsStore(database)
            code = sessions_store.new_session("app", kind="code")
            async with database.transaction() as connection:
                await sessions_store.insert(connection, code)
                await CodeSessionsStore(database).create(
                    connection, code.id, "/work/app"
                )
            await laptop_app.state.sync_service.sync_now()

            committing, proceed = asyncio.Event(), asyncio.Event()
            real_commit = database._connection.commit

            async def slow_commit() -> None:
                async with database._connection.execute(
                    "SELECT 1 FROM sessions WHERE id = ?", (code.id,)
                ) as cursor:
                    deleting = await cursor.fetchone() is None
                if deleting:
                    committing.set()
                    await proceed.wait()
                await real_commit()

            closed: list[str] = []

            async def close_session(session_id: str) -> None:
                closed.append(session_id)

            published: list[str] = []
            real_publish = laptop_app.state.notifications.publish

            def publish(notification) -> None:
                published.append(notification.type)
                real_publish(notification)

            laptop_app.state.terminal_service.close_session = close_session
            laptop_app.state.notifications.publish = publish
            assert await SessionsStore(server_app.state.database).delete(code.id)
            database._connection.commit = slow_commit
            sync_service = laptop_app.state.sync_service

            async def take_edit_lock() -> None:
                async with sync_service._edit_lock:
                    pass

            syncing = asyncio.create_task(sync_service.sync_now())
            try:
                await committing.wait()
                syncing.cancel()
                competing = asyncio.create_task(take_edit_lock())
                settled, _ = await asyncio.wait({syncing, competing}, timeout=0.3)
                assert settled == set()
            finally:
                proceed.set()
            with pytest.raises(asyncio.CancelledError):
                await syncing
            await competing
            await sync_service.close()

            assert await sessions_store.get(code.id) is None
            assert closed == [code.id]
            assert "chats-changed" in published

    asyncio.run(asyncio.wait_for(run(), 30))


def test_folder_instructions_sync_both_ways(tmp_path: Path):
    """Instructions travel with the folder row, and clearing them on another device syncs back."""

    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            s_graph = server_app.state.graph_service
            l_graph = laptop_app.state.graph_service
            folder = (
                await l_graph.organize(
                    {"action": "create-folder", "name": "Physics", "parent_id": None}
                )
            ).created_folder_id
            await l_graph.organize(
                {
                    "action": "set-folder-instructions",
                    "id": folder,
                    "instructions": "Use SI units.",
                }
            )
            assert (await laptop_app.state.sync_service.sync_now()).status == "idle"
            [synced] = (await s_graph.directory()).organization.folders
            assert (synced.id, synced.instructions) == (folder, "Use SI units.")

            await s_graph.organize(
                {"action": "set-folder-instructions", "id": folder, "instructions": ""}
            )
            assert (await laptop_app.state.sync_service.sync_now()).status == "idle"
            [cleared] = (await l_graph.directory()).organization.folders
            assert (cleared.id, cleared.name, cleared.instructions) == (
                folder,
                "Physics",
                None,
            )

    asyncio.run(run())


@pytest.mark.parametrize("laptop_owns", [True, False])
def test_answer_delivers_synced_demo_after_the_owner_stops(
    tmp_path: Path, laptop_owns: bool
):
    from backend.tests.jobs.test_jobs import ASK, ask_answer, markers, seed_entries
    from verstehen.session.turns import TurnInput, TurnState

    async def run() -> None:
        question_script, answer_script = (
            tmp_path / "question.json",
            tmp_path / "answer.json",
        )
        question_script.write_text(
            json.dumps([{"role": "teacher", "tool_calls": [ASK]}])
        )
        answer_script.write_text(
            json.dumps([{"role": "teacher", "text": "Now explore the synced demo."}])
        )
        scripts = (
            (answer_script, question_script)
            if laptop_owns
            else (question_script, answer_script)
        )
        async with two_backends(tmp_path, scripts=scripts) as (server, laptop, token):
            owner, receiver = (laptop, server) if laptop_owns else (server, laptop)
            await laptop.state.sync_service.configure("http://server.local", token)
            pick = ModelPick(account="fake", model="fake")
            for peer in (owner, receiver):
                await SettingsStore(peer.state.database).write(
                    AppSettings(models=ModelSlots(strong=pick, cheap=pick, vision=pick))
                )
            session = await SessionsStore(owner.state.database).create(
                "Cross-device demo"
            )
            entries = EntriesStore(owner.state.database)
            await entries.append(session.id, seed_entries())
            owner_turn = owner.state.turn_service
            turn = await owner_turn.start(
                session.id, TurnInput(type="text", text="Show me")
            )
            assert isinstance(turn, TurnState) and turn.run and turn.run.task
            await turn.run.task

            owner_jobs = JobsStore(owner.state.database)
            job = await owner_jobs.create(
                session.id, "demo", "demo-call", {"title": "Slope"}
            )
            state = await laptop.state.sync_service.sync_now()
            assert state.status == "idle", state.last_error
            receiver_jobs = JobsStore(receiver.state.database)
            remote = await receiver_jobs.get(job.id)
            assert remote and remote.status == "running"
            await receiver.state.job_service.sweep()
            assert not receiver.state.rewind_service.job_runner.is_live(job.id)
            assert await owner_jobs.update_running(
                job.id,
                JobPatch(
                    status="done",
                    result={"title": "Slope", "html": "<button>Run</button>"},
                    delivery=JobDelivery(kind="result", status="pending"),
                ),
                worker=job,
            )
            state = await laptop.state.sync_service.sync_now()
            assert state.status == "idle", state.last_error
            await owner.state.rewind_service.job_runner.close()
            await owner.state.turn_service.delivery_service.close()
            pending = await receiver_jobs.pending_deliveries(session.id)
            assert [record.id for record in pending] == [job.id]

            receiver_turn = receiver.state.turn_service
            receiver_entries = EntriesStore(receiver.state.database)
            assert markers(await receiver_entries.list(session.id)) == []
            # The receiver has never opened the lesson or fetched a completed job list.
            # The answer must restore the synced result before its first model request.
            turn = await receiver_turn.start(session.id, ask_answer())
            assert isinstance(turn, TurnState) and turn.run and turn.run.task
            await turn.run.task
            saved = await receiver_entries.list(session.id)
            [marker] = markers(saved)
            assert (
                isinstance(marker.details, dict) and marker.details["job_id"] == job.id
            )
            assert (
                isinstance(saved[-3], ToolResultEntry)
                and saved[-3].tool_call_id == "ask-1"
            )
            assert saved[-2] == marker
            assert isinstance(saved[-1], AssistantEntry)
            assert saved[-1].parts == [TextPart(text="Now explore the synced demo.")]
            assert await receiver_jobs.pending_deliveries(session.id) == []
            await laptop.state.sync_service.sync_now()
            await laptop.state.sync_service.sync_now()
            assert len(markers(await receiver_entries.list(session.id))) == 1

    asyncio.run(run())


def test_shared_job_migration_preserves_delivery_and_sync_receipts(tmp_path: Path):
    import shutil

    from verstehen.store.database import open_database
    from verstehen.store.migrate import MIGRATIONS, migrate

    async def run() -> None:
        previous = tmp_path / "previous"
        previous.mkdir()
        for migration in MIGRATIONS.glob("*.sql"):
            if int(migration.name[:4]) < 33:
                shutil.copyfile(migration, previous / migration.name)
        async with open_database(tmp_path / "upgrade.db") as database:
            await migrate(database, previous)
            session = await SessionsStore(database).create("Migrated")
            entry = MarkerEntry(
                marker_type="subagent-steer",
                content="Legacy result",
                details={"job_id": "marked"},
            )
            await EntriesStore(database).append(session.id, [entry])
            async with database.transaction() as connection:
                await connection.executemany(
                    "INSERT INTO jobs (id, session_id, kind, tool_call_id, input, status, "
                    "activity, result, delivery_kind, delivery_status, created_at, updated_at) "
                    "VALUES (?, ?, 'research', ?, '{}', 'done', 'finished', "
                    "'{\"brief\":\"old result\"}', 'result', ?, '2026-01-01', '2026-01-01')",
                    [
                        (job, session.id, job, status)
                        for job, status in (
                            ("marked", "delivered"),
                            ("exception", "delivered"),
                            ("pending", "pending"),
                        )
                    ],
                )
                await connection.execute(
                    "INSERT INTO sync_log (entity, op, entity_id, session_id, payload, "
                    "origin_device_id, origin_seq, created_at) "
                    "VALUES ('job', 'upsert', 'marked', ?, '{\"result\":\"old result\"}', 'previous-device', 4, '2026-01-01')",
                    (session.id,),
                )
            await migrate(database)
            await migrate(database)
            jobs = JobsStore(database)
            assert [job.id for job in await jobs.pending_deliveries(session.id)] == [
                "pending"
            ]
            marked = await jobs.get("marked", session.id)
            assert marked and marked.delivery and marked.delivery.status == "delivered"
            sync = SyncStore(database)
            history, latest, _ = await sync.list_changes_since(0)
            assert "legacy_job" not in {change.entity for change in history}
            job_seqs = [c.change_seq for c in history if c.entity == "job"]
            link_seqs = [c.change_seq for c in history if c.entity == "session_job"]
            assert len(job_seqs) == 3
            assert len(link_seqs) == 3
            assert max(link_seqs) < min(job_seqs)
            async with database.read() as connection:
                legacy = await connection.execute_fetchall(
                    "SELECT payload FROM sync_log WHERE entity = 'legacy_job'"
                )
            assert [row[0] for row in legacy] == ["{}"]
            [receipt] = await sync.list_accepted("previous-device", 0, latest)
            assert receipt.origin_seq == 4

    asyncio.run(run())
