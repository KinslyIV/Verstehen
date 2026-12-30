import asyncio
import subprocess
from pathlib import Path
from threading import Event

import pytest

from verstehen.session import external_conversations
from verstehen.session.external_conversations import (
    ConversationKey,
    ExternalConversationService,
    NativeTranscript,
    SubmittedMessage,
    SubmittedTranscript,
)
from verstehen.store import code_projects
from verstehen.store.database import open_database
from verstehen.store.migrate import migrate


def submitted(*ids: str) -> SubmittedTranscript:
    return SubmittedTranscript(
        messages=[
            SubmittedMessage(id=message_id, role="user", text=f"Explain {message_id}")
            for message_id in ids
        ],
    )


def generic(conversation_id: str) -> ConversationKey:
    return ConversationKey(agent="generic", conversation_id=conversation_id)


def git(folder: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-C",
            str(folder),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            *args,
        ],
        check=True,
        capture_output=True,
    )


def test_worktrees_and_subdirectories_reuse_a_local_code_session(tmp_path: Path):
    async def scenario():
        root, worktree = tmp_path / "main", tmp_path / "linked"
        root.mkdir()
        git(root, "init")
        git(root, "commit", "--allow-empty", "-m", "initial")
        git(root, "worktree", "add", "--detach", str(worktree))
        nested = worktree / "nested"
        nested.mkdir()
        nested_main = root / "nested"
        nested_main.mkdir()

        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            service = ExternalConversationService(database)
            embedded = service.sessions_store.new_session("Existing", kind="code")
            async with database.transaction() as connection:
                await service.sessions_store.insert(connection, embedded)
                await service.code_sessions_store.create(
                    connection, embedded.id, str(nested_main)
                )

            first, second = await asyncio.gather(
                service.activate(generic("first"), root, submitted("1")),
                service.activate(generic("second"), nested, submitted("1")),
            )
            assert first.session_id == second.session_id == embedded.id
            assert [session.id for session in await service.sessions_store.list()] == [
                embedded.id
            ]

    asyncio.run(scenario())


def test_regular_folders_use_the_canonical_working_directory(tmp_path: Path):
    async def scenario():
        folder, alias = tmp_path / "folder", tmp_path / "alias"
        folder.mkdir()
        alias.symlink_to(folder, target_is_directory=True)
        nested = folder / "nested"
        nested.mkdir()

        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            service = ExternalConversationService(database)
            first = await service.activate(generic("first"), alias, submitted("1"))
            second = await service.activate(generic("second"), folder, submitted("1"))
            third = await service.activate(generic("third"), nested, submitted("1"))

            assert first.session_id == second.session_id != third.session_id
            for state, expected in [(first, folder), (third, nested)]:
                code = await service.code_sessions_store.get(state.session_id)
                assert code is not None
                assert Path(code.folder) == expected
                assert code.layout is None

    asyncio.run(scenario())


def test_project_discovery_leaves_the_database_available_and_rechecks_candidates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    async def scenario():
        finding, finish = Event(), Event()
        find_match = code_projects.find_matching_session

        def find_matching_session(project, folders):
            finding.set()
            assert finish.wait(timeout=5)
            return find_match(project, folders)

        monkeypatch.setattr(
            code_projects, "find_matching_session", find_matching_session
        )
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            service = ExternalConversationService(database)
            pending = asyncio.create_task(
                service.activate(generic("conversation"), tmp_path, submitted("1"))
            )
            embedded = service.sessions_store.new_session("Embedded", kind="code")
            try:
                assert await asyncio.to_thread(finding.wait, 5)
                async with asyncio.timeout(3), database.transaction() as connection:
                    await service.sessions_store.insert(connection, embedded)
                    await service.code_sessions_store.create(
                        connection, embedded.id, str(tmp_path)
                    )
            finally:
                finish.set()
                state = await pending
            assert state.session_id == embedded.id

    asyncio.run(scenario())


