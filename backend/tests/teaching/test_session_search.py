import asyncio
import json
import threading
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path

import pytest
from pydantic_ai.exceptions import ToolFailed

from verstehen.graph import code_transcripts
from verstehen.graph.code_transcripts import read_searchable_code_messages
from verstehen.store.code_sessions import (
    AgentConversation,
    CodeAgentConversationsStore,
    CodeSessionsStore,
)
from verstehen.store.database import open_database
from verstehen.store.entries import AssistantEntry, EntriesStore, TextPart, UserEntry
from verstehen.store.evidence_query import EvidenceStopped
from verstehen.store.external_conversations import (
    ConversationKey,
    ExternalConversationsStore,
    TranscriptMessage,
)
from verstehen.store.migrate import migrate
from verstehen.store.session_evidence import SessionEvidenceStore
from verstehen.store.sessions import SessionKind, SessionsStore
from verstehen.teaching.chat import session_search
from verstehen.teaching.chat.session_search import SessionSearch
from verstehen.teaching.session_evidence.grep import GrepInput
from verstehen.teaching.session_evidence.tools import SessionEvidenceService


class Saved:
    """Stores holding sessions of every kind, and the broad search over them."""

    def __init__(self, database):
        self.database = database
        self.sessions_store = SessionsStore(database)
        self.entries_store = EntriesStore(database)
        self.code_sessions_store = CodeSessionsStore(database)
        self.conversations_store = CodeAgentConversationsStore(database)
        self.external_store = ExternalConversationsStore(database)
        self.search = SessionSearch(
            SessionEvidenceStore(database),
            self.sessions_store.list,
            self.entries_store.list,
            partial(
                read_searchable_code_messages,
                conversations_store=self.conversations_store,
                external_store=self.external_store,
            ),
        )

    async def lesson(self, kind: SessionKind, *texts: str) -> str:
        session = await self.sessions_store.create(f"{kind} title", kind=kind)
        await self.entries_store.append(
            session.id, [UserEntry(text=text) for text in texts]
        )
        return session.id

    async def code(
        self, conversation_id: str, *messages: tuple[str, str], folder: str = "/x"
    ) -> str:
        """A Code session whose embedded pane retained these (id, text) messages."""
        session = await self.sessions_store.create("code title", kind="code")
        async with self.database.transaction() as connection:
            await self.code_sessions_store.create(connection, session.id, folder)
        await self.conversations_store.record(
            AgentConversation(
                session_id=session.id,
                pane_id="p1",
                agent="claude",
                conversation_id=conversation_id,
            )
        )
        await self.conversations_store.save_messages(
            session.id,
            conversation_id,
            [TranscriptMessage(id, "learner", text) for id, text in messages],
        )
        return session.id

    async def add_transcript(
        self, session_id: str, conversation_id: str, path: Path
    ) -> None:
        """A conversation of the session whose prose is in a transcript file."""
        await self.conversations_store.record(
            AgentConversation(
                session_id=session_id,
                pane_id=f"pane-{conversation_id}",
                agent="claude",
                conversation_id=conversation_id,
                transcript_path=str(path),
            )
        )

    async def capture_externally(
        self, session_id: str, conversation_id: str, *messages: tuple[str, str]
    ) -> ConversationKey:
        """An external conversation of `session_id`'s project."""
        key = ConversationKey(agent="claude", conversation_id=conversation_id)
        async with self.database.transaction() as connection:
            project_id = await self.code_sessions_store.bind_project(
                connection, "folder", f"/{session_id}", session_id
            )
            conversation = await self.external_store.activate(
                connection, key, project_id
            )
            await self.external_store.save_messages(
                connection,
                conversation,
                [TranscriptMessage(id, "learner", text) for id, text in messages],
            )
        return key

    async def pause(self, key: ConversationKey) -> None:
        async with self.database.transaction() as connection:
            await self.external_store.pause(connection, key)

    async def grep(self, pattern: str, kind: SessionKind | None = None, **options):
        result = await self.search.grep(GrepInput(pattern, **options), kind=kind)
        return json.loads(str(result.return_value))


@asynccontextmanager
async def saved_sessions(tmp_path: Path):
    async with open_database(tmp_path / "test.db") as database:
        await migrate(database)
        yield Saved(database)


