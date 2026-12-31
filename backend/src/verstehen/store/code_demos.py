import hmac
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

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
        if self.draft is not None and self.draft_error is None:
            return self.draft
        return self.html


COLUMNS = "id, session_id, title, html, draft, draft_error, link_token, created_at, updated_at"


def demo_from_row(row: Sequence[Any]) -> CodeDemo:
    return CodeDemo(
        id=row[0],
        session_id=row[1],
        title=row[2],
        html=row[3],
        draft=row[4],
        draft_error=row[5],
        link_token=row[6],
        created_at=row[7],
        updated_at=row[8],
    )


class LinkStatus(BaseModel):
    """What a demo's link page needs to know: the demo's state and last change, never its HTML."""

    state: Literal["checked", "unchecked", "rejected"]
    has_copy: bool
    updated_at: str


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
                "SELECT link_token, draft IS NOT NULL, draft_error IS NOT NULL, "
                "html IS NOT NULL, updated_at FROM code_demos WHERE link_token = ?",
                (token,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None or not hmac.compare_digest(row[0].encode(), token.encode()):
            return None
        has_draft, rejected, has_html, updated_at = row[1:]
        state = "checked" if not has_draft else "rejected" if rejected else "unchecked"
        return LinkStatus(
            state=state,
            has_copy=bool(has_html) or state == "unchecked",
            updated_at=updated_at,
        )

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
            async with connection.execute(
                "UPDATE code_demos SET html = ?, draft = ?, draft_error = ?, updated_at = ? "
                f"WHERE session_id = ? AND title = ? RETURNING {COLUMNS}",
                (html, draft, draft_error, now, session_id, title),
            ) as cursor:
                row = await cursor.fetchone()
            if row is not None:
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
                created_at=now,
                updated_at=now,
            )
            await connection.execute(
                f"INSERT INTO code_demos ({COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
            async with connection.execute(
                "UPDATE code_demos SET html = ?, draft = ?, draft_error = ?, updated_at = ? "
                f"WHERE id = ? RETURNING {COLUMNS}",
                (html, draft, draft_error, datetime.now(UTC).isoformat(), demo_id),
            ) as cursor:
                row = await cursor.fetchone()
        return None if row is None else demo_from_row(row)
