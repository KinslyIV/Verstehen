import asyncio
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx2
import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from backend.tests.jobs.test_workers import make_pdf
from backend.tests.sync.test_sync import two_backends
from verstehen.api.sync import SYNC_ID_HEADER
from verstehen.config import TOKEN_COOKIE
from verstehen.jobs.contracts import PdfResult, ResearchResult
from verstehen.providers.accounts import Account
from verstehen.providers.resolve import ResolvedModel
from verstehen.session.results import Refused
from verstehen.session.turns import TurnInput, TurnState
from verstehen.store.file_mappings import FileMapping, FileMappingsStore
from verstehen.store.folder_files import FolderFilesStore
from verstehen.store.jobs import (
    JobDelivery,
    JobLink,
    JobPatch,
    JobsStore,
    log_job,
    log_job_link,
)
from verstehen.store.session_files import (
    AttachedPath,
    SessionFilesStore,
    SessionViewerState,
    backfill_portable,
)
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import FileAccessSettings, ModelPick, ModelSlots, Settings
from verstehen.store.sync import SyncChange, SyncStore
from verstehen.teaching.files.access import SourceAccess, session_source_access
from verstehen.teaching.files.read import save_attachment


async def sync(laptop) -> None:
    result = await laptop.state.sync_service.sync_now()
    assert result.status == "idle", result.last_error


async def stale_job(owner, kind, arguments, *, age: int = 61):
    store = JobsStore(owner.state.database)
    session = await SessionsStore(owner.state.database).create("Cross-device recovery")
    job = await store.create(session.id, kind, "worker-call", arguments)
    async with owner.state.database.transaction() as connection:
        await connection.execute(
            "UPDATE jobs SET updated_at = ?, revision = revision + 1 WHERE id = ?",
            ((datetime.now(UTC) - timedelta(seconds=age)).isoformat(), job.id),
        )
        await log_job(connection, job.id)
    return session.id, job


@pytest.mark.parametrize("laptop_owns", [True, False])
def test_explicit_restart_checks_stall_and_authenticated_owner_in_both_directions(
    tmp_path: Path, laptop_owns: bool, monkeypatch: pytest.MonkeyPatch
):
    async def run() -> None:
        script = tmp_path / "fake.json"
        script.write_text("[]")
        async with two_backends(tmp_path, scripts=(script, script)) as (
            server,
            laptop,
            token,
        ):
            owner, receiver = (laptop, server) if laptop_owns else (server, laptop)
            await laptop.state.sync_service.configure("http://server.local", token)
            session, job = await stale_job(
                owner, "research", {"question": "Why?"}, age=30
            )
            await sync(laptop)
            receiver_sync = receiver.state.sync_service
            service = receiver.state.job_service
            jobs = service.jobs_store
            runner = service.job_runner
            local_owner = await receiver.state.sync_store.device_id()
            pick = ModelPick(account="fake", model="fake")
            await runner.settings_store.write(
                Settings(models=ModelSlots(cheap=pick, strong=pick))
            )
            pairing = await server.state.devices_store.verify(token)
            assert pairing and pairing.id != job.owner_device_id
            peer = job.owner_device_id
            assert peer
            if laptop_owns:
                peers = await server.state.devices_store.sync_peers()
                assert peers[job.owner_device_id] == (pairing.id, "Laptop")
                receiver_sync.stream_peer(peer, 1)
            else:
                receiver_sync.remote_stream = job.owner_device_id

            async def fail_replacement(_):
                return ResearchResult(
                    brief="Research failed: offline replacement failed"
                )

            monkeypatch.setattr(runner, "work", fail_replacement)
            refusal = await service.restart(job.id, session, None, None)
            assert isinstance(refusal, Refused) and refusal.status == 409
            async with jobs.database.transaction() as connection:
                await connection.execute(
                    "UPDATE jobs SET updated_at = ? WHERE id = ?",
                    ((datetime.now(UTC) - timedelta(seconds=61)).isoformat(), job.id),
                )

            refusal = await service.restart(job.id, session, None, None)
            assert isinstance(refusal, Refused) and refusal.status == 409
            if laptop_owns:
                receiver_sync.stream_peer(peer, -1)
            else:
                receiver_sync.remote_stream = None
            refusal = await service.restart(job.id, session, None, None)
            assert isinstance(refusal, Refused) and refusal.status == 409
            receiver_sync.peer_activity[peer] = time.monotonic() - 61

            assert await service.restart(job.id, session, None, None) is None
            await runner.live[job.id]
            replacement = await jobs.get(job.id, session)
            assert replacement and (
                replacement.attempt,
                replacement.owner_device_id,
                replacement.status,
            ) == (2, local_owner, "error")

            old_jobs = JobsStore(owner.state.database)
            assert await old_jobs.update_running(
                job.id,
                JobPatch(
                    status="done",
                    delivery=JobDelivery(kind="result", status="pending"),
                    result={"brief": "Late success"},
                ),
                worker=job,
            )
            await sync(laptop)
            await sync(laptop)
            assert (await old_jobs.get(job.id)) == replacement
            assert (await jobs.get(job.id)) == replacement

    asyncio.run(run())


