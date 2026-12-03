import asyncio
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import JsonValue

from verstehen.store.code_sessions import (
    AgentConversation,
    CodeAgentConversationsStore,
    CodeSessionsStore,
)
from verstehen.store.database import Database, open_database
from verstehen.store.migrate import MIGRATIONS, migrate
from verstehen.store.sessions import Session, SessionsStore

NOW = "2026-11-26T00:00:00+00:00"


async def create_code_session(
    database: Database, folder: str, created_at: datetime | None = None
) -> Session:
    sessions_store = SessionsStore(database)
    session = sessions_store.new_session(Path(folder).name, kind="code")
    if created_at is not None:
        session.created_at = created_at
    async with database.transaction() as connection:
        await sessions_store.insert(connection, session)
        await CodeSessionsStore(database).create(connection, session.id, folder)
    return session


def test_migration_0013_widens_kind_to_code_and_keeps_every_existing_row(
    tmp_path: Path,
):
    through_0011 = tmp_path / "migrations_0011"
    through_0011.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if int(path.name.split("_", 1)[0]) <= 11:
            shutil.copy(path, through_0011 / path.name)

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database, through_0011)
            async with database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at, model_account, model_id, thinking_level) "
                    "VALUES ('s_teach', 'Teach', 'teach', ?, ?, 'acc_1', 'gpt-5', 'medium'), "
                    "('s_chat', 'Chat', 'chat', ?, ?, NULL, NULL, NULL)",
                    (NOW, NOW, NOW, NOW),
                )
                await conn.execute(
                    "INSERT INTO entries (session_id, seq, entry_id, kind, payload, created_at) "
                    "VALUES ('s_teach', 1, 'e1', 'user', '{}', ?)",
                    (NOW,),
                )
                await conn.execute(
                    "INSERT INTO usage (request_id, session_id, role, account, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, created_at) "
                    "VALUES ('req_t', 's_teach', 'teacher', 'acc_1', 'gpt-5', 10, 5, 0, 0, 0, ?)",
                    (NOW,),
                )
                await conn.execute(
                    "INSERT INTO session_create_requests (request_id, session_id) VALUES ('r1', 's_teach')"
                )
            with pytest.raises(Exception, match="CHECK constraint failed"):
                async with database.transaction() as conn:
                    await conn.execute(
                        "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                        "VALUES ('s_code', 'Code', 'code', ?, ?)",
                        (NOW, NOW),
                    )

            await migrate(database, MIGRATIONS)

            async with database.read() as conn:
                async with conn.execute(
                    "SELECT id, title, kind, created_at, updated_at, model_account, model_id, thinking_level "
                    "FROM sessions ORDER BY id"
                ) as cur:
                    assert await cur.fetchall() == [
                        ("s_chat", "Chat", "chat", NOW, NOW, None, None, None),
                        (
                            "s_teach",
                            "Teach",
                            "teach",
                            NOW,
                            NOW,
                            "acc_1",
                            "gpt-5",
                            "medium",
                        ),
                    ]
                async with conn.execute("SELECT entry_id FROM entries") as cur:
                    assert await cur.fetchall() == [("e1",)]
                async with conn.execute(
                    "SELECT request_id, session_id FROM session_create_requests"
                ) as cur:
                    assert await cur.fetchall() == [("r1", "s_teach")]
            await create_code_session(database, "/work/app")
            await SessionsStore(database).delete("s_teach")
            async with database.read() as conn:
                async with conn.execute("SELECT request_id FROM usage") as cur:
                    assert await cur.fetchall() == []
                async with conn.execute("SELECT entry_id FROM entries") as cur:
                    assert await cur.fetchall() == []
                async with conn.execute(
                    "SELECT request_id FROM session_create_requests"
                ) as cur:
                    assert await cur.fetchall() == []

    asyncio.run(run())


def test_code_session_layout_round_trip(tmp_path: Path):
    layout: JsonValue = {
        "tabs": [{"id": "t1", "panes": [{"kind": "shell"}], "split": None}]
    }

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            code_sessions_store = CodeSessionsStore(database)
            session = await create_code_session(database, "/work/app")
            created = await code_sessions_store.get(session.id)
            assert created is not None
            assert (created.folder, created.layout) == ("/work/app", None)

            assert await code_sessions_store.save_layout(session.id, layout)
            saved = await code_sessions_store.get(session.id)
            assert saved is not None
            assert saved.layout == layout

            assert not await code_sessions_store.save_layout("missing", layout)
            assert await code_sessions_store.get("missing") is None

    asyncio.run(run())


def test_recent_folders_are_newest_first_without_duplicates(tmp_path: Path):
    start = datetime(2026, 11, 26, tzinfo=UTC)

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            code_sessions_store = CodeSessionsStore(database)
            assert await code_sessions_store.recent_folders(10) == []
            for hours, folder in enumerate(
                ["/work/a", "/work/b", "/work/a", "/work/c"]
            ):
                await create_code_session(
                    database, folder, start + timedelta(hours=hours)
                )
            assert await code_sessions_store.recent_folders(10) == [
                "/work/c",
                "/work/a",
                "/work/b",
            ]
            assert await code_sessions_store.recent_folders(2) == [
                "/work/c",
                "/work/a",
            ]

    asyncio.run(run())


