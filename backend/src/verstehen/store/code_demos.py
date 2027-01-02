import hmac
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from aiosqlite import Connection
from pydantic import BaseModel

from verstehen.store.database import Database

LINK_TOKEN_BYTES = 32


class CodeDemo(BaseModel):
    """One demo of a Code session. `html` is the last copy that passed its check; `draft` is a newer
    copy still waiting for a check (no `draft_error`) or rejected by it (`draft_error`).
    """

    id: str
    session_id: str
    title: str
    html: str | None
    draft: str | None
    draft_error: str | None
    link_token: str
    revision: int
    created_at: str
    updated_at: str

    @property
    def source(self) -> str:
        """The copy an edit applies to: the newest one the agent sent."""
        html = self.draft if self.draft is not None else self.html
        assert html is not None
        return html

    @property
    def shown(self) -> str | None:
        """The copy the learner sees: a draft waiting for its check, else the last working copy."""
        return served_copy(self.html, self.draft, self.draft_error)


def served_copy(
    html: str | None, draft: str | None, draft_error: str | None
) -> str | None:
    if draft is not None and draft_error is None:
        return draft
    return html


COLUMNS = "id, session_id, title, html, draft, draft_error, link_token, revision, created_at, updated_at"


def demo_from_row(row: Sequence[Any]) -> CodeDemo:
    return CodeDemo(
        id=row[0],
        session_id=row[1],
        title=row[2],
        html=row[3],
        draft=row[4],
        draft_error=row[5],
        link_token=row[6],
        revision=row[7],
        created_at=row[8],
        updated_at=row[9],
    )


class LinkStatus(BaseModel):
    """What a demo's link page needs to know, never its HTML: whether a copy is served, and which."""

    has_copy: bool
    revision: int


async def next_revision(
    connection: Connection,
    where: str,
    key: tuple[str, ...],
    served: str | None,
) -> int | None:
    """The revision after a write: it grows only when the served copy's content changes.
    None when no demo matches.
    """
    async with connection.execute(
        f"SELECT html, draft, draft_error, revision FROM code_demos WHERE {where}", key
    ) as cursor:
        row = await cursor.fetchone()
    if row is None:
        return None
    return row[3] if served_copy(*row[:3]) == served else row[3] + 1


class TooManyDemos(Exception):
    """The session already holds the most demos a new title may add to."""


