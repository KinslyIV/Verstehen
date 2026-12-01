import json

from aiosqlite import Connection
from pydantic import BaseModel, JsonValue

from verstehen.store.database import Database


class CodeSession(BaseModel):
    session_id: str
    folder: str
    layout: JsonValue | None = None


class CodeSessionsStore:
    """Keep each Code session's project folder and terminal layout. Never synced."""

    def __init__(self, database: Database):
        self.database = database

    async def create(
        self, connection: Connection, session_id: str, folder: str
    ) -> CodeSession:
        """Insert inside the transaction that inserts the session, so neither exists alone."""
        await connection.execute(
            "INSERT INTO code_sessions (session_id, folder) VALUES (?, ?)",
            (session_id, folder),
        )
        return CodeSession(session_id=session_id, folder=folder)

    async def get(self, session_id: str) -> CodeSession | None:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT session_id, folder, layout FROM code_sessions WHERE session_id = ?",
                (session_id,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return None
        return CodeSession(
            session_id=row[0],
            folder=row[1],
            layout=None if row[2] is None else json.loads(row[2]),
        )

    async def save_layout(self, session_id: str, layout: JsonValue) -> bool:
        async with self.database.transaction() as connection:
            async with connection.execute(
                "UPDATE code_sessions SET layout = ? WHERE session_id = ?",
                (json.dumps(layout), session_id),
            ) as cursor:
                return cursor.rowcount > 0

    async def recent_folders(self, limit: int) -> list[str]:
        """Distinct project folders, the one used by the newest session first."""
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT c.folder FROM code_sessions c "
                "JOIN sessions s ON s.id = c.session_id "
                "GROUP BY c.folder ORDER BY MAX(s.created_at) DESC, c.folder LIMIT ?",
                (limit,),
            ) as cursor:
                return [row[0] for row in await cursor.fetchall()]
