import asyncio
import shutil
from datetime import datetime
from pathlib import Path
from typing import cast

import pytest
from pydantic import JsonValue, ValidationError

from verstehen.store.database import Database, open_database
from verstehen.store.entries import AssistantEntry, EntriesStore, EntryUsage, TextPart
from verstehen.store.migrate import MIGRATIONS, migrate
from verstehen.store.settings import AgentSettings, ModelPick, ModelSlots, SettingsStore


def test_narrow_settings_reads_use_fresh_typed_values(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            store = SettingsStore(database)
            assert await store.read_models() == ModelSlots()
            assert await store.read_compaction_limit() is None
            assert await store.read_agent() == AgentSettings()
            await store.set("agent", {"graph_tools": False, "session_tools": "off"})
            assert await store.read_agent() == AgentSettings(graph_tools=False)
            await store.set("agent", {"session_tools": False})
            assert (await store.read_agent()).session_tools is False

            pick = ModelPick(account="test", model="selected")
            await store.set_model_slot("strong", pick)
            await store.set("compaction_limit", 5)
            assert await store.read_models() == ModelSlots(strong=pick)
            assert await store.read_compaction_limit() == 32_000

            await store.set("compaction_limit", "50000")
            with pytest.raises(ValidationError):
                await store.read_compaction_limit()
            await store.set("models", {"strong": {"account": "test", "model": ""}})
            with pytest.raises(ValidationError):
                await store.read_models()

    asyncio.run(run())


def test_migrations_apply_in_order_once(tmp_path: Path):
    directory = tmp_path / "migrations"
    directory.mkdir()
    (directory / "0002_second.sql").write_text("INSERT INTO example VALUES (2);")
    (directory / "0001_first.sql").write_text(
        "CREATE TABLE example (number INTEGER); INSERT INTO example VALUES (1);"
    )

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database, directory)
            await migrate(database, directory)
            async with database.read() as connection:
                async with connection.execute("SELECT * FROM example") as cursor:
                    assert await cursor.fetchall() == [(1,), (2,)]
                async with connection.execute(
                    "SELECT number, name, applied_at FROM schema_migrations ORDER BY number"
                ) as cursor:
                    rows = await cursor.fetchall()
                    assert [(row[0], row[1]) for row in rows] == [
                        (1, "0001_first.sql"),
                        (2, "0002_second.sql"),
                    ]
                    assert all(row[2] for row in rows)

    asyncio.run(run())


def test_failed_migration_leaves_no_trace(tmp_path: Path):
    directory = tmp_path / "migrations"
    directory.mkdir()
    (directory / "0001_broken.sql").write_text(
        "CREATE TABLE example (number INTEGER); INSERT INTO missing VALUES (1);"
    )

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            with pytest.raises(Exception, match="no such table"):
                await migrate(database, directory)
            async with database.read() as connection:
                async with connection.execute(
                    "SELECT * FROM schema_migrations"
                ) as cursor:
                    assert await cursor.fetchall() == []
                async with connection.execute(
                    "SELECT name FROM sqlite_master WHERE name = 'example'"
                ) as cursor:
                    assert await cursor.fetchall() == []
            (directory / "0001_broken.sql").write_text(
                "CREATE TABLE example (number INTEGER);"
            )
            await migrate(database, directory)

    asyncio.run(run())