class CodeDemosStore:
    """Keep the demos of each Code session on this device; deleting the session deletes them."""

    def __init__(self, database: Database):
        self.database = database

    async def get(self, session_id: str, demo_id: str) -> CodeDemo | None:
        async with self.database.read() as connection:
            async with connection.execute(
                f"SELECT {COLUMNS} FROM code_demos WHERE session_id = ? AND id = ?",
                (session_id, demo_id),
            ) as cursor:
                row = await cursor.fetchone()
        return None if row is None else demo_from_row(row)

    async def by_title(self, session_id: str, title: str) -> CodeDemo | None:
        async with self.database.read() as connection:
            async with connection.execute(
                f"SELECT {COLUMNS} FROM code_demos WHERE session_id = ? AND title = ?",
                (session_id, title),
            ) as cursor:
                row = await cursor.fetchone()
        return None if row is None else demo_from_row(row)

    async def by_link_token(self, token: str) -> CodeDemo | None:
        """The demo whose link this is; the token is compared in constant time."""
        async with self.database.read() as connection:
            async with connection.execute(
                f"SELECT {COLUMNS} FROM code_demos WHERE link_token = ?", (token,)
            ) as cursor:
                row = await cursor.fetchone()
        if row is None or not hmac.compare_digest(row[6].encode(), token.encode()):
            return None
        return demo_from_row(row)

    async def link_status(self, token: str) -> LinkStatus | None:
        """The state of the demo whose link this is, read without its HTML."""
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT link_token, revision, "
                "(draft IS NOT NULL AND draft_error IS NULL) OR html IS NOT NULL "
                "FROM code_demos WHERE link_token = ?",
                (token,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None or not hmac.compare_digest(row[0].encode(), token.encode()):
            return None
        return LinkStatus(has_copy=bool(row[2]), revision=row[1])

    async def unchecked(self) -> list[CodeDemo]:
        """Every demo still waiting for its first check, oldest first."""
        async with self.database.read() as connection:
            async with connection.execute(
                f"SELECT {COLUMNS} FROM code_demos "
                "WHERE draft IS NOT NULL AND draft_error IS NULL ORDER BY rowid"
            ) as cursor:
                return [demo_from_row(row) for row in await cursor.fetchall()]

    async def list(self, session_id: str) -> list[CodeDemo]:
        """The session's demos, the newest first."""
        async with self.database.read() as connection:
            async with connection.execute(
                f"SELECT {COLUMNS} FROM code_demos WHERE session_id = ? "
                "ORDER BY created_at DESC, rowid DESC",
                (session_id,),
            ) as cursor:
                return [demo_from_row(row) for row in await cursor.fetchall()]

    async def count(self, session_id: str) -> int:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT COUNT(*) FROM code_demos WHERE session_id = ?", (session_id,)
            ) as cursor:
                row = await cursor.fetchone()
        assert row is not None
        return row[0]

    async def save(
        self,
        session_id: str,
        title: str,
        *,
        html: str | None,
        draft: str | None,
        draft_error: str | None,
        limit: int,
    ) -> CodeDemo | None:
        """Create the demo or update the one with this title, which keeps its place in the list.
        None when the session no longer exists; `TooManyDemos` when a new title would pass `limit`.
        """
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT 1 FROM code_sessions WHERE session_id = ?", (session_id,)
            ) as cursor:
                if await cursor.fetchone() is None:
                    return None
            now = datetime.now(UTC).isoformat()
            revision = await next_revision(
                connection,
                "session_id = ? AND title = ?",
                (session_id, title),
                served_copy(html, draft, draft_error),
            )
            if revision is not None:
                async with connection.execute(
                    "UPDATE code_demos SET html = ?, draft = ?, draft_error = ?, revision = ?, "
                    f"updated_at = ? WHERE session_id = ? AND title = ? RETURNING {COLUMNS}",
                    (html, draft, draft_error, revision, now, session_id, title),
                ) as cursor:
                    row = await cursor.fetchone()
                assert row is not None
                return demo_from_row(row)
            async with connection.execute(
                "SELECT COUNT(*) FROM code_demos WHERE session_id = ?", (session_id,)
            ) as cursor:
                counted = await cursor.fetchone()
            assert counted is not None
            if counted[0] >= limit:
                raise TooManyDemos
            demo = CodeDemo(
                id=uuid4().hex,
                session_id=session_id,
                title=title,
                html=html,
                draft=draft,
                draft_error=draft_error,
                link_token=secrets.token_urlsafe(LINK_TOKEN_BYTES),
                revision=1,
                created_at=now,
                updated_at=now,
            )
            await connection.execute(
                f"INSERT INTO code_demos ({COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*demo.model_dump().values(),),
            )
            return demo

    async def settle(
        self,
        demo_id: str,
        *,
        html: str | None,
        draft: str | None,
        draft_error: str | None,
    ) -> CodeDemo | None:
        """Record a check's outcome; None when the demo is gone."""
        async with self.database.transaction() as connection:
            revision = await next_revision(
                connection, "id = ?", (demo_id,), served_copy(html, draft, draft_error)
            )
            if revision is None:
                return None
            async with connection.execute(
                "UPDATE code_demos SET html = ?, draft = ?, draft_error = ?, revision = ?, "
                f"updated_at = ? WHERE id = ? RETURNING {COLUMNS}",
                (
                    html,
                    draft,
                    draft_error,
                    revision,
                    datetime.now(UTC).isoformat(),
                    demo_id,
                ),
            ) as cursor:
                row = await cursor.fetchone()
        assert row is not None
        return demo_from_row(row)