def test_pause_resume_and_reactivation_after_reopening_the_database(
    tmp_path: Path,
):
    async def scenario():
        key = generic("a-conversation")
        path = tmp_path / "test.db"
        async with open_database(path) as database:
            await migrate(database)
            service = ExternalConversationService(database)
            assert await service.status(key) is None
            assert await service.capture(key, submitted("first")) is None

            first = await service.activate(key, tmp_path, submitted("first"))
            assert first.active and first.source == "submitted"
            assert await service.capture(key, submitted("first", "second")) == first
            paused = await service.pause(key)
            assert paused is not None and not paused.active

        async with open_database(path) as database:
            service = ExternalConversationService(database)
            assert await service.status(key) == paused
            assert (
                await service.capture(key, submitted("first", "second", "gap"))
                == paused
            )
            history = await service.conversations_store.history(first.session_id)
            assert [message.id for message in history[key]] == ["first", "second"]
            assert (
                await service.activate(
                    key, tmp_path, submitted("first", "second", "gap")
                )
                == first
            )
            assert (
                await service.capture(key, submitted("first", "second", "gap", "new"))
                == first
            )
            assert await service.capture(key, submitted("first", "second")) == first

            history = await service.conversations_store.history(first.session_id)
            assert [message.id for message in history[key]] == [
                "first",
                "second",
                "gap",
                "new",
            ]
            async with database.read() as connection:
                assert await connection.execute_fetchall(
                    "SELECT entity FROM sync_log WHERE session_id = ?",
                    (first.session_id,),
                ) == [("session",)]
            assert await service.sessions_store.delete(first.session_id)
            assert await service.status(key) is None
            assert await service.conversations_store.history(first.session_id) == {}

    asyncio.run(scenario())


def test_capture_started_before_a_pause_cannot_write_after_reactivation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    async def scenario():
        key = generic("a-conversation")
        delayed = submitted("first", "stale")
        reading, finish = Event(), Event()
        read_messages = external_conversations.snapshot_messages

        def snapshot_messages(key, snapshot):
            if snapshot is delayed:
                reading.set()
                assert finish.wait(timeout=5)
            return read_messages(key, snapshot)

        monkeypatch.setattr(
            external_conversations, "snapshot_messages", snapshot_messages
        )
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            service = ExternalConversationService(database)
            first = await service.activate(key, tmp_path, submitted("first"))
            pending = asyncio.create_task(service.capture(key, delayed))
            try:
                assert await asyncio.to_thread(reading.wait, 5)
                await service.pause(key)
                await service.activate(key, tmp_path, submitted("first", "new"))
            finally:
                finish.set()
                await pending
            history = await service.conversations_store.history(first.session_id)
            assert [message.id for message in history[key]] == ["first", "new"]

    asyncio.run(scenario())


def test_generic_submissions_reject_cross_project_ids_and_changed_messages(
    tmp_path: Path,
):
    async def scenario():
        other = tmp_path / "other-project"
        other.mkdir()
        key = generic("a-conversation")
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            service = ExternalConversationService(database)
            first = await service.activate(key, tmp_path, submitted("original"))
            assert await service.activate(key, tmp_path, submitted("original")) == first
            with pytest.raises(ValueError, match="belongs to another project"):
                await service.activate(key, other, submitted("original", "unrelated"))
            paused = await service.pause(key)

            changed_messages = [
                SubmittedMessage(
                    id="original", role="assistant", text="Explain original"
                ),
                SubmittedMessage(id="original", role="user", text="Changed"),
            ]
            for changed in changed_messages:
                conflict = SubmittedTranscript([*submitted("new").messages, changed])
                with pytest.raises(
                    ValueError, match="keep their original role and text"
                ):
                    await service.activate(key, tmp_path, conflict)
                assert await service.status(key) == paused
            history = await service.conversations_store.history(first.session_id)
            assert [message.id for message in history[key]] == ["original"]
            assert len(await service.sessions_store.list()) == 1

            assert (
                await service.activate(key, tmp_path, submitted("original", "new"))
                == first
            )
            history = await service.conversations_store.history(first.session_id)
            assert [message.id for message in history[key]] == ["original", "new"]

    asyncio.run(scenario())


def test_native_agent_ids_are_independent_and_a_bad_activation_is_atomic(
    tmp_path: Path,
):
    async def scenario():
        fixtures = Path(__file__).parents[1] / "fixtures" / "code_transcripts"
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            service = ExternalConversationService(database)
            keys = [
                ConversationKey(agent=agent, conversation_id="same")
                for agent in ("pi", "omp")
            ]
            for key in keys:
                with pytest.raises(
                    ValueError, match="native agents require a transcript"
                ):
                    await service.activate(key, tmp_path, submitted("incorrect"))
                assert await service.status(key) is None
            assert await service.sessions_store.list() == []

            empty = await service.activate(
                keys[0], tmp_path, NativeTranscript(path=None)
            )
            assert empty.active
            assert await service.conversations_store.history(empty.session_id) == {}
            snapshot = NativeTranscript(fixtures / "pi.jsonl")
            pi = await service.capture(keys[0], snapshot)
            omp = await service.activate(keys[1], tmp_path, snapshot)
            assert pi is not None
            assert pi.session_id == omp.session_id
            assert pi.source == omp.source == "native"
            await service.pause(pi.key)
            assert await service.status(omp.key) == omp
            history = await service.conversations_store.history(pi.session_id)
            assert list(history) == keys
            assert [len(history[key]) for key in keys] == [6, 6]

    asyncio.run(scenario())