def test_setup_failures_and_original_completion_leave_the_attempt_and_clean_upload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server, laptop, token):
            await laptop.state.sync_service.configure("http://server.local", token)
            session, job = await stale_job(
                laptop,
                "pdf",
                {"path": "/missing/original.pdf", "question": "What is on page one?"},
            )
            await sync(laptop)
            server.state.sync_service.peer_activity[job.owner_device_id] = (
                time.monotonic() - 61
            )
            service = server.state.job_service
            runner = service.job_runner

            async def unavailable(_):
                raise ValueError("Background use is off.")

            monkeypatch.setattr(runner, "resolve_worker", unavailable)
            pdf = make_pdf(tmp_path / "replacement.pdf").read_bytes()
            refusal = await service.restart(job.id, session, None, pdf)
            assert isinstance(refusal, Refused) and refusal.reason == {
                "error": "Background use is off."
            }
            assert not list((server.state.data_dir / "job-sources").iterdir())

            async def resolved(_):
                return None

            monkeypatch.setattr(runner, "resolve_worker", resolved)
            refusal = await service.restart(job.id, session, None, None)
            assert (
                isinstance(refusal, Refused)
                and refusal.reason["code"] == "missing_source"
            )
            assert (await service.jobs_store.get(job.id)).attempt == 1

            preflight = runner.preflight

            async def completes_during_setup(record, source):
                await preflight(record, source)
                assert await JobsStore(laptop.state.database).update_running(
                    job.id,
                    JobPatch(
                        status="done",
                        delivery=JobDelivery(kind="result", status="pending"),
                        result={"brief": "Original finished"},
                    ),
                    worker=job,
                )
                await sync(laptop)

            monkeypatch.setattr(runner, "preflight", completes_during_setup)
            refusal = await service.restart(job.id, session, None, pdf)
            assert isinstance(refusal, Refused) and refusal.status == 409
            original = await service.jobs_store.get(job.id)
            assert original and original.attempt == 1 and original.status == "done"
            assert not list((server.state.data_dir / "job-sources").iterdir())

    asyncio.run(run())


@pytest.mark.parametrize("replaced_remotely", [False, True])
def test_temporary_upload_survives_owner_recovery_and_stays_out_of_file_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replaced_remotely: bool
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server, laptop, token):
            await laptop.state.sync_service.configure("http://server.local", token)
            original = "/missing/original.pdf"
            session, job = await stale_job(
                server, "pdf", {"path": original, "question": "What is on page one?"}
            )
            await sync(laptop)
            laptop.state.sync_service.peer_activity[job.owner_device_id] = (
                time.monotonic() - 61
            )
            service = laptop.state.job_service
            runner = service.job_runner
            entered = asyncio.Event()
            runs = 0

            async def resolved(_):
                return None

            async def work(record):
                nonlocal runs
                runs += 1
                await runner.check_source(record, None)
                if runs == 1:
                    entered.set()
                    await asyncio.Future()
                return PdfResult(
                    path=original,
                    question="What is on page one?",
                    brief="Read replacement",
                )

            monkeypatch.setattr(runner, "resolve_worker", resolved)
            monkeypatch.setattr(runner, "work", work)
            pdf = make_pdf(tmp_path / "replacement.pdf").read_bytes()
            assert await service.restart(job.id, session, None, pdf) is None
            await asyncio.wait_for(entered.wait(), 5)
            source = await service.jobs_store.source(job.id)
            assert source and source.uploaded
            uploaded = Path(source.replacement)
            assert uploaded.read_bytes() == pdf
            general = await session_source_access(
                runner.settings_store,
                runner.session_files_store,
                session,
                runner.data_dir,
            )
            with pytest.raises(ValueError, match="protected"):
                general.resolve(str(uploaded))

            await runner.close()
            assert uploaded.exists()
            await sync(laptop)
            assert await JobsStore(server.state.database).source(job.id) is None
            if replaced_remotely:
                destination = server.state.job_service
                async with destination.jobs_store.database.transaction() as connection:
                    await connection.execute(
                        "UPDATE jobs SET updated_at = ? WHERE id = ?",
                        (
                            (datetime.now(UTC) - timedelta(seconds=61)).isoformat(),
                            job.id,
                        ),
                    )
                laptop_id = await laptop.state.sync_store.device_id()
                server.state.sync_service.peer_activity[laptop_id] = (
                    time.monotonic() - 61
                )
                checkpoint = asyncio.Event()
                remove_upload = runner.remove_upload

                async def removed(path):
                    result = await remove_upload(path)
                    if Path(path) == uploaded:
                        checkpoint.set()
                    return result

                monkeypatch.setattr(runner, "remove_upload", removed)

                async def finish_on_server(record):
                    await destination.job_runner.check_source(record, None)
                    return PdfResult(
                        path=original,
                        question="What is on page one?",
                        brief="Read replacement",
                    )

                monkeypatch.setattr(destination.job_runner, "resolve_worker", resolved)
                monkeypatch.setattr(destination.job_runner, "work", finish_on_server)
                assert await destination.restart(job.id, session, None, pdf) is None
                await destination.job_runner.live[job.id]
                await sync(laptop)
                await asyncio.wait_for(checkpoint.wait(), 5)
                assert await service.jobs_store.source(job.id) is None
                assert not uploaded.exists()
                return

            runner.closing = False
            await service.sweep()
            await runner.live[job.id]
            recovered = await service.jobs_store.get(job.id)
            assert recovered and recovered.attempt == 3 and recovered.status == "done"
            assert await service.jobs_store.source(job.id) is None
            assert not uploaded.exists()

    asyncio.run(run())


