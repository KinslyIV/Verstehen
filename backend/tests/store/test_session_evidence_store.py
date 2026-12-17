import asyncio
from pathlib import Path

from verstehen.store.database import open_database
from verstehen.store.entries import EntriesStore, UserEntry
from verstehen.store.migrate import migrate
from verstehen.store.session_evidence import SessionEvidenceStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.side_chats import (
    SideAnchor,
    SideChatsStore,
    SideExchange,
    SideThread,
)


def test_saved_evidence_reads_teaching_and_practice_sessions_with_side_threads(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            sessions_store = SessionsStore(database)
            entries_store = EntriesStore(database)
            created = {
                kind: await sessions_store.create(kind, None, kind)
                for kind in ("teach", "chat", "code", "practice")
            }
            for kind, session in created.items():
                await entries_store.append(
                    session.id,
                    [UserEntry(text=f"{kind} one"), UserEntry(text=f"{kind} two")],
                )
            teach = created["teach"]
            thread = SideThread(id="thread", anchor=SideAnchor(entry_id="e1"))
            await SideChatsStore(database).append(teach.id, thread, None)
            await SideChatsStore(database).append(
                teach.id, thread, SideExchange(role="user", text="aside")
            )
            await SideChatsStore(database).append(
                teach.id, SideThread(id="empty", anchor=SideAnchor(entry_id="e2")), None
            )
            private = SideThread(
                id="private", anchor=SideAnchor(entry_id="e2"), share_with_tutor=False
            )
            await SideChatsStore(database).append(
                teach.id, private, SideExchange(role="user", text="just for me")
            )

            store = SessionEvidenceStore(database)
            records = await store.read()
            expected = sorted([teach.id, created["practice"].id])
            assert [
                record.session.id for record in records if record.session is not None
            ] == expected
            by_id = {
                record.session.id: record
                for record in records
                if record.session is not None
            }
            assert [
                UserEntry.model_validate_json(payload).text
                for payload in by_id[teach.id].payloads
            ] == ["teach one", "teach two"]
            assert [t.id for t in by_id[teach.id].side_threads] == ["thread", "empty"]
            assert [m.text for m in by_id[teach.id].side_threads[0].messages] == [
                "aside"
            ]
            assert by_id[teach.id].side_threads[1].messages == []

            (only,) = await store.read(created["practice"].id)
            assert only.session is not None
            assert only.session.kind == "practice"
            assert await store.read(created["chat"].id) == []

    asyncio.run(run())


def test_corrupt_side_thread_marks_only_its_session_corrupt(tmp_path: Path):
    async def run() -> None:
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            sessions = SessionsStore(database)
            good = await sessions.create("Good", kind="teach")
            bad = await sessions.create("Bad", kind="teach")
            async with database.transaction() as connection:
                await connection.execute(
                    "INSERT INTO side_threads (id, session_id, anchor, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    ("bad-thread", bad.id, "{}", "2026-12-17T00:00:00Z"),
                )
            records = await SessionEvidenceStore(database).read()
            by_id = {
                record.session.id: record
                for record in records
                if record.session is not None
            }
            assert by_id[good.id].corrupt is False
            assert by_id[bad.id].corrupt is True

    asyncio.run(run())
