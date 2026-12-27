from pathlib import Path, PurePosixPath
from typing import Literal
from uuid import uuid4

from aiosqlite import Connection
from pydantic import BaseModel, TypeAdapter, field_validator

from verstehen.store.database import Database
from verstehen.store.sync_log import append_sync_log, local_device_id

MAPPED_PREFIX = "mapped:"
MappingSide = Literal["laptop", "server"]


class FileMapping(BaseModel):
    id: str
    laptop_id: str
    server_id: str
    laptop_root: str
    server_root: str

    def roots(self, owner: str) -> tuple[str, str] | None:
        if owner == self.laptop_id:
            return self.laptop_root, self.server_root
        if owner == self.server_id:
            return self.server_root, self.laptop_root
        return None


class PortableAttachment(BaseModel):
    path: str
    kind: Literal["folder", "file"]

    @field_validator("path")
    @classmethod
    def portable(cls, value: str) -> str:
        mapping_id, separator, relative = value.removeprefix(MAPPED_PREFIX).partition(
            "/"
        )
        if (
            not value.startswith(MAPPED_PREFIX)
            or not separator
            or not mapping_id
            or PurePosixPath(relative).is_absolute()
            or ".." in PurePosixPath(relative).parts
            or "\0" in relative
        ):
            raise ValueError("Expected a mapped relative path.")
        return value


class PortableAttachments(BaseModel):
    id: str
    attachments: list[PortableAttachment]


PORTABLE_ATTACHMENTS = TypeAdapter(list[PortableAttachment])


async def mappings_for(connection: Connection) -> tuple[str, list[FileMapping]]:
    rows = await connection.execute_fetchall(
        "SELECT id, laptop_id, server_id, laptop_root, server_root FROM file_mappings"
    )
    return await local_device_id(connection), [
        FileMapping.model_validate(dict(zip(FileMapping.model_fields, row)))
        for row in rows
    ]


def portable_path(path: Path, owner: str, mappings: list[FileMapping]) -> str | None:
    matching = []
    for mapping in mappings:
        roots = mapping.roots(owner)
        if roots and path.is_relative_to(roots[0]):
            matching.append((Path(roots[0]), mapping.id))
    if not matching:
        return None
    root, mapping_id = max(matching, key=lambda match: (len(match[0].parts), match[1]))
    relative = path.relative_to(root).as_posix()
    return f"{MAPPED_PREFIX}{mapping_id}/{'' if relative == '.' else relative}"


async def log_portable(
    connection: Connection,
    key: str,
    attachments: list[PortableAttachment],
) -> bool:
    encoded = PORTABLE_ATTACHMENTS.dump_json(attachments).decode()
    rows = await connection.execute_fetchall(
        "SELECT attachments FROM portable_attachments WHERE id = ?", (key,)
    )
    if (not rows and not attachments) or (rows and next(iter(rows))[0] == encoded):
        return False
    await connection.execute(
        "INSERT INTO portable_attachments VALUES (?, ?) ON CONFLICT(id) DO UPDATE "
        "SET attachments = excluded.attachments",
        (key, encoded),
    )
    await append_sync_log(
        connection,
        entity="portable_attachment",
        op="upsert",
        entity_id=key,
        session_id=key.removeprefix("session:") if key.startswith("session:") else None,
        payload=PortableAttachments(id=key, attachments=attachments).model_dump(
            mode="json"
        ),
    )
    return True


class FileMappingsStore:
    """The server issues mapping changes. Laptops receive them through sync."""

    def __init__(self, database: Database):
        self.database = database

    async def list(self) -> tuple[str, list[FileMapping]]:
        async with self.database.read() as connection:
            return await mappings_for(connection)

    async def add(
        self, laptop_id: str, laptop_root: str, server_root: str
    ) -> FileMapping:
        from verstehen.store.session_files import backfill_portable

        async with self.database.transaction() as connection:
            server_id, mappings = await mappings_for(connection)
            if any(
                item.laptop_id == laptop_id
                and (item.laptop_root == laptop_root or item.server_root == server_root)
                for item in mappings
            ):
                raise ValueError(
                    "One of these folders is already mapped on this laptop."
                )
            mapping = FileMapping(
                id=uuid4().hex,
                laptop_id=laptop_id,
                server_id=server_id,
                laptop_root=laptop_root,
                server_root=server_root,
            )
            await connection.execute(
                "INSERT INTO file_mappings VALUES (?, ?, ?, ?, ?)",
                tuple(mapping.model_dump().values()),
            )
            await self._log(connection, mapping.id, mapping.model_dump(mode="json"))
            await backfill_portable(connection, mapping)
        return mapping

    async def remove(self, laptop_id: str, mapping_id: str) -> bool:
        async with self.database.transaction() as connection:
            rows = await connection.execute_fetchall(
                "DELETE FROM file_mappings WHERE id = ? AND laptop_id = ? RETURNING id",
                (mapping_id, laptop_id),
            )
            if rows:
                await self._log(connection, mapping_id, None)
        return bool(rows)

    async def _log(
        self, connection: Connection, key: str, payload: dict | None
    ) -> None:
        await append_sync_log(
            connection,
            entity="file_mapping",
            op="upsert" if payload else "delete",
            entity_id=key,
            payload=payload or {"id": key},
        )
        self.database.mark_sync_dirty()
