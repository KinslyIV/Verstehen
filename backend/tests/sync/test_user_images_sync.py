import asyncio
import hashlib
import json
from pathlib import Path
from typing import Literal

import httpx2
import pytest

from backend.tests.sync.test_sync import two_backends
from verstehen.session.runtime import TurnRun
from verstehen.store.entries import EntriesStore, UserEntry, UserImage
from verstehen.store.sessions import SessionsStore
from verstehen.store.side_chats import (
    SideAnchor,
    SideChatsStore,
    SideExchange,
    SideThread,
)
from verstehen.store.sync import (
    InvalidSyncPayloadError,
    SyncChange,
    validate_inbound_change,
)
from verstehen.store.sync_log import is_tombstoned
from verstehen.store.usage import UsageRecord, UsageStore
from verstehen.sync.images import extract_image_refs, save_verified_image

SHA = "a" * 64
OTHER_SHA = "b" * 64


def user_image(sha256: str, extension: Literal["png", "jpeg"] = "png") -> UserImage:
    return UserImage(sha256=sha256, extension=extension, width=8, height=6)


def stored_image(
    data_dir: Path, content: bytes, extension: Literal["png", "jpeg"] = "png"
) -> UserImage:
    digest = hashlib.sha256(content).hexdigest()
    save_verified_image(data_dir, digest, extension, content)
    return user_image(digest, extension)


def entry_change(entry: UserEntry, session_id: str = "s1") -> SyncChange:
    return SyncChange(
        change_seq=1,
        entity="entry",
        op="upsert",
        entity_id=entry.entry_id,
        session_id=session_id,
        payload={
            "session_id": session_id,
            "entry_id": entry.entry_id,
            "kind": "user",
            "payload": json.loads(entry.model_dump_json()),
            "created_at": entry.created_at.isoformat(),
        },
        origin_device_id="peer",
        origin_seq=1,
        created_at=entry.created_at.isoformat(),
    )


def exchange_change(images: object, session_id: str = "s1") -> SyncChange:
    return SyncChange(
        change_seq=1,
        entity="side_exchange",
        op="upsert",
        entity_id="t1:x1",
        session_id=session_id,
        payload={
            "id": "x1",
            "thread_id": "t1",
            "session_id": session_id,
            "role": "user",
            "text": "hi",
            "images": images,
            "created_at": "2026-12-03T00:00:00+00:00",
        },
        origin_device_id="peer",
        origin_seq=1,
        created_at="2026-12-03T00:00:00+00:00",
    )


def test_user_entry_and_side_exchange_images_are_collected_as_blob_references():
    entry = UserEntry(text="", images=[user_image(SHA), user_image(OTHER_SHA, "jpeg")])
    side = exchange_change([user_image(SHA).model_dump(mode="json")])
    assert extract_image_refs([entry_change(entry), side]) == [
        (SHA, "png"),
        (OTHER_SHA, "jpeg"),
    ]
    assert extract_image_refs([entry_change(UserEntry(text="plain"))]) == []


def test_inbound_side_exchange_images_must_be_valid_user_images():
    good = [user_image(SHA).model_dump(mode="json")]
    assert validate_inbound_change(exchange_change(good)) == "s1"
    assert validate_inbound_change(exchange_change([])) == "s1"
    too_many = good * 6
    for invalid in (
        "not json",
        json.dumps(good),
        {"sha256": SHA},
        [{"sha256": "short", "extension": "png", "width": 1, "height": 1}],
        [{"sha256": SHA, "extension": "gif", "width": 1, "height": 1}],
        too_many,
    ):
        with pytest.raises(InvalidSyncPayloadError):
            validate_inbound_change(exchange_change(invalid))