def test_settings_round_trip(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            assert await settings_store.get("missing") is None
            values: list[JsonValue] = [
                {"nested": [True, None, 1, 1.25, "å"]},
                "text",
            ]
            for value in values:
                await settings_store.set("key", value)
                assert await settings_store.get("key") == value
            await settings_store.set("persistent", {"enabled": True})
            with pytest.raises(ValidationError):
                await settings_store.set("bad", cast(JsonValue, object()))
        async with open_database(tmp_path / "test.db") as database:
            assert await SettingsStore(database).get("persistent") == {"enabled": True}

    asyncio.run(run())


def test_settings_refuse_null_so_none_means_missing(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            with pytest.raises(ValueError, match="cannot be stored as null"):
                await settings_store.set("key", None)
            assert await settings_store.get("key") is None

    asyncio.run(run())


def test_wal_mode_is_on(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            async with database.read() as connection:
                for pragma, expected in (("journal_mode", "wal"), ("foreign_keys", 1)):
                    async with connection.execute(f"PRAGMA {pragma}") as cursor:
                        assert await cursor.fetchone() == (expected,)

    asyncio.run(run())


@pytest.mark.parametrize("failure", [RuntimeError, asyncio.CancelledError])
def test_failed_transaction_rolls_back_and_releases_lock(tmp_path: Path, failure):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            with pytest.raises(failure):
                async with database.transaction() as connection:
                    await connection.execute(
                        "INSERT INTO settings (key, value) VALUES ('failed', '1')"
                    )
                    raise failure()
            settings_store = SettingsStore(database)
            assert await settings_store.get("failed") is None
            await settings_store.set("after", 2)
            assert await settings_store.get("after") == 2

    asyncio.run(run())


def test_read_waits_for_transaction_commit(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            async with database.transaction() as connection:
                await connection.execute(
                    "INSERT INTO settings (key, value) VALUES ('key', '1')"
                )
                reader = asyncio.create_task(settings_store.get("key"))
                await asyncio.sleep(0)
                assert not reader.done()
            assert await reader == 1

    asyncio.run(run())


def test_double_cancellation_during_commit_reports_committed_truthfully(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            entered = asyncio.Event()
            release = asyncio.Event()
            real_commit = database._connection.commit

            async def slow_commit():
                entered.set()
                await release.wait()
                return await real_commit()

            database._connection.commit = slow_commit  # type: ignore[method-assign]

            async def write_row():
                async with database.transaction() as conn:
                    await conn.execute(
                        "INSERT INTO settings (key, value) VALUES ('k', '1')"
                    )

            task = asyncio.create_task(write_row())
            await entered.wait()
            task.cancel()
            await asyncio.sleep(0)
            task.cancel()
            await asyncio.sleep(0)
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert database.last_tx_committed is True
            assert await SettingsStore(database).get("k") == 1

    asyncio.run(run())


def test_a_cancelled_but_durable_commit_still_notifies_sync_exactly_once(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            notified: list[bool] = []
            database.on_sync_write = lambda: notified.append(database._lock.locked())
            entered = asyncio.Event()
            release = asyncio.Event()
            real_commit = database._connection.commit

            async def slow_commit():
                entered.set()
                await release.wait()
                return await real_commit()

            database._connection.commit = slow_commit  # type: ignore[method-assign]

            async def write_row():
                async with database.transaction() as conn:
                    await conn.execute(
                        "INSERT INTO settings (key, value) VALUES ('k', '1')"
                    )
                    database.mark_sync_dirty()

            task = asyncio.create_task(write_row())
            await entered.wait()
            task.cancel()
            await asyncio.sleep(0)
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert database.last_tx_committed is True
            assert notified == [False]

    asyncio.run(run())


def test_cancellation_followed_by_commit_failure_raises_cancelled_error(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            entered = asyncio.Event()
            release = asyncio.Event()

            async def failing_commit():
                entered.set()
                await release.wait()
                raise OSError("disk full")

            database._connection.commit = failing_commit  # type: ignore[method-assign]

            async def write_row():
                async with database.transaction() as conn:
                    await conn.execute(
                        "INSERT INTO settings (key, value) VALUES ('k', '1')"
                    )

            task = asyncio.create_task(write_row())
            await entered.wait()
            task.cancel()
            await asyncio.sleep(0)
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert database.last_tx_committed is False

    asyncio.run(run())


def test_invalid_migration_files_fail_before_database_changes(tmp_path: Path):
    directory = tmp_path / "migrations"
    directory.mkdir()
    (directory / "0001_a.sql").write_text("CREATE TABLE example (number INTEGER);")
    (directory / "0001_b.sql").write_text("SELECT 1;")

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            with pytest.raises(
                ValueError,
                match="renumber .*0001_b.sql: 0001 is already used by 0001_a.sql",
            ):
                await migrate(database, directory)
            async with database.read() as connection:
                async with connection.execute(
                    "SELECT name FROM sqlite_master"
                ) as cursor:
                    assert await cursor.fetchall() == []

    asyncio.run(run())


def test_migration_0010_rebuilds_sessions_with_fk_off_and_preserves_children_and_triggers(
    tmp_path: Path,
):
    through_0008 = tmp_path / "migrations_0008"
    through_0008.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if int(path.name.split("_", 1)[0]) <= 8:
            shutil.copy(path, through_0008 / path.name)

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database, through_0008)
            now = "2026-11-16T00:00:00+00:00"
            async with database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at, model_account, model_id, thinking_level) "
                    "VALUES ('s_teach', 'Teach Session', 'teach', ?, ?, 'acc_1', 'gpt-5.4', 'medium')",
                    (now, now),
                )
                await conn.execute(
                    "INSERT INTO entries (session_id, seq, entry_id, kind, payload, created_at) "
                    "VALUES ('s_teach', 1, 'e_1', 'user', '{\"text\":\"hi\"}', ?)",
                    (now,),
                )
                await conn.execute(
                    "INSERT INTO jobs (id, session_id, kind, tool_call_id, input, status, activity, created_at, updated_at) "
                    "VALUES ('j_1', 's_teach', 'research', 'tc_1', '{}', 'done', 'finished', ?, ?)",
                    (now, now),
                )
                await conn.execute(
                    "INSERT INTO artifact_views (session_id, entry_id, inverted) "
                    "VALUES ('s_teach', 'e_1', 1)"
                )
                await conn.execute(
                    "INSERT INTO side_threads (id, session_id, anchor, created_at) "
                    "VALUES ('st_1', 's_teach', '{}', ?)",
                    (now,),
                )
                await conn.execute(
                    "INSERT INTO usage (request_id, session_id, role, account, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, created_at) "
                    "VALUES ('req_1', 's_teach', 'teacher', 'acc_1', 'gpt-5.4', 10, 5, 0, 0, 0, ?)",
                    (now,),
                )

            await migrate(database, MIGRATIONS)

            async with database.read() as conn:
                async with conn.execute("PRAGMA foreign_keys") as cur:
                    assert await cur.fetchone() == (1,)
                async with conn.execute("PRAGMA foreign_key_check") as cur:
                    assert await cur.fetchall() == []
                for child_table in (
                    "entries",
                    "artifact_views",
                    "side_threads",
                ):
                    async with conn.execute(
                        f"PRAGMA foreign_key_list({child_table})"
                    ) as cur:
                        fk_rows = await cur.fetchall()
                        assert [row[2] for row in fk_rows] == ["sessions"]
                async with conn.execute("PRAGMA foreign_key_list(session_jobs)") as cur:
                    assert {row[2] for row in await cur.fetchall()} == {
                        "sessions",
                        "jobs",
                    }
                for table in (
                    "sessions",
                    "entries",
                    "jobs",
                    "session_jobs",
                    "artifact_views",
                    "side_threads",
                    "usage",
                ):
                    async with conn.execute(f"SELECT COUNT(*) FROM {table}") as cur:
                        row = await cur.fetchone()
                        assert row is not None and row[0] == 1

            async with database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('s_practice', 'Practice Session', 'practice', ?, ?)",
                    (now, now),
                )
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('s_chat', 'Chat Session', 'chat', ?, ?)",
                    (now, now),
                )
            with pytest.raises(Exception, match="CHECK constraint failed"):
                async with database.transaction() as conn:
                    await conn.execute(
                        "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                        "VALUES ('s_bad', 'Bad Session', 'invalid', ?, ?)",
                        (now, now),
                    )

            async with database.transaction() as conn:
                await conn.execute("DELETE FROM sessions WHERE id = 's_teach'")

            async with database.read() as conn:
                for table in (
                    "entries",
                    "session_jobs",
                    "artifact_views",
                    "side_threads",
                    "usage",
                ):
                    async with conn.execute(f"SELECT COUNT(*) FROM {table}") as cur:
                        row = await cur.fetchone()
                        assert row is not None and row[0] == 0

                async with conn.execute("SELECT id FROM jobs") as cur:
                    assert await cur.fetchall() == [("j_1",)]

            with pytest.raises(RuntimeError, match="Foreign key check failed"):
                async with database.transaction(foreign_keys=False) as conn:
                    await conn.execute(
                        "INSERT INTO artifact_views (session_id, entry_id, inverted) "
                        "VALUES ('missing_session', 'e_orphan', 1)"
                    )
            async with database.read() as conn:
                async with conn.execute("PRAGMA foreign_keys") as cur:
                    assert await cur.fetchone() == (1,)
                async with conn.execute("SELECT COUNT(*) FROM artifact_views") as cur:
                    row = await cur.fetchone()
                    assert row is not None and row[0] == 0

    asyncio.run(run())


def test_migration_0010_keeps_sync_state_and_outbox(tmp_path: Path):
    before_0010 = tmp_path / "migrations_before_0010"
    before_0010.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if int(path.name.split("_", 1)[0]) < 10:
            shutil.copy(path, before_0010 / path.name)
    sync_tables = (
        "sync_state",
        "sync_log",
        "sync_tombstones",
        "sync_versions",
        "sync_session_baseline",
        "sync_prompt_state",
    )

    async def snapshot(database) -> dict[str, list]:
        rows = {}
        async with database.read() as conn:
            for table in sync_tables:
                async with conn.execute(f"SELECT * FROM {table} ORDER BY 1") as cur:
                    rows[table] = list(await cur.fetchall())
        return rows

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database, before_0010)
            now = "2026-11-22T00:00:00+00:00"
            async with database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('s_1', 'Teach Session', 'teach', ?, ?)",
                    (now, now),
                )
                await conn.execute(
                    "UPDATE sync_state SET server_url = 'http://srv', last_pushed_seq = 3, "
                    "last_pulled_seq = 7, status = 'idle', ssh_user = 'tutor', "
                    "ssh_port = 2222, server_device_id = 'dev_laptop' WHERE id = 1"
                )
                await conn.execute(
                    "INSERT INTO sync_log (entity, op, entity_id, session_id, payload, "
                    "origin_device_id, origin_seq, created_at) "
                    "VALUES ('session', 'upsert', 's_1', 's_1', '{\"kind\":\"teach\"}', "
                    "'dev_a', 1, ?)",
                    (now,),
                )
                await conn.execute(
                    "INSERT INTO sync_tombstones (entity, entity_id, deleted_at, "
                    "origin_device_id) VALUES ('session', 's_gone', ?, 'dev_a')",
                    (now,),
                )
                await conn.execute(
                    "INSERT INTO sync_versions (entity, entity_id, server_seq) "
                    "VALUES ('session', 's_1', 5)"
                )
                await conn.execute(
                    "INSERT INTO sync_session_baseline (session_id, payload) "
                    "VALUES ('s_1', '{\"title\":\"Teach Session\"}')"
                )
                await conn.execute(
                    "INSERT INTO sync_prompt_state (path, sha256) VALUES (?, ?)",
                    ("shared/base.md", "a" * 64),
                )
            before = await snapshot(database)

            await migrate(database, MIGRATIONS)

            assert await snapshot(database) == before
            assert all(before[table] for table in sync_tables)

    asyncio.run(run())


