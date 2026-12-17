import asyncio
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from time import monotonic
from typing import Annotated

from pydantic import Field
from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed

from verstehen.store.evidence_query import EvidenceStopped, ShouldStop, dumps
from verstehen.store.session_evidence import SavedSessionRecord, SessionEvidenceStore
from verstehen.teaching.session_evidence.grep import GrepInput, grep_evidence
from verstehen.teaching.session_evidence.projection import (
    SavedEvidence,
    project_session,
)
from verstehen.teaching.session_evidence.query import query_evidence
from verstehen.teaching.tool_schema import TeachingToolSchema

QUERY_SESSIONS_TOOL = "query_sessions"
GREP_SESSIONS_TOOL = "grep_sessions"
SESSION_TOOL_NAMES = (QUERY_SESSIONS_TOOL, GREP_SESSIONS_TOOL)
DEADLINE_SECONDS = 5.0

QUERY_DESCRIPTION = """Query saved teaching and practice sessions, including saved messages in this session, using one read-only SQLite SELECT statement, optionally with WITH. The data is saved evidence, not a learner profile. Joins, CTEs, aggregates, window functions, LIKE, substr and JSON functions are available. Results have `columns` and positional `rows`; check `coverage` for skipped records and `truncated` for output limits. Use aliases and excerpts to keep results small.

`sessions(session_id,title,kind,created_at,updated_at)`: one row per saved session; `kind` is `teach` or `practice`; dates are ISO UTC.
`events(session_id,message_index,part_index,message_id,at_ms,kind,text,context,tool,call_id,node_id,question_type,pose_message_index,pose_part_index,options_json,choices_json,other_text,thinking,reading_thinking,correct,dont_know,dismissed,confidence,reveal_text,outcome,rung,miss_class)`: main transcript evidence. Kinds: `learner_text`, `tutor_text`, `question`, `answer`, `problem`, `work`, `outcome`. `text` is the row’s prose, prompt, free-text answer/work or practice verdict; `context` is question context shown by the host. `(session_id,message_index,part_index)` identifies a row in saved order (zero-based; whole-message rows use part 0). `pose_message_index` and `pose_part_index` link answers, work and outcomes to their earlier pose in the same session; do not join by `call_id` alone. `at_ms` is the saved time (sometimes request start); use indices for within-transcript order. Option/choice labels and positions reflect what the record carries; NULL means absent, unknown or not applicable. `reveal_text` is the reference made available at a recorded answer or conclusion, not proof it was read. Nearby prose and separate side exchanges can show what information was available before an answer; recorded grades, confidence, hint rung and outcomes are not current mastery or proof of independent work.
`side_messages(session_id,thread_id,message_index,message_id,at_ms,role,text,anchor_message_id,anchor_part_id,anchor_block_index)`: original saved side exchanges, ordered within a thread; `role` is `user` or `assistant`. Delivery copies in the main transcript are not separate evidence. Compaction does not remove original saved evidence from this tool. Opaque plugin payloads are not included.

Example — find actual past attempts at a question: `SELECT s.title,a.session_id,q.text AS question,a.at_ms,a.text AS answer,a.choices_json,a.thinking FROM events a JOIN events q ON q.session_id=a.session_id AND q.message_index=a.pose_message_index AND q.part_index=a.pose_part_index JOIN sessions s ON s.session_id=a.session_id WHERE a.kind='answer' AND a.dismissed IS NOT 1 AND (a.text IS NOT NULL OR a.choices_json IS NOT NULL OR a.thinking IS NOT NULL) AND q.text LIKE '%chain rule%' ORDER BY a.at_ms DESC LIMIT 10;`
Example — see what preceded an answer at message position 12 (replace the ID and positions with the returned source): `SELECT message_index,part_index,kind,substr(text,1,700) AS excerpt FROM events WHERE session_id='chat_example' AND message_index BETWEEN 6 AND 12 ORDER BY message_index,part_index;`"""

