from datetime import UTC, datetime
from pathlib import Path

from aiosqlite import Connection
from pydantic import BaseModel, Field

from verstehen.store.database import Database


class SessionNotesState(BaseModel):
    paths: list[str] = Field(default_factory=list)
    active_path: str | None = None


class SessionNotesStore:
    """Keep each session's open note paths and active note. Never synced; the files stay on disk."""

    def __init__(self, database: Database):
        self.database = database

    async def get(self, session_id: str) -> SessionNotesState:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT state FROM session_notes WHERE session_id = ?", (session_id,)
            ) as cursor:
                row = await cursor.fetchone()
        return (
            SessionNotesState.model_validate_json(row[0])
            if row
            else SessionNotesState()
        )

    async def save(self, session_id: str, state: SessionNotesState) -> bool:
        """Replace the session's open notes; false when the session is gone."""
        async with self.database.transaction() as connection:
            async with connection.execute(
                "INSERT INTO session_notes (session_id, state, updated_at) "
                "SELECT id, ?, ? FROM sessions WHERE id = ? "
                "ON CONFLICT(session_id) DO UPDATE SET "
                "state = excluded.state, updated_at = excluded.updated_at",
                (state.model_dump_json(), datetime.now(UTC).isoformat(), session_id),
            ) as cursor:
                return cursor.rowcount > 0

    async def move_root(self, old: Path, new: Path, connection: Connection) -> None:
        """Point every session's open notes under `old` at the same place under `new`."""
        async with connection.execute(
            "SELECT session_id, state FROM session_notes"
        ) as cursor:
            rows = await cursor.fetchall()
        now = datetime.now(UTC).isoformat()
        for session_id, encoded in rows:
            state = SessionNotesState.model_validate_json(encoded)
            moved = SessionNotesState(
                paths=[moved_path(path, old, new) for path in state.paths],
                active_path=state.active_path
                and moved_path(state.active_path, old, new),
            )
            if moved != state:
                await connection.execute(
                    "UPDATE session_notes SET state = ?, updated_at = ? "
                    "WHERE session_id = ?",
                    (moved.model_dump_json(), now, session_id),
                )


def moved_path(path: str, old: Path, new: Path) -> str:
    """`path` re-rooted from `old` to `new`, or unchanged when it lies elsewhere."""
    candidate = Path(path)
    if not candidate.is_relative_to(old):
        return path
    return str(new / candidate.relative_to(old))
