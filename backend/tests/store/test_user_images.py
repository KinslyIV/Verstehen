import asyncio
import os
import shutil
import time
from pathlib import Path
from typing import Literal

import pytest
from pydantic import ValidationError

from verstehen.session.sessions import prune_stale_unreferenced_images
from verstehen.store.database import open_database
from verstehen.store.entries import (
    ENTRY,
    MAX_USER_IMAGES,
    EntriesStore,
    FileReference,
    UserEntry,
    UserImage,
    format_user_entry_text,
    image_count_note,
)
from verstehen.store.migrate import MIGRATIONS, migrate
from verstehen.store.sessions import SessionsStore
from verstehen.store.side_chats import (
    SideAnchor,
    SideChatsStore,
    SideExchange,
    SideThread,
)

NOW = "2026-12-03T00:00:00+00:00"


def image(digit: str = "a", extension: Literal["png", "jpeg"] = "png") -> UserImage:
    return UserImage(sha256=digit * 64, extension=extension, width=30, height=20)


def test_migration_0017_adds_empty_side_exchange_images_and_keeps_existing_rows(
    tmp_path: Path,
):
    through_0016 = tmp_path / "migrations_0016"
    through_0016.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if int(path.name.split("_", 1)[0]) <= 16:
            shutil.copy(path, through_0016 / path.name)

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database, through_0016)
            async with database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('s1', 'Old', 'teach', ?, ?)",
                    (NOW, NOW),
                )
                await conn.execute(
                    "INSERT INTO side_threads (id, session_id, anchor, created_at) "
                    'VALUES (\'t1\', \'s1\', \'{"entry_id":"e1","block_text":""}\', ?)',
                    (NOW,),
                )
                await conn.execute(
                    "INSERT INTO side_exchanges (id, thread_id, seq, role, text, quotes, "
                    "stopped, created_at) VALUES ('x1', 't1', 1, 'user', 'hi', '[]', 0, ?)",
                    (NOW,),
                )
            await migrate(database)
            threads = await SideChatsStore(database).list("s1")
            assert threads[0].messages[0].images == []

    asyncio.run(run())


def test_user_image_accepts_only_normalized_formats_and_valid_digests():
    assert image(extension="jpeg").extension == "jpeg"
    for invalid in (
        {"sha256": "a" * 64, "extension": "gif", "width": 1, "height": 1},
        {"sha256": "A" * 64, "extension": "png", "width": 1, "height": 1},
        {"sha256": "a" * 63, "extension": "png", "width": 1, "height": 1},
        {"sha256": "a" * 64, "extension": "png", "width": 0, "height": 1},
    ):
        with pytest.raises(ValidationError):
            UserImage.model_validate(invalid)


def test_user_entry_images_round_trip_and_stay_out_of_the_payload_when_empty():
    assert "images" not in UserEntry(text="plain").model_dump(mode="json")
    entry = UserEntry(text="Look", images=[image("a"), image("b", "jpeg")])
    assert ENTRY.validate_json(ENTRY.dump_json(entry)) == entry
    assert ENTRY.validate_python(entry.model_dump(mode="json")) == entry
    with pytest.raises(ValidationError):
        UserEntry(text="Too many", images=[image()] * (MAX_USER_IMAGES + 1))


