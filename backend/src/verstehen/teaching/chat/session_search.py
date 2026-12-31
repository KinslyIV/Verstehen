import asyncio
import threading
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass
from functools import partial
from time import monotonic
from typing import Annotated, Literal

from pydantic import Field, ValidationError
from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.messages import ToolReturn

from verstehen.store.entries import Entry
from verstehen.store.evidence_query import EvidenceStopped, ShouldStop, dumps
from verstehen.store.external_conversations import TranscriptMessage
from verstehen.store.session_evidence import SavedSessionRecord, SessionEvidenceStore
from verstehen.store.sessions import Session, SessionKind
from verstehen.teaching.chat.transcript import code_item, readable_items
from verstehen.teaching.session_evidence.grep import (
    Grep,
    GrepCoverage,
    GrepInput,
    compile_pattern,
    excerpt,
)
from verstehen.teaching.session_evidence.projection import project_session
from verstehen.teaching.session_evidence.tools import (
    DEADLINE_SECONDS,
    GREP_SESSIONS_TOOL,
)
from verstehen.teaching.tool_schema import TeachingToolSchema

SEARCH_SESSIONS_DESCRIPTION = """Find where text appears in the learner's saved sessions of every kind: teaching, practice, chat and Code. Narrow with `kind` or `session_id`. Sessions are searched most recently updated first; titles label hits and are not searched. Paused external Code conversations are not searched.

Teaching and practice hits name a `table` (`events` or `side_messages`), `session_id`, `message_index`, the matched `field` and a short `snippet`; they cover saved evidence, including shared side chats and what compaction hid from the tutor. Chat and Code hits have `table` `transcript` and an `item_index`, which is the `offset` to pass to `read_session` to read from that item.

Check `coverage` for inspected sessions and skipped sessions or conversations and whether the scan finished, and `truncated` for the hit, excerpt and 32 KiB byte caps. A timed-out search reports an error, not empty hits."""


@dataclass
class SessionGrep(Grep):
    """One search over evidence and prose sessions, sharing the hit, excerpt, and byte caps."""

    def __post_init__(self) -> None:
        super().__post_init__()
        self.loaded = self.skipped = 0
        self.seen_messages: set[str] = set()

    def load_record(self, record: SavedSessionRecord) -> bool:
        evidence = project_session(record)
        if evidence is None:
            self.skipped += 1
            return True
        self.loaded += 1
        return self.load(evidence)

    def load_entries(self, session: Session, entries: list[Entry]) -> bool:
        return self.scan_items(session, readable_items(entries))

    def load_messages(
        self, session: Session, messages: list[TranscriptMessage | None]
    ) -> bool:
        """Search a Code session, skipping messages already searched in another session."""
        items: list[str | None] = []
        for message in messages:
            if message is None or message.id in self.seen_messages:
                items.append(None)
            else:
                self.seen_messages.add(message.id)
                items.append(code_item(message))
        return self.scan_items(session, items)

    def scan_items(self, session: Session, items: Sequence[str | None]) -> bool:
        """Append one session's transcript hits; None items keep their index unsearched."""
        self.loaded += 1
        title = excerpt(session.title, 0, 0)
        for index, text in enumerate(items):
            if text is None or (match := self.search(text)) is None:
                continue
            main = excerpt(text, *match.span())
            clipped = main.clipped or title.clipped
            hit: dict[str, object] = {
                "table": "transcript",
                "session_id": session.id,
                "session_kind": session.kind,
                "item_index": index,
                "title": title.snippet,
                "snippet": main.snippet,
            }
            if self.input.context:
                nearby: list[dict[str, object]] = []
                for relative in range(-self.input.context, self.input.context + 1):
                    at = index + relative
                    if not relative or not 0 <= at < len(items):
                        continue
                    if (neighbor := items[at]) is None:
                        continue
                    preview = excerpt(neighbor, 0, 0)
                    clipped = clipped or preview.clipped
                    nearby.append(
                        {
                            "item_index": at,
                            "relative": relative,
                            "snippet": preview.snippet,
                        }
                    )
                hit["context"] = nearby
            if not self.add(hit, clipped):
                return False
        return True


