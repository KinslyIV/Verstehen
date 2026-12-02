import asyncio
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from verstehen.store.database import open_database
from verstehen.store.entries import (
    ENTRY,
    MAX_REFERENCE_QUOTE_CHARS,
    MAX_USER_REFERENCES,
    EntriesStore,
    FileReference,
    UserEntry,
    format_user_entry_text,
)
from verstehen.store.migrate import MIGRATIONS, migrate
from verstehen.store.session_files import (
    AttachedPath,
    OpenFileTab,
    SessionFilesStore,
    SessionViewerState,
    insert_session_files,
)
from verstehen.store.sessions import SessionsStore

NOW = "2026-12-02T00:00:00+00:00"


def test_migration_0016_adds_session_files_and_keeps_every_existing_row(tmp_path: Path):
    through_0015 = tmp_path / "migrations_0015"
    through_0015.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if int(path.name.split("_", 1)[0]) <= 15:
            shutil.copy(path, through_0015 / path.name)

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database, through_0015)
            async with database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('s1', 'Old', 'teach', ?, ?)",
                    (NOW, NOW),
                )
                await conn.execute(
                    "INSERT INTO entries (session_id, seq, entry_id, kind, payload, created_at) "
                    "VALUES ('s1', 1, 'e1', 'user', "
                    '\'{"kind":"user","entry_id":"e1","created_at":"2026-12-02T00:00:00Z","text":"hi"}\', ?)',
                    (NOW,),
                )
            await migrate(database)
            async with database.read() as conn:
                async with conn.execute("SELECT COUNT(*) FROM sessions") as cursor:
                    assert (await cursor.fetchone()) == (1,)
                async with conn.execute("SELECT COUNT(*) FROM session_files") as cursor:
                    assert (await cursor.fetchone()) == (0,)
            entries = await EntriesStore(database).list("s1")
            assert isinstance(entries[0], UserEntry)
            assert entries[0].references == []

    asyncio.run(run())


def test_session_files_round_trip_and_partial_saves_keep_the_other_column(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            sessions = SessionsStore(database)
            store = SessionFilesStore(database)
            session = await sessions.create("S")
            assert await store.get(session.id) is None

            attachments = [AttachedPath(path="/books", kind="folder")]
            assert await store.save_attachments(session.id, attachments)
            record = await store.get(session.id)
            assert record is not None
            assert record.attachments == attachments
            assert record.viewer_state == SessionViewerState()

            state = SessionViewerState(
                tabs=[OpenFileTab(path="/books/a.pdf", page=3, zoom=1.5)],
                active_path="/books/a.pdf",
                tree_open=False,
            )
            assert await store.save_viewer_state(session.id, state)
            record = await store.get(session.id)
            assert record is not None
            assert record.attachments == attachments
            assert record.viewer_state == state

            newer = [AttachedPath(path="/notes.md", kind="file")]
            assert await store.save_attachments(session.id, newer)
            record = await store.get(session.id)
            assert record is not None
            assert record.attachments == newer
            assert record.viewer_state == state

    asyncio.run(run())


def test_viewer_state_first_saves_an_empty_attachment_list_and_unknown_sessions_refuse(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            store = SessionFilesStore(database)
            session = await SessionsStore(database).create("S")
            assert await store.save_viewer_state(
                session.id, SessionViewerState(active_path="/a.md")
            )
            record = await store.get(session.id)
            assert record is not None and record.attachments == []
            assert not await store.save_attachments("missing", [])
            assert not await store.save_viewer_state("missing", SessionViewerState())

    asyncio.run(run())


def test_session_files_insert_with_the_session_and_cascade_on_delete(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            sessions = SessionsStore(database)
            store = SessionFilesStore(database)
            session = sessions.new_session("S")
            attachments = [AttachedPath(path="/books", kind="folder")]
            async with database.transaction() as connection:
                await sessions.insert(connection, session)
                await insert_session_files(
                    connection, session.id, attachments, now=datetime.now(UTC)
                )
            record = await store.get(session.id)
            assert record is not None and record.attachments == attachments
            await sessions.delete(session.id)
            assert await store.get(session.id) is None

    asyncio.run(run())


def reference(**fields) -> FileReference:
    return FileReference.model_validate({"path": "/a.pdf", "name": "a.pdf", **fields})


def test_file_reference_bounds():
    assert reference(page=1).page == 1
    for bad in ({"page": 0}, {"path": ""}, {"name": ""}):
        with pytest.raises(ValidationError):
            reference(**bad)
    assert reference(quote="  hi  ").quote == "hi"
    assert reference(quote="   ").quote is None
    assert reference(quote="x" * MAX_REFERENCE_QUOTE_CHARS).quote is not None
    with pytest.raises(ValidationError):
        reference(quote="x" * (MAX_REFERENCE_QUOTE_CHARS + 1))
    with pytest.raises(ValidationError):
        reference(quote="😀" * (MAX_REFERENCE_QUOTE_CHARS // 2 + 1))


def test_user_entry_references_are_capped_omitted_when_empty_and_round_trip():
    with pytest.raises(ValidationError):
        UserEntry(text="x", references=[reference()] * (MAX_USER_REFERENCES + 1))
    assert b"references" not in ENTRY.dump_json(UserEntry(text="x"))
    entry = UserEntry(text="x", references=[reference(page=2, quote="q")])
    assert ENTRY.validate_json(ENTRY.dump_json(entry)) == entry


def test_format_user_entry_text_puts_each_reference_above_the_text():
    assert format_user_entry_text(UserEntry(text="plain")) == "plain"
    entry = UserEntry(
        text="Why?",
        references=[
            reference(page=12, quote="Eigenvalues"),
            reference(path="/b.md", name="b.md"),
        ],
    )
    assert format_user_entry_text(entry) == (
        '[Referenced file: /a.pdf, p. 12]\n"Eigenvalues"\n\n'
        "[Referenced file: /b.md]\n\nWhy?"
    )