def test_stored_user_entries_with_images_round_trip_through_the_entries_store(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            session = await SessionsStore(database).create("S")
            entry = UserEntry(text="", images=[image()])
            store = EntriesStore(database)
            await store.append(session.id, [entry])
            assert await store.list(session.id) == [entry]

    asyncio.run(run())


def test_image_count_note_names_one_or_many_images():
    assert image_count_note(0) == ""
    assert image_count_note(1) == "[Attached image]"
    assert image_count_note(3) == "[3 attached images]"


def test_format_user_entry_text_adds_an_image_note_only_when_asked():
    with_image = UserEntry(text="Why?", images=[image()])
    assert format_user_entry_text(with_image) == "Why?"
    assert (
        format_user_entry_text(with_image, include_image_note=True)
        == "[Attached image]\n\nWhy?"
    )
    reference = FileReference(path="/a.pdf", name="a.pdf", page=2)
    both = UserEntry(text="Why?", references=[reference], images=[image(), image("b")])
    assert format_user_entry_text(both, include_image_note=True) == (
        "[Referenced file: /a.pdf, p. 2]\n\n[2 attached images]\n\nWhy?"
    )


def test_format_user_entry_text_leaves_out_empty_text():
    assert format_user_entry_text(UserEntry(text="")) == ""
    image_only = UserEntry(text="", images=[image()])
    assert format_user_entry_text(image_only, include_image_note=True) == (
        "[Attached image]"
    )
    reference = FileReference(path="/a.pdf", name="a.pdf")
    assert (
        format_user_entry_text(UserEntry(text="", references=[reference]))
        == "[Referenced file: /a.pdf]"
    )


def test_side_exchange_images_round_trip_and_default_to_none(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            session = await SessionsStore(database).create("S")
            store = SideChatsStore(database)
            thread = SideThread(id="t1", anchor=SideAnchor(entry_id="e1"))
            with_images = SideExchange(
                role="user", text="See", images=[image("a"), image("b", "jpeg")]
            )
            plain = SideExchange(role="assistant", text="Seen")
            await store.append(session.id, thread, with_images)
            await store.append(session.id, thread, plain)
            messages = (await store.list(session.id))[0].messages
            assert [message.images for message in messages] == [
                with_images.images,
                [],
            ]
            with pytest.raises(ValidationError):
                SideExchange(
                    role="user", text="x", images=[image()] * (MAX_USER_IMAGES + 1)
                )

    asyncio.run(run())


def test_orphaned_images_cover_entries_and_side_chats_and_skip_shared_hashes(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            sessions = SessionsStore(database)
            entries = EntriesStore(database)
            side_chats = SideChatsStore(database)
            first = await sessions.create("First")
            second = await sessions.create("Second")
            await entries.append(
                first.id, [UserEntry(text="a", images=[image("1"), image("2")])]
            )
            thread = SideThread(id="t1", anchor=SideAnchor(entry_id="e1"))
            await side_chats.append(
                first.id,
                thread,
                SideExchange(role="user", text="b", images=[image("3"), image("4")]),
            )
            await entries.append(second.id, [UserEntry(text="c", images=[image("2")])])
            other_thread = SideThread(id="t2", anchor=SideAnchor(entry_id="e2"))
            await side_chats.append(
                second.id,
                other_thread,
                SideExchange(role="user", text="d", images=[image("4")]),
            )
            assert await sessions.unreferenced_image_hashes(first.id) == {
                "1" * 64,
                "3" * 64,
            }
            assert await sessions.unreferenced_image_hashes(second.id) == set()

    asyncio.run(run())


def test_startup_prunes_only_stale_unreferenced_image_blobs(tmp_path: Path):
    images = tmp_path / "images"
    images.mkdir()
    day = 24 * 60 * 60

    def blob(name: str, age_seconds: float) -> Path:
        path = images / name
        path.write_bytes(b"x")
        old = time.time() - age_seconds
        os.utime(path, (old, old))
        return path

    async def referenced() -> set[str]:
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            session = await SessionsStore(database).create("S")
            await EntriesStore(database).append(
                session.id, [UserEntry(text="a", images=[image("1")])]
            )
            thread = SideThread(id="t1", anchor=SideAnchor(entry_id="e1"))
            await SideChatsStore(database).append(
                session.id,
                thread,
                SideExchange(role="user", text="b", images=[image("2")]),
            )
            return await SessionsStore(database).list_referenced_image_hashes()

    hashes = asyncio.run(referenced())
    assert hashes == {"1" * 64, "2" * 64}
    kept = [
        blob(f"{'1' * 64}.png", 3 * day),
        blob(f"{'2' * 64}.png", 3 * day),
        blob(f"{'3' * 64}.png", day / 2),
        blob("tmpabcdef", 3 * day),
        blob(f"{'4' * 64}.txt.part", 3 * day),
    ]
    (images / ("5" * 64 + ".png")).mkdir()
    stale = blob(f"{'6' * 64}.png", 2 * day)
    prune_stale_unreferenced_images(tmp_path, hashes)
    assert not stale.exists()
    assert all(path.exists() for path in kept)
    assert (images / ("5" * 64 + ".png")).is_dir()