def test_user_and_side_chat_images_sync_with_their_blobs(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            data_dir = laptop_app.state.data_dir
            user_image_ref = stored_image(data_dir, b"laptop-user-image")
            side_image_ref = stored_image(data_dir, b"laptop-side-image", "jpeg")
            session = await SessionsStore(laptop_app.state.database).create("Images")
            entry = UserEntry(text="", images=[user_image_ref])
            await EntriesStore(laptop_app.state.database).append(session.id, [entry])
            thread = SideThread(id="t1", anchor=SideAnchor(entry_id=entry.entry_id))
            exchange = SideExchange(role="user", text="Hm", images=[side_image_ref])
            await SideChatsStore(laptop_app.state.database).append(
                session.id, thread, exchange
            )

            await laptop_app.state.sync_service.sync_now()

            server_dir = server_app.state.data_dir
            assert await EntriesStore(server_app.state.database).list(session.id) == [
                entry
            ]
            synced = await SideChatsStore(server_app.state.database).list(session.id)
            assert synced[0].messages[0].images == [side_image_ref]
            assert (
                server_dir / "images" / f"{user_image_ref.sha256}.png"
            ).read_bytes() == b"laptop-user-image"
            assert (
                server_dir / "images" / f"{side_image_ref.sha256}.jpeg"
            ).read_bytes() == b"laptop-side-image"

    asyncio.run(run())


def test_a_push_naming_a_missing_user_image_blob_is_refused(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            session = await SessionsStore(server_app.state.database).create("S")
            schema = await server_app.state.sync_store.schema_version()
            entry = UserEntry(text="", images=[user_image(SHA)])
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                base_url="http://127.0.0.1",
            ) as client:
                for change in (
                    entry_change(entry, session.id),
                    exchange_change([user_image(SHA).model_dump(mode="json")]),
                ):
                    pushed = await client.post(
                        "/api/sync/push",
                        headers={"Authorization": f"Bearer {token}"},
                        json={
                            "device_id": "laptop",
                            "schema_version": schema,
                            "changes": [change.model_dump(mode="json")],
                        },
                    )
                    assert pushed.status_code == 409
                    assert pushed.json()["code"] == "missing_images"

    asyncio.run(run())


def test_a_peer_before_user_images_is_refused_at_the_handshake(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=server_app),
                base_url="http://127.0.0.1",
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                pushed = await client.post(
                    "/api/sync/push",
                    json={"device_id": "old", "schema_version": 16, "changes": []},
                )
            assert pushed.status_code == 409
            assert pushed.json()["code"] == "schema_mismatch"

    asyncio.run(run())


def test_the_laptop_copy_made_on_divergence_keeps_user_and_side_chat_images(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_db = laptop_app.state.database
            l_entries = EntriesStore(l_db)
            session = await SessionsStore(l_db).create("Diagram")
            user_image_ref = stored_image(laptop_app.state.data_dir, b"fork-user")
            side_image_ref = stored_image(laptop_app.state.data_dir, b"fork-side")
            base = UserEntry(text="", images=[user_image_ref])
            await l_entries.append(session.id, [base])
            thread = SideThread(id="t1", anchor=SideAnchor(entry_id=base.entry_id))
            await SideChatsStore(l_db).append(
                session.id,
                thread,
                SideExchange(role="user", text="Hm", images=[side_image_ref]),
            )
            await laptop_app.state.sync_service.sync_now()

            await l_entries.append(session.id, [UserEntry(text="Laptop offline")])
            await EntriesStore(server_app.state.database).append(
                session.id, [UserEntry(text="Server offline")]
            )
            await laptop_app.state.sync_service.sync_now()

            for app in (laptop_app, server_app):
                sessions = await SessionsStore(app.state.database).list()
                fork = next(s for s in sessions if s.title.endswith("(Laptop copy)"))
                entries = await EntriesStore(app.state.database).list(fork.id)
                assert isinstance(entries[0], UserEntry)
                assert entries[0].images == [user_image_ref]
                threads = await SideChatsStore(app.state.database).list(fork.id)
                assert threads[0].messages[0].images == [side_image_ref]

    asyncio.run(run())


def test_the_initial_snapshot_carries_side_chat_images(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            l_db = laptop_app.state.database
            side_image_ref = stored_image(laptop_app.state.data_dir, b"snapshot-side")
            created = "2026-01-01T00:00:00+00:00"
            async with l_db.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('pre-1', 'Pre', 'teach', ?, ?)",
                    (created, created),
                )
                await conn.execute(
                    "INSERT INTO side_threads (id, session_id, anchor, created_at) "
                    'VALUES (\'pt\', \'pre-1\', \'{"entry_id":"e","block_text":""}\', ?)',
                    (created,),
                )
                await conn.execute(
                    "INSERT INTO side_exchanges (id, thread_id, seq, role, text, quotes, "
                    "images, stopped, created_at) VALUES ('px', 'pt', 1, 'user', 'q', "
                    "'[]', ?, 0, ?)",
                    (json.dumps([side_image_ref.model_dump(mode="json")]), created),
                )

            await laptop_app.state.sync_service.configure("http://server.local", token)
            await laptop_app.state.sync_service.sync_now()

            synced = await SideChatsStore(server_app.state.database).list("pre-1")
            assert synced[0].messages[0].images == [side_image_ref]
            assert (
                server_app.state.data_dir / "images" / f"{side_image_ref.sha256}.png"
            ).is_file()

    asyncio.run(run())


def drop_blob(data_dir: Path, image: UserImage) -> None:
    (data_dir / "images" / f"{image.sha256}.{image.extension}").unlink()


async def logged_changes(app) -> list[SyncChange]:
    pages, since = [], 0
    while True:
        changes, since, more = await app.state.sync_store.list_changes_since(
            since, limit=1
        )
        pages.extend(changes)
        if not more:
            return pages


def test_deleting_an_unpushed_session_with_an_image_does_not_block_the_push(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_db = laptop_app.state.database
            image = stored_image(laptop_app.state.data_dir, b"deleted-before-push")
            session = await SessionsStore(l_db).create("Gone")
            await EntriesStore(l_db).append(
                session.id, [UserEntry(text="", images=[image])]
            )
            await SessionsStore(l_db).delete(session.id)
            drop_blob(laptop_app.state.data_dir, image)

            await laptop_app.state.sync_service.sync_now()

            assert (
                await SessionsStore(server_app.state.database).get(session.id) is None
            )
            async with server_app.state.database.read() as connection:
                assert await is_tombstoned(connection, "session", session.id)

    asyncio.run(run())


def test_a_server_session_deleted_with_an_image_pulls_cleanly_across_pages(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            s_db = server_app.state.database
            image = stored_image(server_app.state.data_dir, b"deleted-on-server")
            session = await SessionsStore(s_db).create("Gone")
            await EntriesStore(s_db).append(
                session.id, [UserEntry(text="", images=[image])]
            )
            await EntriesStore(s_db).append(session.id, [UserEntry(text="more")])
            await UsageStore(s_db).append(
                UsageRecord(
                    request_id="r1",
                    session_id=session.id,
                    role="tutor",
                    account="a",
                    model="m",
                    input_tokens=1,
                    output_tokens=1,
                    cache_read_tokens=0,
                    cache_write_tokens=0,
                    reasoning_tokens=0,
                )
            )
            await SessionsStore(s_db).delete(session.id)
            drop_blob(server_app.state.data_dir, image)

            kept = {(c.entity, c.op) for c in await logged_changes(server_app)}
            assert ("entry", "upsert") not in kept
            assert ("session", "upsert") not in kept
            assert {("session", "delete"), ("usage", "upsert")} <= kept

            await laptop_app.state.sync_service.sync_now()

            assert (
                await SessionsStore(laptop_app.state.database).get(session.id) is None
            )

    asyncio.run(run())


async def push_changes(
    app, token: str, changes: list[SyncChange], device_id: str, pulled_seq: int = 0
):
    schema = await app.state.sync_store.schema_version()
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app),
        base_url="http://127.0.0.1",
        headers={"Authorization": f"Bearer {token}"},
    ) as client:
        return await client.post(
            "/api/sync/push",
            json={
                "device_id": device_id,
                "schema_version": schema,
                "pulled_seq": pulled_seq,
                "changes": [change.model_dump(mode="json") for change in changes],
            },
        )


def test_a_late_push_of_an_image_entry_for_a_deleted_session_is_ignored(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            s_db = server_app.state.database
            session = await SessionsStore(s_db).create("Gone")
            await SessionsStore(s_db).delete(session.id)
            entry = UserEntry(text="", images=[user_image(SHA)])

            pushed = await push_changes(
                server_app,
                token,
                [entry_change(entry, session.id)],
                "offline-laptop",
                pulled_seq=99,
            )

            assert pushed.status_code == 200
            assert pushed.json()["accepted"] == 0
            assert pushed.json()["skipped"] == 1
            kept = {(c.entity, c.op) for c in await logged_changes(server_app)}
            assert ("entry", "upsert") not in kept
            state = await laptop_app.state.sync_service.sync_now()
            assert state.status == "idle"
            assert await EntriesStore(laptop_app.state.database).list(session.id) == []

    asyncio.run(run())


def test_a_session_deleted_on_the_server_does_not_free_the_laptop_origin_sequence(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_db = laptop_app.state.database
            first = await SessionsStore(l_db).create("First")
            await EntriesStore(l_db).append(first.id, [UserEntry(text="one")])
            await laptop_app.state.sync_service.sync_now()
            await SessionsStore(server_app.state.database).delete(first.id)
            await laptop_app.state.sync_service.sync_now()
            assert await SessionsStore(l_db).get(first.id) is None

            second = await SessionsStore(l_db).create("Second")
            await EntriesStore(l_db).append(second.id, [UserEntry(text="two")])
            await laptop_app.state.sync_service.sync_now()

            synced = await EntriesStore(server_app.state.database).list(second.id)
            assert [e.text for e in synced if isinstance(e, UserEntry)] == ["two"]

    asyncio.run(run())


def test_missing_image_for_a_deferred_session_does_not_block_other_changes(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server, _, token):
            sessions = SessionsStore(server.state.database)
            busy = await sessions.create("Busy")
            ready = await sessions.create("Ready")
            runtime = server.state.runtimes.get(busy.id)
            runtime.run = TurnRun()
            deferred = entry_change(
                UserEntry(text="", images=[user_image(SHA)]), busy.id
            )
            accepted = entry_change(UserEntry(text="ready"), ready.id)
            accepted.origin_seq = 2
            accepted.change_seq = 2
            try:
                response = await push_changes(
                    server, token, [deferred, accepted], "laptop"
                )
            finally:
                runtime.run = None
            assert response.status_code == 200
            assert response.json()["deferred_session_ids"] == [busy.id]
            entries = EntriesStore(server.state.database)
            assert await entries.list(busy.id) == []
            assert [
                entry.text
                for entry in await entries.list(ready.id)
                if isinstance(entry, UserEntry)
            ] == ["ready"]

    asyncio.run(run())


def test_a_blob_removed_while_waiting_for_the_session_lock_refuses_the_push(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            s_db = server_app.state.database
            image = stored_image(server_app.state.data_dir, b"shared-blob")
            target = await SessionsStore(s_db).create("Target")
            other = await SessionsStore(s_db).create("Other")
            await EntriesStore(s_db).append(
                other.id, [UserEntry(text="", images=[image])]
            )
            change = entry_change(UserEntry(text="", images=[image]), target.id)

            async with server_app.state.runtimes.get(target.id).lock:
                pushing = asyncio.create_task(
                    push_changes(server_app, token, [change], "laptop")
                )
                await asyncio.sleep(0.1)
                deleted = await server_app.state.session_service.delete(other.id)
                assert deleted is None
            pushed = await pushing

            assert pushed.status_code == 409
            assert pushed.json()["code"] == "missing_images"
            assert await EntriesStore(s_db).list(target.id) == []

    asyncio.run(run())


def test_a_pulled_blob_for_a_busy_session_survives_deleting_another_session(
    tmp_path: Path,
):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            l_db = laptop_app.state.database
            busy = await SessionsStore(l_db).create("Busy")
            doomed = await SessionsStore(l_db).create("Doomed")
            await laptop_app.state.sync_service.sync_now()
            image = stored_image(laptop_app.state.data_dir, b"pulled-shared")
            save_verified_image(
                server_app.state.data_dir,
                image.sha256,
                "png",
                b"pulled-shared",
            )
            await EntriesStore(l_db).append(
                doomed.id, [UserEntry(text="", images=[image])]
            )
            runtime = laptop_app.state.runtimes.get(busy.id)
            runtime.run = TurnRun()
            await EntriesStore(server_app.state.database).append(
                busy.id, [UserEntry(text="remote", images=[image])]
            )
            await laptop_app.state.sync_service.sync_now()
            assert laptop_app.state.sync_service.deferred_sessions == [busy.id]

            deleted = await laptop_app.state.session_service.delete(doomed.id)
            runtime.run = None
            flushed = await laptop_app.state.sync_service.flush_deferred(busy.id)

            assert deleted is None
            assert flushed == 1
            blob = laptop_app.state.data_dir / "images" / f"{image.sha256}.png"
            assert blob.is_file()
            entries = await EntriesStore(l_db).list(busy.id)
            assert [e.images for e in entries if isinstance(e, UserEntry)] == [[image]]

    asyncio.run(run())