GREP_DESCRIPTION = """Find where text appears in saved teaching or practice evidence. One session can have many main events and multiple independent side threads. Compaction does not remove original saved evidence. This searches the same evidence as `query_sessions`, not the graph or raw files. Titles label hits; they are not searched.

Match fields independently (including multiline text): `events.text`, `context`, `other_text`, `thinking`, `reading_thinking`, `reveal_text`, the decoded labels in `options_json` and `choices_json`, and `side_messages.text`. It returns at most the first match per field per row, in session-ID and saved-source order, not relevance or recency order.

A hit names its `table`, `session_id`, `message_index` and matched `field`, plus `part_index` for main events or `thread_id` for side messages. Plain fields give a one-based character `offset` for SQLite `substr` (if `byte_offset` is present, an embedded NUL requires slicing `CAST(field AS BLOB)` instead). An option or choice hit gives the first matching label's zero-based `entry_index` into the JSON array, not an offset into its serialization. The `snippet` is a short excerpt around the match, at most 500 characters. Any neighboring excerpts are separately labeled as `context` and do not count as hits.

For example, after a hit in `events.thinking` at offset 850: `SELECT substr(thinking,800,400),pose_message_index,pose_part_index FROM events WHERE session_id='chat_example' AND message_index=12 AND part_index=0;` Use the hit's exact coordinates. For questions such as comparing unaided and hinted attempts, go directly to SQL when the recorded kinds and outcomes give you the constraints you need; neither call requires the other.

Check `coverage` for inspected sessions, skipped records and whether the scan finished. A hit or byte cap can stop a scan early. `truncated` reports hit, excerpt and byte caps. Results are limited to 32 KiB and do not spill. Refine the pattern, scope it to a session, raise the hit limit within its cap, or recover the full field with SQL. A timed-out or cancelled search reports an error, not empty hits."""


def projected(records: list[SavedSessionRecord]) -> Iterator[SavedEvidence | None]:
    return (project_session(record) for record in records)


@dataclass
class SessionEvidenceService:
    """Run one saved-session query or search at a time, off the event loop, within a deadline."""

    session_evidence_store: SessionEvidenceStore
    busy: bool = field(default=False, init=False)

    async def run[Result](
        self,
        operation: str,
        session_id: str | None,
        work: Callable[[Iterator[SavedEvidence | None], ShouldStop, float], Result],
    ) -> Result:
        if self.busy:
            raise ToolFailed("Another session query is already running")
        self.busy = True
        deadline = monotonic() + DEADLINE_SECONDS
        cancelled = threading.Event()

        def should_stop() -> bool:
            return cancelled.is_set() or monotonic() > deadline

        def stopped() -> ToolFailed:
            reason = "cancelled" if cancelled.is_set() else "timed out"
            return ToolFailed(f"{operation} {reason}")

        def release(_: object) -> None:
            self.busy = False

        try:
            records = await asyncio.wait_for(
                self.session_evidence_store.read(session_id), DEADLINE_SECONDS
            )
        except TimeoutError as error:
            self.busy = False
            raise stopped() from error
        except BaseException:
            self.busy = False
            raise
        future = asyncio.get_running_loop().run_in_executor(
            None, work, projected(records), should_stop, deadline
        )
        future.add_done_callback(release)
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        except EvidenceStopped as error:
            raise stopped() from error
        except ValueError as error:
            raise ToolFailed(str(error)) from error

    async def query(self, sql: str) -> str:
        result = await self.run(
            "Session query",
            None,
            lambda sessions, should_stop, _: query_evidence(sql, sessions, should_stop),
        )
        return dumps(result)

    async def grep(self, input: GrepInput) -> str:
        result = await self.run(
            "Session search",
            input.session_id,
            lambda sessions, should_stop, deadline: grep_evidence(
                input, sessions, should_stop, deadline
            ),
        )
        return dumps(result)


def session_evidence_tools(service: SessionEvidenceService) -> tuple[Tool[None], ...]:
    async def query_sessions(
        sql: Annotated[
            str,
            Field(
                description="One read-only SQLite SELECT statement, optionally with WITH."
            ),
        ],
    ) -> str:
        return await service.query(sql)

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
            Field(
                strict=True,
                description="Match the pattern as plain text (default false).",
            ),
        ] = False,
        ignore_case: Annotated[
            bool,
            Field(
                strict=True,
                alias="ignoreCase",
                description="Match without case sensitivity (default false).",
            ),
        ] = False,
        session_id: Annotated[
            str | None,
            Field(min_length=1, description="Restrict to this exact saved session ID."),
        ] = None,
        limit: Annotated[
            int,
            Field(ge=1, le=100, strict=True, description="Maximum hits (default 20)."),
        ] = 20,
        context: Annotated[
            int,
            Field(
                ge=0,
                le=2,
                strict=True,
                description="Adjacent evidence rows to show on either side (default 0); side context stays in its own thread.",
            ),
        ] = 0,
    ) -> str:
        return await service.grep(
            GrepInput(pattern, literal, ignore_case, session_id, limit, context)
        )

    return (
        Tool(
            query_sessions,
            name=QUERY_SESSIONS_TOOL,
            description=QUERY_DESCRIPTION,
            schema_generator=TeachingToolSchema,
            sequential=True,
        ),
        Tool(
            grep_sessions,
            name=GREP_SESSIONS_TOOL,
            description=GREP_DESCRIPTION,
            schema_generator=TeachingToolSchema,
            sequential=True,
        ),
    )