def test_cancelled_inside_foreign_keys_off_transaction_restores_them(tmp_path: Path):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            inside = asyncio.Event()

            async def rebuild():
                async with database.transaction(foreign_keys=False):
                    inside.set()
                    await asyncio.sleep(60)

            task = asyncio.create_task(rebuild())
            await inside.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            async with database.read() as conn:
                async with conn.execute("PRAGMA foreign_keys") as cur:
                    assert await cur.fetchone() == (1,)

    asyncio.run(run())


def test_repeated_cancellation_while_restoring_foreign_keys_still_restores_them(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            inside = asyncio.Event()
            restoring = asyncio.Event()
            release = asyncio.Event()
            real_execute = database._connection.execute

            def slow_foreign_keys_on(sql, *args):
                if sql != "PRAGMA foreign_keys=ON":
                    return real_execute(sql, *args)

                async def delayed():
                    restoring.set()
                    await release.wait()
                    return await real_execute(sql, *args)

                return delayed()

            database._connection.execute = slow_foreign_keys_on  # type: ignore[method-assign]

            async def rebuild():
                async with database.transaction(foreign_keys=False):
                    inside.set()
                    await asyncio.sleep(60)

            task = asyncio.create_task(rebuild())
            await inside.wait()
            task.cancel()
            await restoring.wait()
            task.cancel()
            await asyncio.sleep(0)
            task.cancel()
            reader = asyncio.create_task(read_foreign_keys(database))
            await asyncio.sleep(0.01)
            assert not reader.done()
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await task
            database._connection.execute = real_execute  # type: ignore[method-assign]
            assert await reader == (1,)

    async def read_foreign_keys(database: Database):
        async with database.read() as conn:
            async with conn.execute("PRAGMA foreign_keys") as cur:
                return await cur.fetchone()

    asyncio.run(run())


def test_migration_0011_widens_kind_to_chat_preserves_rows_and_trigger(tmp_path: Path):
    through_0010 = tmp_path / "migrations_0010"
    through_0010.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if int(path.name.split("_", 1)[0]) <= 10:
            shutil.copy(path, through_0010 / path.name)

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database, through_0010)
            now = "2026-11-26T00:00:00+00:00"
            async with database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at, model_account, model_id, thinking_level) "
                    "VALUES ('s_teach', 'Teach', 'teach', ?, ?, 'acc_1', 'gpt-5', 'medium'), "
                    "('s_prac', 'Practice', 'practice', ?, ?, 'acc_1', 'gpt-5', 'low')",
                    (now, now, now, now),
                )
                await conn.execute(
                    "INSERT INTO usage (request_id, session_id, role, account, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, created_at) "
                    "VALUES ('req_p', 's_prac', 'practice', 'acc_1', 'gpt-5', 10, 5, 0, 0, 0, ?)",
                    (now,),
                )
            with pytest.raises(Exception, match="CHECK constraint failed"):
                async with database.transaction() as conn:
                    await conn.execute(
                        "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                        "VALUES ('s_chat', 'Chat', 'chat', ?, ?)",
                        (now, now),
                    )

            await migrate(database, MIGRATIONS)

            async with database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('s_chat', 'Chat', 'chat', ?, ?)",
                    (now, now),
                )
                await conn.execute(
                    "INSERT INTO usage (request_id, session_id, role, account, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, created_at) "
                    "VALUES ('req_c', 's_chat', 'chat', 'acc_1', 'gpt-5', 8, 4, 0, 0, 0, ?)",
                    (now,),
                )
            async with database.read() as conn:
                async with conn.execute(
                    "SELECT id, kind FROM sessions ORDER BY id"
                ) as cur:
                    assert await cur.fetchall() == [
                        ("s_chat", "chat"),
                        ("s_prac", "practice"),
                        ("s_teach", "teach"),
                    ]
            async with database.transaction() as conn:
                await conn.execute("DELETE FROM sessions WHERE id = 's_chat'")
            async with database.read() as conn:
                async with conn.execute(
                    "SELECT request_id FROM usage ORDER BY request_id"
                ) as cur:
                    assert await cur.fetchall() == [("req_p",)]

    asyncio.run(run())


