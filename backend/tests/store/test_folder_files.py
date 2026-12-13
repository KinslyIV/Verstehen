import asyncio
from pathlib import Path

from verstehen.graph.organization import (
    apply_organization_action,
    parse_organization_action,
)
from verstehen.store.database import open_database
from verstehen.store.folder_files import FolderFilesStore
from verstehen.store.graph import GraphStore, SourceFolder, SourcePlacement
from verstehen.store.migrate import migrate
from verstehen.store.session_files import AttachedPath, SessionFilesStore
from verstehen.store.sessions import SessionsStore

NOW = "2026-12-02T00:00:00+00:00"


def folder_path(path: str) -> AttachedPath:
    return AttachedPath(path=path, kind="folder")


async def organization(graph: GraphStore, folders: list[tuple[str, str | None]]):
    async with graph.transaction() as ledger:
        ledger.organization.folders = [
            SourceFolder(id=id, name=id.title(), parent_id=parent, created_at=NOW)
            for id, parent in folders
        ]


async def place(graph: GraphStore, session_id: str, folder_id: str | None):
    async with graph.transaction() as ledger:
        ledger.organization.placements[session_id] = SourcePlacement(
            folder_id=folder_id
        )


def run_with_stores(tmp_path: Path, scenario):
    async def main():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            await scenario(
                GraphStore(database),
                SessionsStore(database),
                FolderFilesStore(database),
                SessionFilesStore(database),
            )

    asyncio.run(main())


def test_folder_files_save_and_read_back_and_refuse_an_unknown_folder(tmp_path: Path):
    async def scenario(graph, sessions, folders, files):
        await organization(graph, [("shelf", None)])
        assert await folders.get("shelf") == []
        assert await folders.save("shelf", [folder_path("/a")])
        assert await folders.get("shelf") == [folder_path("/a")]
        assert not await folders.save("nowhere", [folder_path("/a")])
        assert await folders.get("nowhere") == []

    run_with_stores(tmp_path, scenario)


def test_a_session_inherits_its_folder_and_ancestors_nearest_first_without_duplicates(
    tmp_path: Path,
):
    async def scenario(graph, sessions, folders, files):
        await organization(graph, [("top", None), ("mid", "top"), ("low", "mid")])
        await folders.save("top", [folder_path("/top"), folder_path("/shared")])
        await folders.save("low", [folder_path("/low"), folder_path("/shared")])
        session = await sessions.create("Chat")
        await place(graph, session.id, "low")
        await files.save_attachments(session.id, [folder_path("/own")])
        inherited = await files.inherited(session.id)
        assert [(item.path, item.folder_name) for item in inherited] == [
            ("/low", "Low"),
            ("/shared", "Low"),
            ("/top", "Top"),
            ("/shared", "Top"),
        ]
        roots = await files.roots(session.id)
        assert [item.path for item in roots] == ["/own", "/low", "/shared", "/top"]

    run_with_stores(tmp_path, scenario)


def test_moving_a_session_changes_its_inherited_roots_at_once(tmp_path: Path):
    async def scenario(graph, sessions, folders, files):
        await organization(graph, [("a", None), ("b", None)])
        await folders.save("a", [folder_path("/a")])
        await folders.save("b", [folder_path("/b")])
        session = await sessions.create("Chat")
        assert await files.roots(session.id) == []
        await place(graph, session.id, "a")
        assert [item.path for item in await files.roots(session.id)] == ["/a"]
        await place(graph, session.id, "b")
        assert [item.path for item in await files.roots(session.id)] == ["/b"]
        await place(graph, session.id, None)
        assert await files.roots(session.id) == []

    run_with_stores(tmp_path, scenario)


def test_code_sessions_inherit_folder_files_and_missing_folders_inherit_nothing(
    tmp_path: Path,
):
    async def scenario(graph, sessions, folders, files):
        await organization(graph, [("top", None), ("shelf", "top")])
        await folders.save("top", [folder_path("/top")])
        await folders.save("shelf", [folder_path("/shelf")])
        async with graph.database.transaction() as connection:
            await connection.execute(
                'INSERT INTO folder_files VALUES (\'gone\', \'[{"path": "/gone", "kind": "folder"}]\', ?)',
                (NOW,),
            )
        code = await sessions.create("Code", kind="code")
        await place(graph, code.id, "shelf")
        assert [item.path for item in await files.inherited(code.id)] == [
            "/shelf",
            "/top",
        ]
        chat = await sessions.create("Chat")
        await place(graph, chat.id, "gone")
        assert await files.inherited(chat.id) == []
        await place(graph, chat.id, "shelf")
        assert [item.path for item in await files.inherited(chat.id)] == [
            "/shelf",
            "/top",
        ]

    run_with_stores(tmp_path, scenario)


def test_a_parent_cycle_stops_the_walk(tmp_path: Path):
    async def scenario(graph, sessions, folders, files):
        await organization(graph, [("a", None), ("b", "a")])
        await folders.save("a", [folder_path("/a")])
        async with graph.database.transaction() as connection:
            await connection.execute(
                "UPDATE graph_source_folders SET payload = json_set(payload, '$.parent_id', 'b') "
                "WHERE json_extract(payload, '$.id') = 'a'"
            )
        session = await sessions.create("Chat")
        await place(graph, session.id, "b")
        assert [item.path for item in await files.inherited(session.id)] == ["/a"]

    run_with_stores(tmp_path, scenario)


def test_removing_folders_in_the_organization_deletes_their_attachments(
    tmp_path: Path,
):
    async def scenario(graph, sessions, folders, files):
        await organization(graph, [("top", None), ("low", "top"), ("other", None)])
        for id in ("top", "low", "other"):
            await folders.save(id, [folder_path(f"/{id}")])
        async with graph.transaction() as ledger:
            apply_organization_action(
                ledger.organization,
                parse_organization_action(
                    {"action": "delete-folder-tree", "id": "top"}
                ),
                set(),
            )
        assert await folders.get("top") == []
        assert await folders.get("low") == []
        assert await folders.get("other") == [folder_path("/other")]

    run_with_stores(tmp_path, scenario)


def test_replacing_the_store_contents_drops_folder_attachments_so_reused_ids_start_empty(
    tmp_path: Path,
):
    from verstehen.store.replace import StoreContents, replace_contents

    async def scenario(graph, sessions, folders, files):
        await organization(graph, [("shelf", None)])
        await folders.save("shelf", [folder_path("/old")])
        contents = StoreContents()
        contents.ledger.organization.folders = [
            SourceFolder(id="shelf", name="Shelf", parent_id=None, created_at=NOW)
        ]
        await replace_contents(graph.database, contents)
        assert await folders.get("shelf") == []

    run_with_stores(tmp_path, scenario)