def test_every_kind_is_searched_and_can_be_narrowed(tmp_path: Path):
    async def scenario():
        async with saved_sessions(tmp_path) as saved:
            ids: dict[SessionKind, str] = {
                "teach": await saved.lesson("teach", "eigenvalue in a lesson"),
                "practice": await saved.lesson("practice", "eigenvalue drill"),
                "chat": await saved.lesson("chat", "hello", "an eigenvalue", "bye"),
                "code": await saved.code("c1", ("m1", "eigenvalue solver")),
            }
            found = await saved.grep("Eigenvalue", ignore_case=True)
            assert {hit["session_id"] for hit in found["hits"]} == set(ids.values())
            assert found["coverage"] == {
                "sessions": 4,
                "skipped": 0,
                "complete": True,
                "scanFinished": True,
            }
            assert not any(found["truncated"].values())

            for kind, session_id in ids.items():
                only = await saved.grep("eigenvalue", kind=kind)
                assert [hit["session_id"] for hit in only["hits"]] == [session_id]
                one = await saved.grep("eigenvalue", session_id=session_id)
                assert one["coverage"]["sessions"] == 1
            assert (await saved.grep("Eigenvalue"))["hits"] == []

            [hit] = (await saved.grep("eigenvalue", kind="chat", context=1))["hits"]
            assert (hit["table"], hit["session_kind"], hit["item_index"]) == (
                "transcript",
                "chat",
                1,
            )
            assert hit["snippet"] == "[USER] an eigenvalue"
            assert [near["snippet"] for near in hit["context"]] == [
                "[USER] hello",
                "[USER] bye",
            ]
            with pytest.raises(ToolFailed, match="No session"):
                await saved.grep("x", session_id=ids["chat"], kind="code")

    asyncio.run(scenario())


def test_assistant_prose_of_a_chat_is_found(tmp_path: Path):
    async def scenario():
        async with saved_sessions(tmp_path) as saved:
            session_id = await saved.lesson("chat", "question")
            await saved.entries_store.append(
                session_id, [AssistantEntry(parts=[TextPart(text="a functor maps")])]
            )
            [hit] = (await saved.grep("functor"))["hits"]
            assert hit["item_index"] == 1

    asyncio.run(scenario())


def test_paused_external_prose_is_never_searched(tmp_path: Path):
    async def scenario():
        async with saved_sessions(tmp_path) as saved:
            embedded = await saved.code("shared", ("m1", "secret embedded"))
            other = await saved.code("own", ("m3", "secret kept"))
            key = await saved.capture_externally(
                other, "shared", ("m2", "secret external")
            )
            omp = ConversationKey(agent="omp", conversation_id="o1")
            async with saved.database.transaction() as connection:
                project_id = await saved.code_sessions_store.project_id(
                    connection, "folder", f"/{other}"
                )
                assert project_id is not None
                conversation = await saved.external_store.activate(
                    connection, omp, project_id
                )
                await saved.external_store.save_messages(
                    connection,
                    conversation,
                    [TranscriptMessage("m4", "agent", "secret omp")],
                )
            await saved.pause(key)
            await saved.pause(omp)

            for session_id in (None, embedded, other):
                found = await saved.grep("secret", session_id=session_id)
                expected = [] if session_id == embedded else ["[USER] secret kept"]
                assert [hit["snippet"] for hit in found["hits"]] == expected

    asyncio.run(scenario())


def test_a_conversation_shared_by_two_sessions_is_hit_once(tmp_path: Path):
    async def scenario():
        async with saved_sessions(tmp_path) as saved:
            embedded = await saved.code("shared", ("m1", "tensor"))
            other = await saved.code("own", ("m2", "unrelated"))
            await saved.capture_externally(other, "shared", ("m1", "tensor"))

            assert len((await saved.grep("tensor"))["hits"]) == 1
            for session_id in (embedded, other):
                scoped = await saved.grep("tensor", session_id=session_id)
                assert [hit["session_id"] for hit in scoped["hits"]] == [session_id]

    asyncio.run(scenario())


def test_bad_patterns_timeouts_and_caps_are_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        async with saved_sessions(tmp_path) as saved:
            await saved.lesson("chat", *(["needle " + "é" * 600] * 80))
            with pytest.raises(ToolFailed, match="not a valid regular expression"):
                await saved.grep("(")
            assert (await saved.grep("(", literal=True))["hits"] == []

            few = await saved.grep("needle", limit=2)
            assert len(few["hits"]) == 2
            assert few["truncated"]["hits"] and few["truncated"]["excerpts"]
            assert not few["coverage"]["scanFinished"]

            found = await saved.search.grep(GrepInput("needle", limit=100), kind=None)
            raw = str(found.return_value)
            assert len(raw.encode()) <= 32 * 1024
            assert json.loads(raw)["truncated"]["bytes"]

            monkeypatch.setattr(session_search, "DEADLINE_SECONDS", 0)
            with pytest.raises(ToolFailed, match="timed out"):
                await saved.grep("needle")

    asyncio.run(scenario())


def transcript_line(uuid: str, text: str) -> str:
    line = {"type": "user", "uuid": uuid, "message": {"content": text}}
    return json.dumps(line) + "\n"


