from datetime import UTC, datetime
from typing import Literal

from aiosqlite import Connection
from pydantic import BaseModel, Field, TypeAdapter

from verstehen.store.database import Database


class AttachedPath(BaseModel):
    path: str
    kind: Literal["folder", "file"]


class InheritedPath(AttachedPath):
    folder_id: str
    folder_name: str


class OpenFileTab(BaseModel):
    path: str
    page: int | None = None
    zoom: float | None = None
    scroll_top: float | None = None


class SessionViewerState(BaseModel):
    tabs: list[OpenFileTab] = Field(default_factory=list)
    active_path: str | None = None
    tree_open: bool = True


class SessionFilesRecord(BaseModel):
    session_id: str
    attachments: list[AttachedPath]
    viewer_state: SessionViewerState
    updated_at: datetime


ATTACHMENTS = TypeAdapter(list[AttachedPath])


async def insert_session_files(
    connection: Connection,
    session_id: str,
    attachments: list[AttachedPath],
    now: datetime | None = None,
) -> None:
    """Insert inside the transaction that inserts the session, so neither exists alone."""
    await connection.execute(
        "INSERT INTO session_files (session_id, attachments, viewer_state, updated_at) "
        "VALUES (?, ?, ?, ?)",
        (
            session_id,
            ATTACHMENTS.dump_json(attachments).decode(),
            SessionViewerState().model_dump_json(),
            (now or datetime.now(UTC)).isoformat(),
        ),
    )


class SessionFilesStore:
    """Keep each session's attached folders and files and its file viewer state. Never synced."""

    def __init__(self, database: Database):
        self.database = database

    async def get(self, session_id: str) -> SessionFilesRecord | None:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT attachments, viewer_state, updated_at "
                "FROM session_files WHERE session_id = ?",
                (session_id,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return None
        return SessionFilesRecord(
            session_id=session_id,
            attachments=ATTACHMENTS.validate_json(row[0]),
            viewer_state=SessionViewerState.model_validate_json(row[1]),
            updated_at=datetime.fromisoformat(row[2]),
        )

    async def inherited(self, session_id: str) -> list[InheritedPath]:
        """Roots attached to the session's folder and its ancestors, nearest first; none for code."""
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT json_extract(p.payload, '$.folder_id') "
                "FROM graph_source_placements p JOIN sessions s ON s.id = p.id "
                "WHERE p.id = ? AND s.kind != 'code'",
                (session_id,),
            ) as cursor:
                placement = await cursor.fetchone()
            if placement is None or placement[0] is None:
                return []
            async with connection.execute(
                "SELECT json_extract(payload, '$.id'), json_extract(payload, '$.name'), "
                "json_extract(payload, '$.parent_id') FROM graph_source_folders"
            ) as cursor:
                folders = {row[0]: (row[1], row[2]) for row in await cursor.fetchall()}
            chain: list[str] = []
            folder_id: str | None = placement[0]
            while folder_id in folders and folder_id not in chain:
                chain.append(folder_id)
                folder_id = folders[folder_id][1]
            inherited: list[InheritedPath] = []
            for folder_id in chain:
                async with connection.execute(
                    "SELECT attachments FROM folder_files WHERE folder_id = ?",
                    (folder_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                inherited += [
                    InheritedPath(
                        path=item.path,
                        kind=item.kind,
                        folder_id=folder_id,
                        folder_name=folders[folder_id][0],
                    )
                    for item in (ATTACHMENTS.validate_json(row[0]) if row else [])
                ]
        return inherited

    async def roots(self, session_id: str) -> list[AttachedPath]:
        """Every root the session can read: its own, then its folders' nearest first, by path."""
        record = await self.get(session_id)
        roots: dict[str, AttachedPath] = {}
        for item in [
            *(record.attachments if record else []),
            *await self.inherited(session_id),
        ]:
            roots.setdefault(item.path, AttachedPath(path=item.path, kind=item.kind))
        return list(roots.values())

    async def save_attachments(
        self, session_id: str, attachments: list[AttachedPath]
    ) -> bool:
        """Replace the attachments, keeping the viewer state; false when the session is gone."""
        return await self._save(
            session_id,
            "INSERT INTO session_files (session_id, attachments, viewer_state, updated_at) "
            "SELECT id, ?, ?, ? FROM sessions WHERE id = ? "
            "ON CONFLICT(session_id) DO UPDATE SET "
            "attachments = excluded.attachments, updated_at = excluded.updated_at",
            ATTACHMENTS.dump_json(attachments).decode(),
            SessionViewerState().model_dump_json(),
        )

    async def save_viewer_state(
        self, session_id: str, viewer_state: SessionViewerState
    ) -> bool:
        """Replace the viewer state, keeping the attachments; false when the session is gone."""
        return await self._save(
            session_id,
            "INSERT INTO session_files (session_id, attachments, viewer_state, updated_at) "
            "SELECT id, ?, ?, ? FROM sessions WHERE id = ? "
            "ON CONFLICT(session_id) DO UPDATE SET "
            "viewer_state = excluded.viewer_state, updated_at = excluded.updated_at",
            ATTACHMENTS.dump_json([]).decode(),
            viewer_state.model_dump_json(),
        )

    async def _save(
        self, session_id: str, statement: str, attachments: str, viewer_state: str
    ) -> bool:
        async with self.database.transaction() as connection:
            async with connection.execute(
                statement,
                (attachments, viewer_state, datetime.now(UTC).isoformat(), session_id),
            ) as cursor:
                return cursor.rowcount > 0