@dataclass(frozen=True)
class SessionSearch:
    """Search every kind of saved session for Chat and the Code agents, never for the tutors.
    `read_code_messages` gives None for unsearchable prose, and how many transcripts it skipped.
    """

    session_evidence_store: SessionEvidenceStore
    read_sessions: Callable[[], Awaitable[list[Session]]]
    read_entries: Callable[[str], Awaitable[list[Entry]]]
    read_code_messages: Callable[
        [str, ShouldStop], Awaitable[tuple[list[TranscriptMessage | None], int]]
    ]

    async def grep(self, input: GrepInput, kind: SessionKind | None) -> ToolReturn[str]:
        """Run one search within a deadline, matching off the event loop.
        A result quoting Code prose is marked `local_only`, so it never syncs.
        """
        try:
            pattern = compile_pattern(input)
        except ValueError as error:
            raise ToolFailed(str(error)) from error
        cancelled = threading.Event()
        deadline = monotonic() + DEADLINE_SECONDS

        def should_stop() -> bool:
            return cancelled.is_set() or monotonic() > deadline

        grep = SessionGrep(input, pattern, deadline, should_stop)
        try:
            async with asyncio.timeout(DEADLINE_SECONDS):
                finished = await self._scan(grep, kind)
        except (EvidenceStopped, TimeoutError) as error:
            raise ToolFailed(
                "Session search timed out; narrow it with kind or session_id."
            ) from error
        finally:
            cancelled.set()
        coverage = GrepCoverage(
            grep.loaded, grep.skipped, finished and grep.skipped == 0, finished
        )
        result = dumps(
            {
                "hits": grep.hits,
                "truncated": grep.truncated,
                "coverage": asdict(coverage),
            }
        )
        local_only = any(hit.get("session_kind") == "code" for hit in grep.hits)
        return ToolReturn(result, metadata={"local_only": True} if local_only else None)

    async def _scan(self, grep: SessionGrep, kind: SessionKind | None) -> bool:
        session_id = grep.input.session_id
        sessions = [
            session
            for session in await self.read_sessions()
            if (session_id is None or session.id == session_id)
            and (kind is None or session.kind == kind)
        ]
        if session_id is not None and not sessions:
            raise ToolFailed(
                f"No session {session_id!r} of the requested kind. Call "
                "list_sessions_and_folders for valid session IDs."
            )
        records: dict[str, SavedSessionRecord] = {}
        if any(session.kind in ("teach", "practice") for session in sessions):
            records = {
                record.session.id: record
                for record in await self.session_evidence_store.read(session_id)
                if record.session is not None
            }
        for session in sessions:
            if session.kind == "chat":
                try:
                    entries = await self.read_entries(session.id)
                except ValidationError:
                    grep.skipped += 1
                    continue
                work = partial(grep.load_entries, session, entries)
            elif session.kind == "code":
                messages, skipped = await self.read_code_messages(
                    session.id, grep.should_stop
                )
                grep.skipped += skipped
                work = partial(grep.load_messages, session, messages)
            elif record := records.get(session.id):
                work = partial(grep.load_record, record)
            else:
                continue
            if not await asyncio.to_thread(work):
                return False
        return True


def session_search_tool(session_search: SessionSearch) -> Tool[None]:
    async def grep_sessions(
        pattern: Annotated[
            str,
            Field(
                min_length=1,
                max_length=2048,
                description="Regular expression (Python `regex` syntax), or literal text with literal: true. At most 2 KiB UTF-8.",
            ),
        ],
        literal: Annotated[
            bool,
            Field(description="Match the pattern as plain text (default false)."),
        ] = False,
        ignore_case: Annotated[
            bool,
            Field(description="Match without case sensitivity (default false)."),
        ] = False,
        kind: Annotated[
            Literal["teach", "practice", "chat", "code"] | None,
            Field(description="Restrict to sessions of this kind."),
        ] = None,
        session_id: Annotated[
            str | None,
            Field(min_length=1, description="Restrict to this exact session ID."),
        ] = None,
        limit: Annotated[
            int,
            Field(ge=1, le=100, description="Maximum hits (default 20)."),
        ] = 20,
        context: Annotated[
            int,
            Field(
                ge=0,
                le=2,
                description="Adjacent rows or items to show on either side (default 0).",
            ),
        ] = 0,
    ) -> ToolReturn[str]:
        session_id = session_id.strip() if session_id else None
        return await session_search.grep(
            GrepInput(pattern, literal, ignore_case, session_id, limit, context), kind
        )

    return Tool(
        grep_sessions,
        name=GREP_SESSIONS_TOOL,
        description=SEARCH_SESSIONS_DESCRIPTION,
        schema_generator=TeachingToolSchema,
        sequential=True,
    )
