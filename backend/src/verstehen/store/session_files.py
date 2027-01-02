from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from aiosqlite import Connection
from pydantic import BaseModel, Field, TypeAdapter

from verstehen.store.database import Database
from verstehen.store.file_mappings import (
    PORTABLE_ATTACHMENTS,
    FileMapping,
    PortableAttachment,
    active_mapping_ids,
    log_portable,
    mapping_id_of,
    mappings_for,
    portable_path,
    portable_paths,
)
from verstehen.store.sync_log import is_code_session, local_device_id


class AttachedPath(BaseModel):
    path: str
    kind: Literal["folder", "file"]


class InheritedPath(AttachedPath):
    folder_id: str
    folder_name: str


class AttachedFileItem(BaseModel):
    path: str
    kind: Literal["folder", "file"]
    source: Literal["session", "folder"]
    folder_id: str | None = None
    folder_name: str | None = None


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


async def save_portable(
    connection: Connection,
    key: str,
    attachments: list[AttachedPath],
    previous: Sequence[AttachedPath] = (),
) -> bool:
    if key.startswith("session:") and await is_code_session(
        connection, key.removeprefix("session:")
    ):
        return False
    owner, mappings = await mappings_for(connection)
    valid_ids = {mapping.id for mapping in mappings}
    removed = {
        reference
        for item in previous
        if item not in attachments
        for reference in portable_paths(Path(item.path), owner, mappings)
    }
    references = {
        (item.path, item.kind): PortableAttachment(path=item.path, kind=item.kind)
        for item in await raw_portable(connection, key)
        if item.path not in removed and mapping_id_of(item.path) in valid_ids
    }
    for item in attachments:
        if path := portable_path(Path(item.path), owner, mappings):
            references[path, item.kind] = PortableAttachment(path=path, kind=item.kind)
    return await log_portable(connection, key, list(references.values()))


async def backfill_portable(connection: Connection, mapping: FileMapping) -> bool:
    owner = await local_device_id(connection)
    if mapping.roots(owner) is None:
        return False
    changed = False
    for table, field, prefix, condition in (
        (
            "session_files",
            "session_id",
            "session",
            "session_id IN (SELECT id FROM sessions WHERE kind != 'code')",
        ),
        ("folder_files", "folder_id", "folder", "1"),
    ):
        for identifier, encoded in await connection.execute_fetchall(
            f"SELECT {field}, attachments FROM {table} WHERE {condition}"
        ):
            changed |= await save_portable(
                connection, f"{prefix}:{identifier}", ATTACHMENTS.validate_json(encoded)
            )
    return changed


async def raw_portable(connection: Connection, key: str) -> list[AttachedPath]:
    rows = await connection.execute_fetchall(
        "SELECT attachments FROM portable_attachments WHERE id = ?", (key,)
    )
    return [
        AttachedPath(path=item.path, kind=item.kind)
        for item in (
            PORTABLE_ATTACHMENTS.validate_json(next(iter(rows))[0]) if rows else []
        )
    ]


async def read_portable(connection: Connection, key: str) -> list[AttachedPath]:
    active = await active_mapping_ids(connection)
    return [
        item
        for item in await raw_portable(connection, key)
        if mapping_id_of(item.path) in active
    ]


async def insert_session_files(
    connection: Connection,
    session_id: str,
    attachments: list[AttachedPath],
    now: datetime | None = None,
) -> bool:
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
    return await save_portable(connection, f"session:{session_id}", attachments)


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

    async def portable(self, session_id: str) -> list[AttachedPath]:
        async with self.database.read() as connection:
            return await read_portable(connection, f"session:{session_id}")

    async def inherited(
        self, session_id: str, *, include_portable: bool = False
    ) -> list[InheritedPath]:
        """Roots attached to the session's folder and its ancestors, nearest first."""
        from verstehen.store.folder_files import inherited_folder_paths

        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT json_extract(p.payload, '$.folder_id') "
                "FROM graph_source_placements p JOIN sessions s ON s.id = p.id "
                "WHERE p.id = ?",
                (session_id,),
            ) as cursor:
                placement = await cursor.fetchone()
            if placement is None or placement[0] is None:
                return []
            return await inherited_folder_paths(
                connection, placement[0], include_portable=include_portable
            )

    async def attached_items(
        self, session_id: str, *, include_portable: bool = False
    ) -> list[AttachedFileItem]:
        """Every root the session can read and where it is attached: own first, then nearest folder."""
        record = await self.get(session_id)
        items = [
            AttachedFileItem(path=item.path, kind=item.kind, source="session")
            for item in [
                *(record.attachments if record else []),
                *(await self.portable(session_id) if include_portable else []),
            ]
        ] + [
            AttachedFileItem(
                path=item.path,
                kind=item.kind,
                source="folder",
                folder_id=item.folder_id,
                folder_name=item.folder_name,
            )
            for item in await self.inherited(
                session_id, include_portable=include_portable
            )
        ]
        async with self.database.read() as connection:
            owner, mappings = await mappings_for(connection)
        listed_locally = {
            reference
            for item in items
            if mapping_id_of(item.path) is None
            for reference in portable_paths(Path(item.path), owner, mappings)
        }
        unique: dict[str, AttachedFileItem] = {}
        for item in items:
            if item.path not in listed_locally:
                unique.setdefault(item.path, item)
        return list(unique.values())

    async def roots(
        self, session_id: str, *, include_portable: bool = False
    ) -> list[AttachedPath]:
        """The paths of `attached_items`, without where each one is attached."""
        return [
            AttachedPath(path=item.path, kind=item.kind)
            for item in await self.attached_items(
                session_id, include_portable=include_portable
            )
        ]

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
            persist_attachments=attachments,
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
        self,
        session_id: str,
        statement: str,
        attachments: str,
        viewer_state: str,
        *,
        persist_attachments: list[AttachedPath] | None = None,
    ) -> bool:
        async with self.database.transaction() as connection:
            previous = []
            if persist_attachments is not None:
                async with connection.execute(
                    "SELECT attachments FROM session_files WHERE session_id = ?",
                    (session_id,),
                ) as cursor:
                    row = await cursor.fetchone()
                if row:
                    previous = ATTACHMENTS.validate_json(row[0])
            async with connection.execute(
                statement,
                (attachments, viewer_state, datetime.now(UTC).isoformat(), session_id),
            ) as cursor:
                written = cursor.rowcount > 0
            if (
                written
                and persist_attachments is not None
                and await save_portable(
                    connection, f"session:{session_id}", persist_attachments, previous
                )
            ):
                self.database.mark_sync_dirty()
            return written
