from datetime import UTC, datetime

from aiosqlite import Connection

from verstehen.store.database import Database
from verstehen.store.session_files import ATTACHMENTS, AttachedPath


async def delete_folder_files(connection: Connection, folder_ids: set[str]) -> None:
    """Delete inside the transaction that removes the folders, so no row outlives them."""
    for folder_id in folder_ids:
        await connection.execute(
            "DELETE FROM folder_files WHERE folder_id = ?", (folder_id,)
        )


class FolderFilesStore:
    """Keep each sidebar folder's attached folders and files. Never synced."""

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
                return cursor.rowcount > 0