def test_an_unreadable_code_transcript_leaves_coverage_incomplete(tmp_path: Path):
    healthy = tmp_path / "healthy.jsonl"
    healthy.write_text(transcript_line("h1", "lattice from a file"))
    broken = tmp_path / "broken.jsonl"
    broken.write_text("not json\n")

    async def scenario():
        async with saved_sessions(tmp_path) as saved:
            session_id = await saved.code("c1", ("m1", "lattice retained"))
            await saved.add_transcript(session_id, "broken", broken)
            await saved.add_transcript(session_id, "healthy", healthy)

            found = await saved.grep("lattice")
            assert [hit["snippet"] for hit in found["hits"]] == [
                "[USER] lattice retained",
                "[USER] lattice from a file",
            ]
            assert found["coverage"] == {
                "sessions": 1,
                "skipped": 1,
                "complete": False,
                "scanFinished": True,
            }

    asyncio.run(scenario())


def test_missing_and_inaccessible_code_transcripts_mark_search_incomplete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    healthy = tmp_path / "healthy.jsonl"
    healthy.write_text(transcript_line("h1", "lattice from a healthy file"))
    missing = tmp_path / "missing.jsonl"
    denied = tmp_path / "denied.jsonl"
    denied.write_text(transcript_line("d1", "lattice denied"))
    real_stat = Path.stat

    def fake_stat(self: Path, *args, **kwargs):
        if self == denied:
            raise PermissionError("permission denied")
        return real_stat(self, *args, **kwargs)

    async def scenario():
        async with saved_sessions(tmp_path) as saved:
            session_id = await saved.code("retained", ("r1", "lattice retained"))
            await saved.add_transcript(session_id, "missing", missing)
            await saved.add_transcript(session_id, "denied", denied)
            await saved.add_transcript(session_id, "healthy", healthy)
            monkeypatch.setattr(Path, "stat", fake_stat)

            found = await saved.grep("lattice")
            assert [hit["snippet"] for hit in found["hits"]] == [
                "[USER] lattice retained",
                "[USER] lattice from a healthy file",
            ]
            assert found["coverage"] == {
                "sessions": 1,
                "skipped": 2,
                "complete": False,
                "scanFinished": True,
            }

    asyncio.run(scenario())


def test_deleted_code_transcript_with_retained_prose_stays_complete(tmp_path: Path):
    deleted = tmp_path / "deleted.jsonl"

    async def scenario():
        async with saved_sessions(tmp_path) as saved:
            session_id = await saved.code("c1", ("m1", "lattice retained"))
            await saved.add_transcript(session_id, "c1", deleted)

            found = await saved.grep("lattice")
            assert [hit["snippet"] for hit in found["hits"]] == [
                "[USER] lattice retained"
            ]
            assert found["coverage"] == {
                "sessions": 1,
                "skipped": 0,
                "complete": True,
                "scanFinished": True,
            }

    asyncio.run(scenario())


@pytest.mark.parametrize("ending", ["timeout", "cancel"])
def test_an_ended_search_stops_reading_a_transcript_mid_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str
):
    transcript = tmp_path / "long.jsonl"
    transcript.write_text(
        "".join(transcript_line(f"u{index}", "needle") for index in range(200))
    )
    reading, release, stopped = threading.Event(), threading.Event(), threading.Event()
    parsed: list[int] = []
    claude_text = code_transcripts.claude_text
    read_history = code_transcripts.read_history

    def blocking_claude_text(content, number):
        parsed.append(number)
        reading.set()
        release.wait(5)
        return claude_text(content, number)

    def watched_read_history(*args, **kwargs):
        try:
            return read_history(*args, **kwargs)
        except EvidenceStopped:
            stopped.set()
            raise

    monkeypatch.setattr(code_transcripts, "claude_text", blocking_claude_text)
    monkeypatch.setattr(code_transcripts, "read_history", watched_read_history)
    if ending == "timeout":
        monkeypatch.setattr(session_search, "DEADLINE_SECONDS", 0.5)

    async def scenario():
        async with saved_sessions(tmp_path) as saved:
            session_id = await saved.code("c1")
            await saved.add_transcript(session_id, "long", transcript)
            search = asyncio.create_task(saved.grep("needle"))
            assert await asyncio.to_thread(reading.wait, 5)
            if ending == "cancel":
                search.cancel()
            expected = asyncio.CancelledError if ending == "cancel" else ToolFailed
            with pytest.raises(expected):
                await search
            release.set()
            assert await asyncio.to_thread(stopped.wait, 5)
            assert max(parsed) == code_transcripts.STOP_CHECK_LINES - 1

    asyncio.run(scenario())


def test_the_tutors_search_stays_teaching_and_practice_only(tmp_path: Path):
    async def scenario():
        async with saved_sessions(tmp_path) as saved:
            await saved.lesson("chat", "lattice")
            await saved.code("c1", ("m1", "lattice"))
            teach = await saved.lesson("teach", "lattice")
            practice = await saved.lesson("practice", "lattice")
            tutors = SessionEvidenceService(SessionEvidenceStore(saved.database))
            found = json.loads(await tutors.grep(GrepInput("lattice")))
            assert {hit["session_id"] for hit in found["hits"]} == {teach, practice}

    asyncio.run(scenario())
