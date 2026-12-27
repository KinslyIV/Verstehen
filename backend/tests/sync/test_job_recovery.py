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
from verstehen.store.file_mappings import FileMappingsStore
from verstehen.store.folder_files import FolderFilesStore
from verstehen.store.jobs import JobDelivery, JobPatch, JobsStore, log_job
from verstehen.store.session_files import (
    AttachedPath,
    SessionFilesStore,
    SessionViewerState,
)
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import FileAccessSettings, ModelPick, ModelSlots, Settings
from verstehen.store.sync import SyncChange
from verstehen.teaching.files.access import session_source_access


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