def test_mapping_management_and_portable_inherited_attachments(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server, laptop, token):
            laptop.state.settings = laptop.state.settings.__class__(
                data_dir=laptop.state.data_dir, verify_token="trusted-window"
            )
            manager, admin_token = await server.state.devices_store.create(
                "Managed laptop", manages_files=True
            )
            server_origin = "http://127.0.0.1"
            transport = httpx2.ASGITransport(app=server)
            laptop.state.server_proxy.client_factory = lambda: httpx2.AsyncClient(
                transport=transport
            )
            await laptop.state.sync_service.configure(
                "http://server.local", admin_token
            )
            laptop_root, server_root = (
                tmp_path / "laptop files",
                tmp_path / "server files",
            )
            for root in (laptop_root, server_root):
                root.mkdir()
                (root / "nested").mkdir()
                (root / "nested" / "notes.md").write_text(str(root))
            graph = laptop.state.graph_service
            folder = (
                await graph.organize(
                    {"action": "create-folder", "name": "Physics", "parent_id": None}
                )
            ).created_folder_id
            assert folder
            session = await SessionsStore(laptop.state.database).create("Mapped files")
            assert await FolderFilesStore(laptop.state.database).save(
                folder, [AttachedPath(path=str(laptop_root / "nested"), kind="folder")]
            )
            await graph.organize(
                {
                    "action": "move",
                    "id": session.id,
                    "kind": "source",
                    "parent_id": folder,
                }
            )
            files = SessionFilesStore(laptop.state.database)
            assert await files.save_attachments(
                session.id,
                [
                    AttachedPath(
                        path=str(laptop_root / "nested" / "notes.md"), kind="file"
                    )
                ],
            )
            await files.save_viewer_state(session.id, SessionViewerState())
            await sync(laptop)

            laptop_id = await laptop.state.sync_store.device_id()
            query = {"laptop_id": laptop_id}
            body = {"laptop_root": str(laptop_root), "server_root": str(server_root)}
            async with httpx2.AsyncClient(
                transport=transport,
                base_url=server_origin,
                headers={"Authorization": f"Bearer {token}"},
            ) as phone:
                pairing_code = (await phone.post("/api/auth/pairing-code")).json()[
                    "code"
                ]
                paired = await phone.post(
                    "/api/auth/pair",
                    json={"code": pairing_code, "device_name": "Phone"},
                )
                assert paired.status_code == 200
                phone.headers["Authorization"] = f"Bearer {paired.json()['token']}"
                assert (
                    await phone.post("/api/file-mappings", params=query, json=body)
                ).status_code == 403
                assert (
                    await phone.get(
                        "/api/file-mappings/browse",
                        params={**query, "path": str(server_root)},
                    )
                ).status_code == 403
                assert (
                    await phone.patch(
                        "/api/settings", json={"file_access": {"restricted": False}}
                    )
                ).status_code == 403
                schema = await server.state.sync_store.schema_version()
                assert (
                    await phone.get(
                        "/api/sync/pull",
                        params={"schema_version": schema},
                        headers={SYNC_ID_HEADER: "other-device"},
                    )
                ).status_code == 200
                assert (
                    await phone.get(
                        "/api/sync/pull",
                        params={"schema_version": schema},
                        headers={SYNC_ID_HEADER: laptop_id},
                    )
                ).status_code == 409
                impostor = SyncChange(
                    change_seq=1,
                    entity="file_mapping",
                    op="upsert",
                    entity_id="untrusted",
                    payload={
                        **body,
                        "id": "untrusted",
                        "laptop_id": laptop_id,
                        "server_id": await server.state.sync_store.device_id(),
                    },
                    origin_device_id=manager.id,
                    origin_seq=1,
                    created_at=datetime.now(UTC).isoformat(),
                )
                refused = await phone.post(
                    "/api/sync/push",
                    json={
                        "device_id": "untrusted",
                        "schema_version": schema,
                        "changes": [impostor.model_dump(mode="json")],
                    },
                )
                assert refused.status_code == 400
                assert (await FileMappingsStore(server.state.database).list())[1] == []

                async with httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=laptop),
                    base_url=server_origin,
                    cookies={TOKEN_COOKIE: "trusted-window"},
                ) as admin:
                    listing = await admin.get(
                        "/api/file-mappings/browse", params={"path": str(server_root)}
                    )
                    assert listing.json()["folders"] == [str(server_root / "nested")]
                    mapped = await admin.post("/api/file-mappings", json=body)
                    assert mapped.status_code == 200, mapped.text
                    mapping_id = mapped.json()["id"]
                    await sync(laptop)
                    await sync(laptop)
                    assert (await phone.get("/api/file-mappings")).json() == [
                        mapped.json()
                    ]
                    assert (
                        await phone.delete(
                            f"/api/file-mappings/{mapping_id}", params=query
                        )
                    ).status_code == 403

                    server_files = SessionFilesStore(server.state.database)
                    [attached] = await server_files.portable(session.id)
                    [inherited] = await server_files.inherited(
                        session.id, include_portable=True
                    )
                    assert inherited.path == f"mapped:{mapping_id}/nested"
                    assert await server_files.get(session.id) is None
                    access = await session_source_access(
                        server.state.job_service.job_runner.settings_store,
                        server_files,
                        None,
                        server.state.data_dir,
                    )
                    expected = server_root / "nested" / "notes.md"
                    assert access.resolve(attached.path) == expected
                    # One disk holds both devices here; a real server lacks the laptop folder.
                    laptop_root.rename(tmp_path / "laptop files elsewhere")
                    assert (
                        access.resolve(str(laptop_root / "nested" / "notes.md"))
                        == expected
                    )
                    (server_root / "link").symlink_to(
                        tmp_path, target_is_directory=True
                    )
                    with pytest.raises(OSError):
                        access.resolve(str(server_root / "link" / "replacement.pdf"))
                    (server_root / ".env").touch()
                    with pytest.raises(ValueError, match="protected"):
                        access.resolve(str(server_root / ".env"))

                    assert (
                        await admin.delete(f"/api/file-mappings/{mapping_id}")
                    ).status_code == 200
                    await sync(laptop)
                    access = await session_source_access(
                        server.state.job_service.job_runner.settings_store,
                        server_files,
                        None,
                        server.state.data_dir,
                    )
                    with pytest.raises(ValueError):
                        access.resolve(attached.path)
                    assert (await phone.get("/api/file-mappings")).json() == []

    asyncio.run(run())


def test_mapping_keeps_the_devices_own_files_readable(tmp_path: Path):
    home = tmp_path / "Documents"
    books = home / "Books"
    books.mkdir(parents=True)
    (home / "thesis.pdf").touch()
    (books / "slope.pdf").touch()
    access = SourceAccess(
        FileAccessSettings(restricted=False),
        home=tmp_path,
        data_dir=tmp_path / "data",
        mappings=[
            FileMapping(
                id="m",
                laptop_id="laptop",
                server_id="server",
                laptop_root=str(books),
                server_root=str(home),
            )
        ],
        owner="laptop",
    )

    assert access.resolve(str(home / "thesis.pdf")) == home / "thesis.pdf"
    assert access.resolve(str(home)) == home
    assert access.resolve(str(home / "slope.pdf")) == books / "slope.pdf"
    assert access.resolve("mapped:m/slope.pdf") == books / "slope.pdf"


