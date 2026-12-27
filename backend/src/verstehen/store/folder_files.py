from datetime import UTC, datetime

from aiosqlite import Connection

from verstehen.store.database import Database
from verstehen.store.session_files import (
    ATTACHMENTS,
    AttachedPath,
    InheritedPath,
    read_portable,
    save_portable,
)


async def inherited_folder_paths(
    connection: Connection,
    start_folder_id: str | None,
    *,
    include_portable: bool = False,
) -> list[InheritedPath]:
    """Attachments on `start_folder_id` and its ancestors, nearest first."""
    if start_folder_id is None:
        return []
    async with connection.execute(
        "SELECT json_extract(payload, '$.id'), json_extract(payload, '$.name'), "
        "json_extract(payload, '$.parent_id') FROM graph_source_folders"
    ) as cursor:
        folders = {row[0]: (row[1], row[2]) for row in await cursor.fetchall()}
    chain: list[str] = []
    folder_id: str | None = start_folder_id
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
            for item in [
                *(ATTACHMENTS.validate_json(row[0]) if row else []),
                *(
                    await read_portable(connection, f"folder:{folder_id}")
                    if include_portable
                    else []
                ),
            ]
        ]
    return inherited


async def delete_folder_files(connection: Connection, folder_ids: set[str]) -> None:
    """Delete inside the transaction that removes the folders, so no row outlives them."""
    for folder_id in folder_ids:
        await connection.execute(
            "DELETE FROM folder_files WHERE folder_id = ?", (folder_id,)
        )
        await connection.execute(
            "DELETE FROM portable_attachments WHERE id = ?", (f"folder:{folder_id}",)
        )


class FolderFilesStore:
    """Store local folder attachments and their portable references."""

    def __init__(self, database: Database):
        self.database = database

    async def get(self, folder_id: str) -> list[AttachedPath]:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT attachments FROM folder_files WHERE folder_id = ?",
                (folder_id,),
            ) as cursor:
                row = await cursor.fetchone()
        return ATTACHMENTS.validate_json(row[0]) if row else []

    async def inherited(self, folder_id: str) -> list[InheritedPath]:
        """Roots attached to this folder's ancestors, nearest first."""
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT json_extract(payload, '$.parent_id') FROM graph_source_folders "
                "WHERE json_extract(payload, '$.id') = ?",
                (folder_id,),
            ) as cursor:
                row = await cursor.fetchone()
            if row is None or row[0] is None:
                return []
            return await inherited_folder_paths(connection, row[0])

    async def roots(self, folder_id: str) -> list[AttachedPath]:
        """Every root the folder can read: its own, then its ancestors' nearest first, by path."""
        roots: dict[str, AttachedPath] = {}
        for item in [*await self.get(folder_id), *await self.inherited(folder_id)]:
            roots.setdefault(item.path, AttachedPath(path=item.path, kind=item.kind))
        return list(roots.values())

    async def folder_name(self, folder_id: str) -> str | None:
        """The folder's name, or None when it is not in the source organization."""
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT json_extract(payload, '$.name') FROM graph_source_folders "
                "WHERE json_extract(payload, '$.id') = ?",
                (folder_id,),
            ) as cursor:
                row = await cursor.fetchone()
        return row[0] if row else None

    async def save(self, folder_id: str, attachments: list[AttachedPath]) -> bool:
        """Replace the attachments; false when the folder is not in the organization."""
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT attachments FROM folder_files WHERE folder_id = ?", (folder_id,)
            ) as cursor:
                row = await cursor.fetchone()
            previous = ATTACHMENTS.validate_json(row[0]) if row else []
            async with connection.execute(
                "INSERT INTO folder_files (folder_id, attachments, updated_at) "
                "SELECT ?, ?, ? WHERE EXISTS (SELECT 1 FROM graph_source_folders "
                "WHERE json_extract(payload, '$.id') = ?) "
                "ON CONFLICT(folder_id) DO UPDATE SET "
                "attachments = excluded.attachments, updated_at = excluded.updated_at",
                (
                    folder_id,
                    ATTACHMENTS.dump_json(attachments).decode(),
                    datetime.now(UTC).isoformat(),
                    folder_id,
                ),
            ) as cursor:
                written = cursor.rowcount > 0
            if written and await save_portable(
                connection, f"folder:{folder_id}", attachments, previous
            ):
                self.database.mark_sync_dirty()
            return written