def test_migration_0019_normalizes_legacy_lh_usage_without_touching_native_replies(
    tmp_path: Path,
):
    up_to_0018 = tmp_path / "m0018"
    up_to_0018.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if int(path.name.split("_", 1)[0]) <= 18:
            (up_to_0018 / path.name).write_bytes(path.read_bytes())

    async def run():
        async with open_database(tmp_path / "app.db") as database:
            await migrate(database, up_to_0018)
            t1 = "2026-09-01T10:00:00+00:00"
            t2 = "2026-09-02T10:00:00+00:00"
            native_id = "a1b2c3d4e5f60718293a4b5c6d7e8f90#1"
            aborted_extract_id = "b1b2c3d4e5f60718293a4b5c6d7e8f90:aborted"
            t3 = "2026-09-03T10:00:00+00:00"
            async with database.transaction() as conn:
                await conn.execute(
                    "INSERT INTO sessions (id, title, kind, created_at, updated_at) "
                    "VALUES ('s_lh', 'Imported', 'teach', ?, ?), "
                    "('s_cc', 'Imported CC', 'teach', ?, ?)",
                    (t1, t3, t1, t1),
                )
                await conn.execute(
                    "INSERT INTO usage (request_id, session_id, role, account, model, "
                    "input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, "
                    "reasoning_tokens, created_at) VALUES "
                    "('lh#1', 's_lh', 'teacher', 'chatgpt:learnharness-import', 'gpt-5', 100, 10, 5, 0, 0, ?), "
                    "('lh_openai#1', 's_lh', 'visualMaker', 'openai', 'gpt-5', 70, 5, 4, 0, 0, ?), "
                    "(?, 's_lh', 'teacher', 'claude_code', 'opus', 200, 10, 150, 40, 0, ?), "
                    "(?, 's_lh', 'extractor', 'claude_code', 'haiku', 300, 10, 100, 50, 0, ?), "
                    "('turn_cc#1', 's_cc', 'teacher', 'claude_code', 'opus', 4000, 50, 1000, 2000, 0, ?)",
                    (t1, t1, native_id, t2, aborted_extract_id, t3, t1),
                )
                lh_entry = AssistantEntry(
                    entry_id="e_lh",
                    parts=[TextPart(text="old")],
                    usage=EntryUsage(
                        input_tokens=100, output_tokens=10, cache_read_tokens=5
                    ),
                    created_at=datetime.fromisoformat(t1),
                )
                native_entry = AssistantEntry(
                    entry_id="e_native",
                    parts=[TextPart(text="new")],
                    usage=EntryUsage(
                        input_tokens=200,
                        output_tokens=10,
                        cache_read_tokens=150,
                        cache_write_tokens=40,
                    ),
                    created_at=datetime.fromisoformat(t2),
                )
                cc_entry = AssistantEntry(
                    entry_id="e_cc",
                    parts=[TextPart(text="old cc")],
                    usage=EntryUsage(
                        input_tokens=4000,
                        output_tokens=50,
                        cache_read_tokens=1000,
                        cache_write_tokens=2000,
                    ),
                    created_at=datetime.fromisoformat(t1),
                )
                for sid, seq, entry in (
                    ("s_lh", 0, lh_entry),
                    ("s_lh", 1, native_entry),
                    ("s_cc", 0, cc_entry),
                ):
                    await conn.execute(
                        "INSERT INTO entries (session_id, seq, entry_id, kind, payload, created_at) "
                        "VALUES (?, ?, ?, 'assistant', ?, ?)",
                        (
                            sid,
                            seq,
                            entry.entry_id,
                            entry.model_dump_json(),
                            entry.created_at.isoformat(),
                        ),
                    )

            await migrate(database, MIGRATIONS)

            async with database.read() as conn:
                async with conn.execute(
                    "SELECT request_id, input_tokens FROM usage ORDER BY request_id"
                ) as cur:
                    assert await cur.fetchall() == [
                        (native_id, 200),
                        (aborted_extract_id, 300),
                        ("lh#1", 105),
                        ("lh_openai#1", 74),
                        ("turn_cc#1", 7000),
                    ]
            entries = await EntriesStore(database).list("s_lh")
            assert [
                e.usage.input_tokens
                for e in entries
                if isinstance(e, AssistantEntry) and e.usage is not None
            ] == [105, 200]
            cc_entries = await EntriesStore(database).list("s_cc")
            assert [
                e.usage.input_tokens
                for e in cc_entries
                if isinstance(e, AssistantEntry) and e.usage is not None
            ] == [7000]

    asyncio.run(run())