def test_mapped_attachment_is_listed_once_and_detaches_under_nested_mappings(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (_server, laptop, _token):
            database = laptop.state.database
            files = SessionFilesStore(database)
            session = await SessionsStore(database).create("Nested mappings")
            attached = AttachedPath(path="/vault/physics/notes.md", kind="file")
            assert await files.save_attachments(session.id, [attached])
            owner = await laptop.state.sync_store.device_id()
            for mapping_id, root in (("outer", "/vault"), ("inner", "/vault/physics")):
                mapping = FileMapping(
                    id=mapping_id,
                    laptop_id=owner,
                    server_id="server",
                    laptop_root=root,
                    server_root=f"/srv/{mapping_id}",
                )
                async with database.transaction() as connection:
                    await connection.execute(
                        "INSERT INTO file_mappings (id, laptop_id, server_id, laptop_root, "
                        "server_root) VALUES (?, ?, ?, ?, ?)",
                        tuple(mapping.model_dump().values()),
                    )
                    await backfill_portable(connection, mapping)

            assert {item.path for item in await files.portable(session.id)} == {
                "mapped:outer/physics/notes.md",
                "mapped:inner/notes.md",
            }
            assert await files.roots(session.id, include_portable=True) == [attached]

            other = AttachedPath(path="/elsewhere/other.md", kind="file")
            assert await files.save_attachments(session.id, [attached, other])
            assert len(await files.portable(session.id)) == 2

            assert await files.save_attachments(session.id, [])
            assert await files.portable(session.id) == []

    asyncio.run(run())


def test_source_search_requires_confirmation_and_keeps_job_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server, laptop, token):
            await laptop.state.sync_service.configure("http://server.local", token)
            session, job = await stale_job(
                laptop,
                "pdf",
                {"path": "/missing/original.pdf", "question": "What is on page one?"},
            )
            await sync(laptop)
            server.state.sync_service.peer_activity[job.owner_device_id] = (
                time.monotonic() - 61
            )
            runner = server.state.job_service.job_runner
            allowed = tmp_path / "course"
            allowed.mkdir()
            chosen = make_pdf(allowed / "slope.pdf")
            denied = make_pdf(tmp_path / "private.pdf")
            await runner.settings_store.write(
                Settings(
                    file_access=FileAccessSettings(
                        restricted=True, folders=[str(allowed)]
                    )
                ),
                fields={"file_access"},
            )
            requests = 0

            def answer(messages, info):
                nonlocal requests
                requests += 1
                assert {tool.name for tool in info.function_tools} == {"find", "ls"}
                assert "Look in course" in str(messages)
                [output_tool] = info.output_tools
                [field] = output_tool.parameters_json_schema["properties"]
                return ModelResponse(
                    parts=[
                        ToolCallPart(
                            output_tool.name, {field: [str(chosen), str(denied)]}
                        )
                    ]
                )

            async def resolve_model(role):
                assert role == "noteEdit"
                return ResolvedModel(
                    model=FunctionModel(answer),
                    account=Account(id="fake", kind="fake", label="Fake"),
                    pick=ModelPick(account="fake", model="fake"),
                    priced=False,
                    context_limit=None,
                )

            monkeypatch.setattr(runner.resolver_service, "resolve", resolve_model)
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                route = f"/api/jobs/{job.id}/source-search"
                refused = await client.post(
                    route,
                    params={"session": session},
                    json={"guidance": "Look in course"},
                )
                assert refused.status_code == 400
                assert requests == 0
                result = await client.post(
                    route,
                    params={"session": session},
                    json={"confirmed": True, "guidance": "Look in course"},
                )
                assert result.status_code == 200, result.text
                assert result.json() == [str(chosen)]
                assert requests == 1
                current = await runner.jobs_store.get(job.id)
                assert current and current.attempt == 1 and current.status == "running"
                assert await runner.jobs_store.source(job.id) is None

    asyncio.run(run())


@pytest.mark.parametrize(
    ("laptop_id", "server_id"),
    [("owner-a", "owner-z"), ("owner-z", "owner-a")],
)
def test_explicit_restart_outranks_automatic_recovery_in_both_owner_orders(
    tmp_path: Path,
    laptop_id: str,
    server_id: str,
    monkeypatch: pytest.MonkeyPatch,
):
    async def run() -> None:
        script = tmp_path / "fake.json"
        script.write_text("[]")
        async with two_backends(tmp_path, scripts=(script, script)) as (
            server,
            laptop,
            token,
        ):
            for app, device_id in ((laptop, laptop_id), (server, server_id)):
                async with app.state.database.transaction() as connection:
                    await connection.execute(
                        "UPDATE sync_state SET device_id = ? WHERE id = 1",
                        (device_id,),
                    )
            await laptop.state.sync_service.configure("http://server.local", token)
            session, job = await stale_job(laptop, "research", {"question": "Why?"})
            await sync(laptop)

            server_service = server.state.job_service
            server_runner = server_service.job_runner
            pick = ModelPick(account="fake", model="fake")
            await server_runner.settings_store.write(
                Settings(models=ModelSlots(cheap=pick, strong=pick))
            )
            server.state.sync_service.peer_activity[laptop_id] = time.monotonic() - 61

            async def fail_replacement(_):
                return ResearchResult(
                    brief="Research failed: explicit replacement failed"
                )

            monkeypatch.setattr(server_runner, "work", fail_replacement)
            assert await server_service.restart(job.id, session, None, None) is None
            await server_runner.live[job.id]
            replacement = await server_service.jobs_store.get(job.id, session)
            assert replacement is not None
            assert replacement.owner_device_id == server_id
            assert replacement.status == "error"

            # Meanwhile the laptop reopens offline and automatically recovers repeatedly.
            laptop_service = laptop.state.job_service
            laptop_jobs = laptop_service.jobs_store
            laptop_runner = laptop_service.job_runner
            monkeypatch.setattr(laptop_runner, "start", lambda _job_id: None)
            for _ in range(3):
                laptop_service.last_sweep = float("-inf")
                await laptop_service.sweep()
            recovered = await laptop_jobs.get(job.id, session)
            assert recovered is not None
            assert recovered.owner_device_id == laptop_id
            assert recovered.attempt == 4
            assert await laptop_jobs.update_running(
                job.id,
                JobPatch(
                    status="done",
                    activity="finished",
                    delivery=JobDelivery(kind="result", status="pending"),
                    result={"brief": "Offline automatic recovery finished"},
                ),
                worker=recovered,
            )

            await sync(laptop)
            await sync(laptop)
            assert await server_service.jobs_store.get(job.id, session) == replacement
            assert await laptop_jobs.get(job.id, session) == replacement
            assert not await laptop_jobs.update_running(
                job.id,
                JobPatch(activity="late progress"),
                worker=recovered,
            )

    asyncio.run(run())