def test_deleting_a_session_deletes_its_code_session_row(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            sessions_store = SessionsStore(database)
            code_sessions_store = CodeSessionsStore(database)
            kept = await create_code_session(database, "/work/kept")
            deleted = await create_code_session(database, "/work/deleted")

            assert await sessions_store.delete(deleted.id)

            assert await code_sessions_store.get(deleted.id) is None
            assert await code_sessions_store.get(kept.id) is not None
            assert await code_sessions_store.recent_folders(10) == ["/work/kept"]

    asyncio.run(run())


def conversation(session_id: str, pane_id: str = "pane-1", **changes: str | None):
    fields = {
        "session_id": session_id,
        "pane_id": pane_id,
        "agent": "claude",
        "conversation_id": "conv-1",
        "transcript_path": "/home/me/.claude/projects/p/conv-1.jsonl",
        **changes,
    }
    return AgentConversation.model_validate(fields)


def test_agent_conversation_is_read_back_as_recorded(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            session = await create_code_session(database, "/work/app")
            store = CodeAgentConversationsStore(database)
            assert await store.get(session.id, "pane-1") is None
            await store.record(conversation(session.id))
            assert await store.get(session.id, "pane-1") == conversation(session.id)
            assert await store.get(session.id, "pane-2") is None

    asyncio.run(run())


def test_recording_again_replaces_the_conversation_and_keeps_a_known_transcript_path(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            session = await create_code_session(database, "/work/app")
            store = CodeAgentConversationsStore(database)
            await store.record(conversation(session.id))
            await store.record(conversation(session.id, transcript_path=None))
            kept = await store.get(session.id, "pane-1")
            assert kept is not None
            assert kept.transcript_path == "/home/me/.claude/projects/p/conv-1.jsonl"
            await store.record(
                conversation(session.id, conversation_id="conv-2", transcript_path=None)
            )
            replaced = await store.get(session.id, "pane-1")
            assert replaced is not None
            assert (replaced.conversation_id, replaced.transcript_path) == (
                "conv-2",
                None,
            )

    asyncio.run(run())


def test_deleting_a_pane_removes_only_its_conversation(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            session = await create_code_session(database, "/work/app")
            store = CodeAgentConversationsStore(database)
            await store.record(conversation(session.id, "pane-1"))
            await store.record(conversation(session.id, "pane-2"))
            await store.delete_pane(session.id, "pane-1")
            assert await store.get(session.id, "pane-1") is None
            assert await store.get(session.id, "pane-2") is not None

    asyncio.run(run())


def test_deleting_the_session_deletes_its_agent_conversations(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            session = await create_code_session(database, "/work/app")
            store = CodeAgentConversationsStore(database)
            await store.record(conversation(session.id))
            async with database.transaction() as connection:
                await connection.execute(
                    "DELETE FROM sessions WHERE id = ?", (session.id,)
                )
            assert await store.get(session.id, "pane-1") is None

    asyncio.run(run())


def test_history_keeps_every_conversation_whatever_happens_to_the_pane(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            session = await create_code_session(database, "/work/app")
            store = CodeAgentConversationsStore(database)
            await store.record(conversation(session.id, "pane-1"))
            await store.record(
                conversation(
                    session.id, "pane-1", conversation_id="conv-2", transcript_path=None
                )
            )
            await store.record(
                conversation(session.id, "pane-2", conversation_id="conv-3")
            )
            await store.record(conversation(session.id, "pane-1", transcript_path=None))
            await store.delete_pane(session.id, "pane-1")
            await store.delete_other_panes(session.id, [])

            assert await store.get(session.id, "pane-1") is None
            assert await store.get(session.id, "pane-2") is None
            history = await store.history(session.id)
            assert [(h.conversation_id, h.transcript_path) for h in history] == [
                ("conv-1", "/home/me/.claude/projects/p/conv-1.jsonl"),
                ("conv-2", None),
                ("conv-3", "/home/me/.claude/projects/p/conv-1.jsonl"),
            ]

    asyncio.run(run())


def test_deleting_the_session_deletes_its_history(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            session = await create_code_session(database, "/work/app")
            store = CodeAgentConversationsStore(database)
            await store.record(conversation(session.id))
            async with database.transaction() as connection:
                await connection.execute(
                    "DELETE FROM sessions WHERE id = ?", (session.id,)
                )
            assert await store.history(session.id) == []

    asyncio.run(run())


def test_migration_0015_copies_the_saved_conversations_into_the_history(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            older = tmp_path / "older"
            older.mkdir()
            for path in sorted(MIGRATIONS.glob("*.sql")):
                if int(path.name[:4]) <= 14:
                    (older / path.name).write_text(path.read_text())
            await migrate(database, older)
            async with database.transaction() as connection:
                await connection.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('s1', 'app', 'code', 't', 't')"
                )
                await connection.execute(
                    "INSERT INTO code_agent_conversations "
                    "(session_id, pane_id, agent, conversation_id, transcript_path, updated_at) "
                    "VALUES ('s1', 'p1', 'codex', 'thread-1', '/r.jsonl', '2026-12-01T00:00:00')"
                )
            await migrate(database, MIGRATIONS)

            assert await CodeAgentConversationsStore(database).history("s1") == [
                AgentConversation(
                    session_id="s1",
                    pane_id="p1",
                    agent="codex",
                    conversation_id="thread-1",
                    transcript_path="/r.jsonl",
                )
            ]

    asyncio.run(run())


async def migrate_to_14_with(database: Database, tmp_path: Path, statements: list[str]):
    older = tmp_path / "older"
    older.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if int(path.name[:4]) <= 14:
            (older / path.name).write_text(path.read_text())
    await migrate(database, older)
    async with database.transaction() as connection:
        for statement in statements:
            await connection.execute(statement)
    await migrate(database, MIGRATIONS)


def test_migration_0015_keeps_one_history_row_per_conversation(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate_to_14_with(
                database,
                tmp_path,
                [
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('s1', 'app', 'code', 't', 't')",
                    "INSERT INTO code_agent_conversations "
                    "(session_id, pane_id, agent, conversation_id, transcript_path, updated_at) VALUES "
                    "('s1', 'p1', 'codex', 'thread-1', '/early.jsonl', '2026-12-01T00:00:00'), "
                    "('s1', 'p2', 'codex', 'thread-1', NULL, '2026-12-02T00:00:00'), "
                    "('s1', 'p3', 'claude', 'conv-2', '/c.jsonl', '2026-12-01T12:00:00')",
                ],
            )
            async with database.read() as connection:
                async with connection.execute(
                    "SELECT conversation_id, agent, pane_id, transcript_path, recorded_at, updated_at "
                    "FROM code_agent_conversation_history ORDER BY conversation_id"
                ) as cursor:
                    rows = [tuple(row) for row in await cursor.fetchall()]

            assert rows == [
                (
                    "conv-2",
                    "claude",
                    "p3",
                    "/c.jsonl",
                    "2026-12-01T12:00:00",
                    "2026-12-01T12:00:00",
                ),
                (
                    "thread-1",
                    "codex",
                    "p2",
                    "/early.jsonl",
                    "2026-12-01T00:00:00",
                    "2026-12-02T00:00:00",
                ),
            ]

    asyncio.run(run())


def test_migration_0015_queues_one_stub_upsert_for_each_existing_code_session(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate_to_14_with(
                database,
                tmp_path,
                [
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) VALUES "
                    "('s1', 'app', 'code', '2026-12-01T00:00:00+00:00', '2026-12-01T00:00:00+00:00'), "
                    "('s2', 'lesson', 'teach', '2026-12-01T00:00:00+00:00', '2026-12-01T00:00:00+00:00')",
                    "INSERT INTO sync_log (entity, op, entity_id, session_id, payload, origin_device_id, origin_seq, created_at) "
                    "SELECT 'session', 'upsert', 's2', 's2', '{}', device_id, 7, 't' FROM sync_state",
                ],
            )
            async with database.read() as connection:
                async with connection.execute(
                    "SELECT entity, op, entity_id, origin_seq, pushed, payload FROM sync_log "
                    "WHERE entity_id = 's1'"
                ) as cursor:
                    rows = [tuple(row) for row in await cursor.fetchall()]

            assert len(rows) == 1
            entity, op, entity_id, seq, pushed, payload = rows[0]
            assert (entity, op, entity_id, seq, pushed) == (
                "session",
                "upsert",
                "s1",
                8,
                0,
            )
            session = Session.model_validate_json(payload)
            assert (session.title, session.kind) == ("app", "code")

    asyncio.run(run())


def test_migration_0018_keeps_saved_conversations_and_accepts_pi(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            older = tmp_path / "older"
            older.mkdir()
            for path in sorted(MIGRATIONS.glob("*.sql")):
                if int(path.name[:4]) <= 17:
                    (older / path.name).write_text(path.read_text())
            await migrate(database, older)
            async with database.transaction() as connection:
                await connection.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('s1', 'app', 'code', 't', 't')"
                )
            store = CodeAgentConversationsStore(database)
            claude = AgentConversation(
                session_id="s1",
                pane_id="p1",
                agent="claude",
                conversation_id="c1",
                transcript_path="/c1.jsonl",
            )
            await store.record(claude)
            await migrate(database, MIGRATIONS)

            assert await store.get("s1", "p1") == claude
            assert await store.history("s1") == [claude]
            pi = AgentConversation(
                session_id="s1",
                pane_id="p2",
                agent="pi",
                conversation_id="pi-1",
                transcript_path="/pi-1.jsonl",
            )
            await store.record(pi)
            assert await store.get("s1", "p2") == pi
            assert await store.history("s1") == [claude, pi]
            async with database.transaction() as connection:
                await connection.execute("DELETE FROM sessions WHERE id = 's1'")
            assert await store.history("s1") == []

    asyncio.run(run())