def test_migration_0035_adds_job_generation_and_preserves_prior_database(
    tmp_path: Path,
):
    import shutil

    from verstehen.store.database import open_database
    from verstehen.store.migrate import MIGRATIONS, migrate

    async def run() -> None:
        previous = tmp_path / "previous"
        previous.mkdir()
        for migration in MIGRATIONS.glob("*.sql"):
            if int(migration.name[:4]) < 35:
                shutil.copyfile(migration, previous / migration.name)
        async with open_database(tmp_path / "upgrade.db") as database:
            await migrate(database, previous)
            session = await SessionsStore(database).create("Before 0035")
            device_id = await SyncStore(database).device_id()
            async with database.transaction() as connection:
                await connection.execute(
                    "INSERT INTO jobs (id, kind, input, status, activity, result, error, "
                    "delivery_kind, usage, created_at, updated_at, owner_device_id, attempt, revision) "
                    "VALUES ('j1', 'research', '{}', 'running', 'starting', NULL, NULL, "
                    "NULL, NULL, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00', ?, 1, 0)",
                    (device_id,),
                )
                await connection.execute(
                    "INSERT INTO session_jobs (id, session_id, job_id, tool_call_id) "
                    "VALUES (?, ?, 'j1', 'call-1')",
                    (f"{session.id}:j1", session.id),
                )
                await connection.execute(
                    "INSERT INTO sync_log (entity, op, entity_id, session_id, payload, "
                    "origin_device_id, origin_seq, created_at) "
                    "VALUES ('job', 'upsert', 'j1', NULL, "
                    "json_object('id','j1','kind','research','input',json('{}'),'status','running',"
                    "'activity','starting','result',NULL,'error',NULL,'delivery_kind',NULL,"
                    "'usage',NULL,'created_at','2026-01-01T00:00:00+00:00',"
                    "'updated_at','2026-01-01T00:00:00+00:00','owner_device_id',?,'attempt',1,'revision',0), "
                    "?, 99, '2026-01-01T00:00:00+00:00')",
                    (device_id, device_id),
                )
            await migrate(database)
            await migrate(database)
            jobs = JobsStore(database)
            current = await jobs.get("j1", session.id)
            assert current is not None and current.generation == 0
            changes, _, _ = await SyncStore(database).list_changes_since(0)
            assert any(c.entity == "job" and c.entity_id == "j1" for c in changes)
            assert await jobs.advance_attempt(current, device_id, "auto")
            auto = await jobs.get("j1", session.id)
            assert auto is not None and (auto.generation, auto.attempt) == (0, 2)
            assert await jobs.advance_attempt(auto, "other", "explicit", explicit=True)
            explicit = await jobs.get("j1", session.id)
            assert explicit is not None and (explicit.generation, explicit.attempt) == (
                1,
                3,
            )

    asyncio.run(run())


def test_fresh_peer_syncs_after_deleted_and_replaced_visual_jobs_while_surviving_keeps_image(
    tmp_path: Path,
):
    from verstehen.sync.images import image_path

    async def save_visual_result(app, job, png_bytes: bytes) -> str:
        saved = save_attachment(png_bytes, "png", app.state.data_dir)
        sha = saved.sha256
        result = {
            "svg": "<svg/>",
            "notes": "Figure",
            "image": {
                "snapshot_id": sha,
                "extension": "png",
                "width": 1,
                "height": 1,
            },
        }
        assert await JobsStore(app.state.database).update_running(
            job.id,
            JobPatch(
                status="done",
                activity="finished",
                result=result,
                delivery=JobDelivery(kind="result", status="pending"),
            ),
            worker=job,
        )
        return sha

    async def prune_images_now(app) -> None:
        referenced = await SessionsStore(
            app.state.database
        ).list_referenced_image_hashes()
        images_dir = app.state.data_dir / "images"
        if images_dir.is_dir():
            for file in images_dir.iterdir():
                if file.stem not in referenced:
                    file.unlink()

    async def run() -> None:
        pair1, pair2 = tmp_path / "pair1", tmp_path / "pair2"
        pair1.mkdir()
        pair2.mkdir()
        async with two_backends(pair1) as (server, laptop1, token1):
            # Revoke the default paired device so cleanup prunes orphaned blobs.
            device = await server.state.devices_store.verify(token1)
            assert device is not None
            await server.state.devices_store.revoke(device.id)

            server_sessions = SessionsStore(server.state.database)
            server_jobs = JobsStore(server.state.database)

            # 1. Deleted visual job + cleanup.
            deleted_session = await server_sessions.create("Deleted visual")
            deleted_job = await server_jobs.create(
                deleted_session.id, "visual", "call-del", {"prompt": "draw 1"}
            )
            sha_deleted = await save_visual_result(server, deleted_job, b"png-deleted")
            await server_sessions.delete(deleted_session.id)
            await prune_images_now(server)
            assert not image_path(server.state.data_dir, sha_deleted, "png").exists()

            # 2. Superseded visual job result + cleanup.
            replaced_session = await server_sessions.create("Replaced visual")
            replaced_job = await server_jobs.create(
                replaced_session.id, "visual", "call-rep", {"prompt": "draw 2"}
            )
            sha_old = await save_visual_result(server, replaced_job, b"png-old-attempt")
            # Simulate an explicit replacement winning over attempt 1.
            sha_new = save_attachment(
                b"png-new-attempt", "png", server.state.data_dir
            ).sha256
            server_id = await SyncStore(server.state.database).device_id()
            async with server.state.database.transaction() as connection:
                await connection.execute(
                    "UPDATE jobs SET generation = 1, attempt = 2, revision = 1, "
                    "owner_device_id = ?, result = ? WHERE id = ?",
                    (
                        server_id,
                        f'{{"svg":"<svg/>","notes":"v2","image":{{"snapshot_id":"{sha_new}","extension":"png","width":1,"height":1}}}}',
                        replaced_job.id,
                    ),
                )
                await log_job(connection, replaced_job.id)
            await prune_images_now(server)
            assert not image_path(server.state.data_dir, sha_old, "png").exists()
            assert image_path(server.state.data_dir, sha_new, "png").exists()

            # 3. Shared visual job with one deleted session and one surviving session.
            gone_session = await server_sessions.create("Shared gone")
            surviving_session = await server_sessions.create("Shared surviving")
            shared_job = await server_jobs.create(
                gone_session.id, "visual", "call-shared", {"prompt": "draw 3"}
            )
            surviving_link = JobLink(
                id=f"{surviving_session.id}:{shared_job.id}",
                session_id=surviving_session.id,
                job_id=shared_job.id,
                tool_call_id="call-shared",
            )
            async with server.state.database.transaction() as connection:
                await connection.execute(
                    "INSERT INTO session_jobs (id, session_id, job_id, tool_call_id) "
                    "VALUES (?, ?, ?, ?)",
                    (
                        surviving_link.id,
                        surviving_link.session_id,
                        surviving_link.job_id,
                        surviving_link.tool_call_id,
                    ),
                )
                await log_job_link(connection, surviving_link)
            sha_shared = await save_visual_result(server, shared_job, b"png-shared")
            await server_sessions.delete(gone_session.id)
            await prune_images_now(server)
            assert image_path(server.state.data_dir, sha_shared, "png").exists()

            # Fresh peer pairs and pulls full history from seq 0.
            _, fresh_token = await server.state.devices_store.create("Fresh laptop")
            await laptop1.state.sync_service.configure(
                "http://server.local", fresh_token
            )
            await sync(laptop1)
            state = await laptop1.state.sync_store.read_state()
            _, latest_seq, _ = await server.state.sync_store.list_changes_since(0)
            assert state.last_pulled_seq == latest_seq
            assert (
                await JobsStore(laptop1.state.database).get(
                    shared_job.id, surviving_session.id
                )
                is not None
            )
            assert image_path(laptop1.state.data_dir, sha_new, "png").is_file()
            assert image_path(laptop1.state.data_dir, sha_shared, "png").is_file()
            assert not image_path(laptop1.state.data_dir, sha_deleted, "png").exists()
            assert not image_path(laptop1.state.data_dir, sha_old, "png").exists()

            # A still-referenced image that is genuinely missing on server must NOT be ignored.
            image_path(server.state.data_dir, sha_shared, "png").unlink()
            async with two_backends(pair2) as (_unused, fresh2, _t2):
                transport = httpx2.ASGITransport(app=server)
                fresh2.state.sync_service._client = lambda url, tok: httpx2.AsyncClient(
                    transport=transport,
                    base_url=url,
                    headers={"Authorization": f"Bearer {tok}"},
                )
                _, token2 = await server.state.devices_store.create("Fresh laptop 2")
                await fresh2.state.sync_service.configure("http://server.local", token2)
                result = await fresh2.state.sync_service.sync_now()
                assert result.status == "error"
                assert sha_shared in (result.last_error or "")

    asyncio.run(run())


def test_removing_and_recreating_mapping_prunes_context_for_direct_inherited_and_active_sessions(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server, laptop, _token):
            laptop.state.settings = laptop.state.settings.__class__(
                data_dir=laptop.state.data_dir, verify_token="trusted-window"
            )
            _, admin_token = await server.state.devices_store.create(
                "Managed laptop", manages_files=True
            )
            transport = httpx2.ASGITransport(app=server)
            laptop.state.server_proxy.client_factory = lambda: httpx2.AsyncClient(
                transport=transport
            )
            await laptop.state.sync_service.configure(
                "http://server.local", admin_token
            )
            laptop_root, server_root = tmp_path / "lap", tmp_path / "srv"
            for root in (laptop_root, server_root):
                (root / "nested").mkdir(parents=True)
                (root / "nested" / "notes.md").write_text("hello")

            graph = laptop.state.graph_service
            folder = (
                await graph.organize(
                    {"action": "create-folder", "name": "Course", "parent_id": None}
                )
            ).created_folder_id
            assert folder
            session = await SessionsStore(laptop.state.database).create("Active lesson")
            assert await FolderFilesStore(laptop.state.database).save(
                folder, [AttachedPath(path=str(laptop_root / "nested"), kind="folder")]
            )
            await graph.organize(
                {
                    "action": "move",
                    "id": session.id,
                    "kind": "source",
                    "parent_id": folder,
                }
            )
            assert await SessionFilesStore(laptop.state.database).save_attachments(
                session.id,
                [
                    AttachedPath(
                        path=str(laptop_root / "nested" / "notes.md"), kind="file"
                    )
                ],
            )
            await sync(laptop)

            body = {"laptop_root": str(laptop_root), "server_root": str(server_root)}
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=laptop),
                base_url="http://127.0.0.1",
                cookies={TOKEN_COOKIE: "trusted-window"},
            ) as admin:
                first = (await admin.post("/api/file-mappings", json=body)).json()
                first_id = first["id"]
                await sync(laptop)
                await sync(laptop)

                server_files = SessionFilesStore(server.state.database)
                server_turns = server.state.turn_service
                roots_before = await server_files.roots(
                    session.id, include_portable=True
                )
                assert {item.path for item in roots_before} == {
                    f"mapped:{first_id}/nested/notes.md",
                    f"mapped:{first_id}/nested",
                }
                block_before = await server_turns.attached_files_block(session.id)
                assert f"mapped:{first_id}/nested/notes.md" in block_before
                assert f"mapped:{first_id}/nested" in block_before

                # Simulate an already-active session on the server.
                runtime = server.state.runtimes.get(session.id)
                state = TurnState(
                    session_id=session.id,
                    runtime=runtime,
                    input=TurnInput(type="text", text="continue"),
                    role="teacher",
                    first_appended_id="e-1",
                )
                await server_turns.sync_attached_files(state)
                assert runtime.attached_files is not None
                assert {
                    item.path for item in runtime.attached_files.announced_roots
                } == {
                    f"mapped:{first_id}/nested/notes.md",
                    f"mapped:{first_id}/nested",
                }

                # Remove the mapping and continue the active session on the server.
                assert (
                    await admin.delete(f"/api/file-mappings/{first_id}")
                ).status_code == 200
                await sync(laptop)
                await sync(laptop)

                assert await server_files.roots(session.id, include_portable=True) == []
                assert await server_turns.attached_files_block(session.id) == ""
                await server_turns.sync_attached_files(state)
                assert runtime.attached_files.announced_roots == []
                assert any(
                    "Removed" in text and f"mapped:{first_id}/nested/notes.md" in text
                    for _, _, text in runtime.attached_files.updates
                )
                assert any(
                    "Removed" in text and f"mapped:{first_id}/nested" in text
                    for _, _, text in runtime.attached_files.updates
                )

                # Recreate the mapping: must advertise only the new ID, with no duplicate.
                second = (await admin.post("/api/file-mappings", json=body)).json()
                second_id = second["id"]
                assert second_id != first_id
                await sync(laptop)
                await sync(laptop)

                roots_after = await server_files.roots(
                    session.id, include_portable=True
                )
                assert [item.path for item in roots_after] == [
                    f"mapped:{second_id}/nested/notes.md",
                    f"mapped:{second_id}/nested",
                ]
                block_after = await server_turns.attached_files_block(session.id)
                assert first_id not in block_after
                assert f"mapped:{second_id}/nested/notes.md" in block_after
                assert f"mapped:{second_id}/nested" in block_after
                await server_turns.sync_attached_files(state)
                assert [
                    item.path for item in runtime.attached_files.announced_roots
                ] == [
                    f"mapped:{second_id}/nested/notes.md",
                    f"mapped:{second_id}/nested",
                ]
                access = await session_source_access(
                    server.state.job_service.job_runner.settings_store,
                    server_files,
                    session.id,
                    server.state.data_dir,
                )
                assert (
                    access.resolve(f"mapped:{second_id}/nested/notes.md")
                    == server_root / "nested" / "notes.md"
                )

    asyncio.run(run())


@pytest.mark.parametrize("first_pull_sees_marker", [False, True])
def test_synced_server_job_delivers_once_when_both_devices_focused(
    tmp_path: Path, first_pull_sees_marker: bool
):
    import json

    from verstehen.store.entries import (
        AssistantEntry,
        EntriesStore,
        MarkerEntry,
        TextPart,
        UserEntry,
    )

    script = tmp_path / "script.json"
    script.write_text(json.dumps([{"text": "Teacher reply after research."}]))

    async def run() -> None:
        async with two_backends(tmp_path, scripts=(script, script)) as (
            server,
            laptop,
            token,
        ):
            await laptop.state.sync_service.configure("http://server.local", token)
            pick = ModelPick(account="fake", model="fake")
            for app in (server, laptop):
                await app.state.job_service.job_runner.settings_store.write(
                    Settings(models=ModelSlots(cheap=pick, strong=pick))
                )

            session = await SessionsStore(server.state.database).create(
                "Shared focus lesson"
            )
            await EntriesStore(server.state.database).append(
                session.id,
                [
                    UserEntry(text="Teach me waves."),
                    AssistantEntry(parts=[TextPart(text="Starting research.")]),
                ],
            )
            job = await JobsStore(server.state.database).create(
                session.id, "research", "call-r1", {"question": "What is a wave?"}
            )
            await sync(laptop)

            # Focus both phone (server) and laptop on the same idle lesson.
            server_delivery = server.state.turn_service.delivery_service
            laptop_delivery = laptop.state.turn_service.delivery_service
            server_delivery.focus["phone"] = (1, session.id)
            laptop_delivery.focus["laptop"] = (1, session.id)

            # Gate the server's turn model call so the server turn stays running while
            # the laptop performs its pull(s).
            server_turn_started = asyncio.Event()
            release_server_turn = asyncio.Event()
            orig_run = server.state.turn_service.run

            async def gated_run(state):
                server_turn_started.set()
                await release_server_turn.wait()
                return await orig_run(state)

            server.state.turn_service.run = gated_run  # type: ignore[method-assign]

            # Optionally hold the server's wake so the laptop's first pull sees the
            # finished job before the server writes its delivery marker.
            server_wake_requested = asyncio.Event()
            allow_server_wake = asyncio.Event()
            if first_pull_sees_marker:
                allow_server_wake.set()
            orig_start_wake = server_delivery.start_wake

            async def gated_start_wake(session_id: str):
                server_wake_requested.set()
                await allow_server_wake.wait()
                return await orig_start_wake(session_id)

            server_delivery.start_wake = gated_start_wake

            # Controllable wait on the laptop so the test never sleeps for real.
            laptop_wait_entered = asyncio.Event()
            release_laptop_wait = asyncio.Event()

            async def controlled_wait() -> None:
                laptop_wait_entered.set()
                await release_laptop_wait.wait()

            laptop_delivery.synced_wake_wait = controlled_wait

            finish_task: asyncio.Task[None] | None = None
            try:
                finish_task = asyncio.create_task(
                    server.state.job_service.job_runner.finish(
                        job, ResearchResult(brief="Waves transfer energy.")
                    )
                )
                if first_pull_sees_marker:
                    await asyncio.wait_for(finish_task, timeout=5.0)
                    await asyncio.wait_for(server_turn_started.wait(), timeout=5.0)
                    await sync(laptop)
                    assert not laptop_wait_entered.is_set()
                    assert laptop.state.runtimes.get(session.id).run is None
                else:
                    await asyncio.wait_for(server_wake_requested.wait(), timeout=5.0)
                    await sync(laptop)
                    await asyncio.wait_for(laptop_wait_entered.wait(), timeout=5.0)
                    allow_server_wake.set()
                    await asyncio.wait_for(finish_task, timeout=5.0)
                    await asyncio.wait_for(server_turn_started.wait(), timeout=5.0)
                    assert server.state.runtimes.get(session.id).run is not None
                    release_laptop_wait.set()
                    for task in list(laptop_delivery._synced_wakes.values()):
                        await asyncio.wait_for(task, timeout=5.0)
                    assert laptop.state.runtimes.get(session.id).run is None

                release_server_turn.set()
                server_run = server.state.runtimes.get(session.id).run
                if server_run is not None:
                    await asyncio.wait_for(server_run.closed(), timeout=5.0)
                await sync(laptop)
            finally:
                allow_server_wake.set()
                release_laptop_wait.set()
                release_server_turn.set()
                if finish_task is not None and not finish_task.done():
                    finish_task.cancel()
                    await asyncio.gather(finish_task, return_exceptions=True)

            for app in (server, laptop):
                sessions = await SessionsStore(app.state.database).list()
                assert [s.title for s in sessions] == ["Shared focus lesson"]
                entries = await EntriesStore(app.state.database).list(session.id)
                markers = [
                    e
                    for e in entries
                    if isinstance(e, MarkerEntry) and e.marker_type == "subagent-steer"
                ]
                replies = [
                    e
                    for e in entries
                    if isinstance(e, AssistantEntry)
                    and any(
                        getattr(p, "text", "") == "Teacher reply after research."
                        for p in e.parts
                    )
                ]
                assert len(markers) == 1
                assert len(replies) == 1

    asyncio.run(run())


@pytest.mark.parametrize("fail_second_pull", [False, True])
def test_synced_job_delivers_on_laptop_when_server_unfocused_or_second_pull_fails(
    tmp_path: Path, fail_second_pull: bool
):
    import json

    from verstehen.store.entries import (
        AssistantEntry,
        EntriesStore,
        MarkerEntry,
        TextPart,
        UserEntry,
    )

    script = tmp_path / "script.json"
    script.write_text(json.dumps([{"text": "Laptop delivered research."}]))

    async def run() -> None:
        async with two_backends(tmp_path, scripts=(script, script)) as (
            server,
            laptop,
            token,
        ):
            await laptop.state.sync_service.configure("http://server.local", token)
            pick = ModelPick(account="fake", model="fake")
            for app in (server, laptop):
                await app.state.job_service.job_runner.settings_store.write(
                    Settings(models=ModelSlots(cheap=pick, strong=pick))
                )

            session = await SessionsStore(server.state.database).create(
                "Laptop wake lesson"
            )
            await EntriesStore(server.state.database).append(
                session.id,
                [
                    UserEntry(text="Teach me optics."),
                    AssistantEntry(parts=[TextPart(text="Starting research.")]),
                ],
            )
            job = await JobsStore(server.state.database).create(
                session.id, "research", "call-r2", {"question": "What is refraction?"}
            )
            await sync(laptop)

            # Only the laptop is focused; the server has no focused client.
            laptop_delivery = laptop.state.turn_service.delivery_service
            laptop_delivery.focus["laptop"] = (1, session.id)

            async def instant_wait() -> None:
                return None

            laptop_delivery.synced_wake_wait = instant_wait
            if fail_second_pull:

                async def failing_pull() -> None:
                    raise RuntimeError("network unreachable")

                laptop_delivery.pull_before_wake = failing_pull

            # Finish on server, then pull onto laptop to trigger synced jobs-changed.
            await server.state.job_service.job_runner.finish(
                job, ResearchResult(brief="Light bends at boundaries.")
            )
            await sync(laptop)

            # Wait for the laptop's delayed wake task and resulting turn to finish.
            deadline = asyncio.get_running_loop().time() + 5.0
            while asyncio.get_running_loop().time() < deadline:
                entries = await EntriesStore(laptop.state.database).list(session.id)
                if any(
                    isinstance(e, AssistantEntry)
                    and any(
                        getattr(p, "text", "") == "Laptop delivered research."
                        for p in e.parts
                    )
                    for e in entries
                ):
                    break
                await asyncio.sleep(0.02)

            entries = await EntriesStore(laptop.state.database).list(session.id)
            markers = [
                e
                for e in entries
                if isinstance(e, MarkerEntry) and e.marker_type == "subagent-steer"
            ]
            assert len(markers) == 1
            assert any(
                isinstance(e, AssistantEntry)
                and any(
                    getattr(p, "text", "") == "Laptop delivered research."
                    for p in e.parts
                )
                for e in entries
            )

    asyncio.run(run())


def test_deleting_session_stops_running_worker_and_rejects_late_writes(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server, laptop, _token):
            session = await SessionsStore(laptop.state.database).create(
                "Delete running job"
            )
            jobs = JobsStore(laptop.state.database)
            job = await jobs.create(
                session.id, "research", "call-run", {"question": "Running question"}
            )
            runner = laptop.state.job_service.job_runner
            started = asyncio.Event()
            release = asyncio.Event()

            async def slow_work(_job):
                started.set()
                await release.wait()
                return ResearchResult(brief="Late result")

            runner.work = slow_work  # type: ignore[method-assign]
            runner.start(job.id)
            await asyncio.wait_for(started.wait(), timeout=5.0)
            assert runner.is_live(job.id)

            assert await laptop.state.session_service.delete(session.id) is None

            deadline = asyncio.get_running_loop().time() + 5.0
            while (
                runner.is_live(job.id) and asyncio.get_running_loop().time() < deadline
            ):
                await asyncio.sleep(0.01)
            assert not runner.is_live(job.id)

            # Late worker writes must be rejected cleanly without error or resurrection.
            assert not await jobs.update_running(
                job.id, JobPatch(activity="late progress"), worker=job
            )
            await jobs.publish_progress(job)
            async with laptop.state.database.read() as connection:
                assert not await connection.execute_fetchall(
                    "SELECT 1 FROM jobs WHERE id = ?", (job.id,)
                )

    asyncio.run(run())
