import asyncio
import json
import os
from pathlib import Path

import pytest
from PIL import Image
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.tests.session.test_turns import completed, start, turn_service_context
from verstehen.jobs.runner import JobRecord
from verstehen.store.folder_files import FolderFilesStore
from verstehen.store.graph import GraphStore, SourceFolder, SourcePlacement
from verstehen.store.session_files import AttachedPath, SessionFilesStore
from verstehen.store.settings import FileAccessSettings
from verstehen.teaching.files.access import (
    SourceAccess,
    readable_directory,
    regular_file,
    session_source_access,
    unlinked,
)
from verstehen.teaching.files.search import find_sources, grep_sources, list_sources
from verstehen.teaching.files.tools import file_tools
from verstehen.teaching.images import show_image_tool
from verstehen.teaching.job_tools import JobDispatcher


@pytest.fixture
def home(tmp_path: Path, monkeypatch) -> Path:
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.delenv("LH_AUTH_FILE", raising=False)
    return path


def restricted(home: Path, tmp_path: Path, **extra) -> SourceAccess:
    return SourceAccess(
        FileAccessSettings(restricted=True), tmp_path / "data", home, **extra
    )


def test_extra_folder_is_readable_and_protected_names_inside_stay_denied(
    tmp_path: Path, home: Path
):
    folder = home / "course"
    folder.mkdir()
    (folder / "notes.txt").write_text("hello")
    (folder / ".env").write_text("secret")
    (folder / "verstehen.db").write_text("db")
    (folder / "credentials.json").write_text("{}")
    (home / "outside.txt").write_text("no")
    access = SourceAccess(
        FileAccessSettings(restricted=True),
        folder,
        home,
        extra_folders=[str(folder)],
    )
    assert access.resolve(str(folder / "notes.txt")) == folder / "notes.txt"
    for name in (".env", "verstehen.db", "credentials.json"):
        with pytest.raises(ValueError, match="protected"):
            access.resolve(str(folder / name))
    with pytest.raises(ValueError, match="outside the allowed"):
        access.resolve(str(home / "outside.txt"))


def test_extra_folder_never_overrides_sensitive_home_paths(tmp_path: Path, home: Path):
    ssh = home / ".ssh"
    ssh.mkdir()
    (ssh / "id").write_text("key")
    access = restricted(home, tmp_path, extra_folders=[str(home)])
    with pytest.raises(ValueError, match="protected"):
        access.resolve(str(ssh / "id"))


@pytest.mark.parametrize("limited", [True, False])
def test_the_private_codex_home_is_never_readable(
    tmp_path: Path, home: Path, limited: bool
):
    data = tmp_path / "data"
    codex = data / "codex"
    codex.mkdir(parents=True)
    for name in ("auth.json", "verstehen-models.json", "history.jsonl"):
        (codex / name).write_text("CODEX-SECRET")
    (home / "alias").symlink_to(codex)
    settings = FileAccessSettings(restricted=limited, folders=[str(data), str(home)])
    access = SourceAccess(settings, data, home)
    for path in (codex, *codex.iterdir(), home / "alias/verstehen-models.json"):
        with pytest.raises(ValueError, match="is a protected location"):
            access.resolve(str(path))
    found = grep_sources(access, str(data), "CODEX-SECRET", None, False, False, 0, 10)
    assert found == "No matches found"


def test_protected_paths_ignore_case_and_unicode_normalization(
    tmp_path: Path, home: Path
):
    data = home / "Étude"
    access = SourceAccess(FileAccessSettings(restricted=False), data, home)
    for path in (
        home / "e\u0301TUDE" / "verstehen.db",
        home / "ÉTUDE" / "BACKUPS" / "session.db",
        home / "étude" / ".credentials-pending",
    ):
        with pytest.raises(ValueError, match="protected"):
            access.resolve(str(path))


def test_extra_file_exposes_only_that_file_and_lists_without_its_parent(
    tmp_path: Path, home: Path
):
    parent = home / "docs"
    parent.mkdir()
    attached = parent / "paper.txt"
    attached.write_text("needle in paper")
    (parent / "sibling.txt").write_text("needle in sibling")
    access = restricted(home, tmp_path, extra_files=[str(attached)])
    assert access.resolve(str(attached)) == attached
    with pytest.raises(ValueError, match="outside the allowed"):
        access.resolve(str(parent / "sibling.txt"))
    with pytest.raises(ValueError, match="outside the allowed"):
        access.resolve(str(parent))
    listing = list_sources(access, "", 500)
    assert listing == f"Allowed files:\n{attached}"
    assert find_sources(access, "", "*.txt", 100) == str(attached)
    found = grep_sources(access, "", "needle", None, False, True, 0, 100)
    assert str(attached) in found and "sibling" not in found


def test_extra_file_inside_extra_folder_is_listed_once(tmp_path: Path, home: Path):
    folder = home / "course"
    folder.mkdir()
    note = folder / "note.txt"
    note.write_text("x")
    access = restricted(
        home, tmp_path, extra_folders=[str(folder)], extra_files=[str(note)]
    )
    assert list_sources(access, "", 500) == f"Allowed folders:\n{folder}"


def test_output_is_unchanged_without_extras(tmp_path: Path, home: Path):
    folder = home / "course"
    folder.mkdir()
    access = SourceAccess(
        FileAccessSettings(restricted=True, folders=[str(folder)]),
        tmp_path / "data",
        home,
    )
    assert list_sources(access, "", 500) == f"Allowed folders:\n{folder}"
    assert access.files == []


async def attach(store: SessionFilesStore, session_id: str, *items: AttachedPath):
    assert await store.save_attachments(session_id, list(items))


def test_attachments_are_scoped_to_their_session_across_tools_and_workers(
    tmp_path: Path, home: Path
):
    folder = home / "course"
    folder.mkdir()
    (folder / "note.txt").write_text("session A only")
    Image.new("RGB", (4, 4), "red").save(folder / "pic.png")

    async def scenario():
        async with turn_service_context(tmp_path) as (service, session_a):
            session_b = (await service.sessions_store.create("B")).id
            files = SessionFilesStore(service.sessions_store.database)
            await attach(
                files, session_a, AttachedPath(path=str(folder), kind="folder")
            )
            settings = await service.settings_store.read()
            settings.file_access = FileAccessSettings(restricted=True)
            await service.settings_store.write(settings)

            def tools(session_id: str):
                return {
                    tool.name: tool.function
                    for tool in file_tools(
                        service.settings_store,
                        tmp_path / "data",
                        accepts_images=False,
                        session_files_store=files,
                        session_id=session_id,
                    )
                }

            result = await tools(session_a)["read"](str(folder / "note.txt"))
            assert "session A only" in str(result.return_value)
            with pytest.raises(ToolFailed, match="outside the allowed"):
                await tools(session_b)["read"](str(folder / "note.txt"))

            image = show_image_tool(
                service.settings_store, tmp_path / "data", files, session_a
            )
            shown = await image.function(str(folder / "pic.png"))
            assert "Shown to the learner" in str(shown.return_value)
            refused = show_image_tool(
                service.settings_store, tmp_path / "data", files, session_b
            )
            with pytest.raises(ToolFailed):
                await refused.function(str(folder / "pic.png"))

            for session_id, readable in ((session_a, True), (session_b, False)):
                dispatcher = JobDispatcher(
                    session_id,
                    service.jobs_store,
                    lambda job_id: None,
                    service.settings_store,
                    tmp_path / "data",
                    files,
                )
                access = await dispatcher.access()
                if readable:
                    assert access.resolve(str(folder / "note.txt"))
                else:
                    with pytest.raises(ValueError):
                        access.resolve(str(folder / "note.txt"))

            service.job_runner.session_files_store = files
            for session_id, readable in ((session_a, True), (session_b, False)):
                job = JobRecord(
                    session_id=session_id, kind="pdf", tool_call_id="t", input={}
                )
                access = await service.job_runner.source_access(job)
                assert bool(access.folders) == readable

    asyncio.run(scenario())


def test_attaching_mid_session_applies_to_the_next_access(tmp_path: Path, home: Path):
    note = home / "note.txt"
    note.write_text("x")

    async def scenario():
        async with turn_service_context(tmp_path) as (service, session_id):
            files = SessionFilesStore(service.sessions_store.database)
            settings = await service.settings_store.read()
            settings.file_access = FileAccessSettings(restricted=True)
            await service.settings_store.write(settings)

            async def access():
                return await session_source_access(
                    service.settings_store, files, session_id, tmp_path
                )

            with pytest.raises(ValueError):
                (await access()).resolve(str(note))
            await attach(files, session_id, AttachedPath(path=str(note), kind="file"))
            assert (await access()).resolve(str(note)) == note
            await attach(files, session_id)
            with pytest.raises(ValueError):
                (await access()).resolve(str(note))

    asyncio.run(scenario())


def test_attaching_and_detaching_never_changes_the_prompt_or_adds_messages(
    tmp_path: Path, home: Path
):
    folder = home / "course"
    folder.mkdir()
    paper = home / "paper.pdf"
    paper.write_bytes(b"%PDF")
    seen: list[tuple[str, list[str]]] = []

    async def stream(messages: list, info: AgentInfo):
        prompts = [
            str(part.content)
            for message in messages
            for part in message.parts
            if getattr(part, "part_kind", None) == "user-prompt"
        ]
        seen.append((info.instructions or "", prompts))
        yield "ok"

    async def scenario():
        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            files = SessionFilesStore(service.sessions_store.database)
            service.session_files_store = files
            await completed(await start(service, session_id))
            before = await service.turn_instructions(session_id, "prober")
            await attach(
                files,
                session_id,
                AttachedPath(path=str(folder), kind="folder"),
                AttachedPath(path=str(paper), kind="file"),
            )
            assert await service.turn_instructions(session_id, "prober") == before
            await completed(await start(service, session_id))
            await attach(files, session_id)
            assert await service.turn_instructions(session_id, "prober") == before
            await completed(await start(service, session_id))

    asyncio.run(scenario())
    assert len(seen) == 3
    assert len({instructions for instructions, _ in seen}) == 1
    assert str(folder) not in seen[1][0]
    for count, (_, prompts) in enumerate(seen, start=1):
        assert prompts == [seen[0][1][0]] * count


async def listed(tools: dict, **arguments) -> dict:
    return json.loads(await tools["list_attached_files"].function(**arguments))


def attached_tools(service, data_dir: Path, session_id: str, **options) -> dict:
    return {
        tool.name: tool
        for tool in file_tools(
            service.settings_store,
            data_dir,
            accepts_images=False,
            session_files_store=SessionFilesStore(service.sessions_store.database),
            session_id=session_id,
            **options,
        )
    }


def test_list_attached_files_reports_live_direct_and_folder_roots(
    tmp_path: Path, home: Path
):
    async def scenario():
        async with turn_service_context(tmp_path) as (service, session_id):
            database = service.sessions_store.database
            files = SessionFilesStore(database)
            folders = FolderFilesStore(database)
            graph = GraphStore(database)
            tools = attached_tools(service, tmp_path, session_id)
            assert await listed(tools) == {"session_id": session_id, "files": []}

            await place_in_folder(graph, session_id, "row")
            course = AttachedPath(path=str(home / "course"), kind="folder")
            syllabus = AttachedPath(path=str(home / "syllabus.md"), kind="file")
            paper = AttachedPath(path=str(home / "paper.pdf"), kind="file")
            assert await folders.save("shelf", [course])
            assert await folders.save("row", [syllabus])
            await attach(files, session_id, paper)
            direct = {"path": paper.path, "kind": "file", "source": "session"}
            assert (await listed(tools))["files"] == [
                direct,
                {
                    "path": syllabus.path,
                    "kind": "file",
                    "source": "folder",
                    "folder_id": "row",
                    "folder_name": "Row",
                },
                {
                    "path": course.path,
                    "kind": "folder",
                    "source": "folder",
                    "folder_id": "shelf",
                    "folder_name": "Shelf",
                },
            ]

            await place_in_folder(graph, session_id, None)
            assert (await listed(tools))["files"] == [direct]
            await attach(files, session_id)
            assert (await listed(tools))["files"] == []

    asyncio.run(scenario())


def test_only_chat_can_list_another_sessions_attached_files(tmp_path: Path, home: Path):
    paper = str(home / "paper.pdf")
    note = str(home / "note.txt")

    async def scenario():
        async with turn_service_context(tmp_path) as (service, session_id):
            other = (await service.sessions_store.create("Other")).id
            files = SessionFilesStore(service.sessions_store.database)
            await attach(files, session_id, AttachedPath(path=note, kind="file"))
            await attach(files, other, AttachedPath(path=paper, kind="file"))

            own = attached_tools(service, tmp_path, session_id)
            schema = own["list_attached_files"].function_schema.json_schema
            assert schema["properties"] == {}

            chat = attached_tools(
                service,
                tmp_path,
                session_id,
                allow_other_sessions=True,
                read_session_by_id=service.sessions_store.get,
            )
            schema = chat["list_attached_files"].function_schema.json_schema
            assert list(schema["properties"]) == ["session_id"]
            assert not schema.get("required")
            for blank in ({}, {"session_id": None}, {"session_id": "  "}):
                result = await listed(chat, **blank)
                assert result["session_id"] == session_id
                assert [item["path"] for item in result["files"]] == [note]
            result = await listed(chat, session_id=other)
            assert result["session_id"] == other
            assert [item["path"] for item in result["files"]] == [paper]
            with pytest.raises(ToolFailed, match="Unknown session_id: 'missing'"):
                await listed(chat, session_id="missing")

    asyncio.run(scenario())


def test_turns_offer_the_session_id_argument_to_chat_only(tmp_path: Path, home: Path):
    offered: list[list[str]] = []

    async def stream(messages: list, info: AgentInfo):
        tool = next(
            tool for tool in info.function_tools if tool.name == "list_attached_files"
        )
        offered.append(list(tool.parameters_json_schema["properties"]))
        yield "ok"

    async def scenario():
        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            chat = (await service.sessions_store.create("Chat", kind="chat")).id
            await completed(await start(service, session_id))
            await completed(await start(service, chat))

    asyncio.run(scenario())
    assert offered == [[], ["session_id"]]


def test_retargeted_attachments_are_unavailable_and_unreadable(
    tmp_path: Path, home: Path
):
    real = home / "real"
    real.mkdir()
    (real / "notes.txt").write_text("hi")
    secret = home / "secret.txt"
    secret.write_text("no")
    folder = home / "course"
    file = home / "paper.txt"
    folder.symlink_to(real)
    file.symlink_to(secret)
    access = restricted(
        home, tmp_path, extra_folders=[str(folder)], extra_files=[str(file)]
    )
    assert access.unavailable == 2
    for path in (folder / "notes.txt", file, secret):
        with pytest.raises(ValueError, match="outside the allowed"):
            access.resolve(str(path))


def test_regular_file_refuses_a_symlinked_parent_directory(tmp_path: Path):
    (tmp_path / "real" / "dir").mkdir(parents=True)
    (tmp_path / "real" / "dir" / "f.txt").write_text("x")
    (tmp_path / "link").symlink_to(tmp_path / "real")
    with regular_file(tmp_path / "real" / "dir" / "f.txt") as stream:
        assert stream.read() == b"x"
    with pytest.raises(OSError):
        with regular_file(tmp_path / "link" / "dir" / "f.txt"):
            pass


def test_regular_file_refuses_a_fifo_directory_and_symlinked_file_without_blocking(
    tmp_path: Path,
):
    os.mkfifo(tmp_path / "pipe")
    (tmp_path / "f.txt").write_text("x")
    (tmp_path / "alias.txt").symlink_to(tmp_path / "f.txt")
    with pytest.raises(ValueError, match="Not a file"):
        with regular_file(tmp_path / "pipe"):
            pass
    for path in (tmp_path, tmp_path / "alias.txt"):
        with pytest.raises(OSError):
            with regular_file(path):
                pass


def test_execute_only_ancestor_directories_can_be_traversed_but_symlinks_stay_refused(
    tmp_path: Path,
):
    gate = tmp_path / "gate"
    (gate / "dir").mkdir(parents=True)
    (gate / "dir" / "f.txt").write_text("x")
    (tmp_path / "link").symlink_to(gate)
    gate.chmod(0o111)
    try:
        with regular_file(gate / "dir" / "f.txt") as stream:
            assert stream.read() == b"x"
        assert readable_directory(unlinked(gate / "dir")) == gate / "dir"
        with pytest.raises(OSError):
            with regular_file(tmp_path / "link" / "dir" / "f.txt"):
                pass
        with pytest.raises(OSError):
            unlinked(tmp_path / "link" / "dir")
    finally:
        gate.chmod(0o700)


def test_attached_roots_are_kept_as_named_and_never_resolved(
    tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch
):
    folder = home / "course"
    folder.mkdir()
    file = home / "paper.txt"
    file.write_text("hi")
    resolved: list[Path] = []
    original = Path.resolve

    def spy(self: Path, strict: bool = False) -> Path:
        resolved.append(self)
        return original(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", spy)
    access = restricted(
        home, tmp_path, extra_folders=[str(folder)], extra_files=[str(file)]
    )
    assert access.unavailable == 0
    assert folder not in resolved and file not in resolved
    assert access.folders == [folder] and access.files == [file]


async def place_in_folder(graph: GraphStore, session_id: str, folder_id: str | None):
    async with graph.transaction() as ledger:
        if folder_id and not ledger.organization.folders:
            ledger.organization.folders = [
                SourceFolder(
                    id="shelf", name="Shelf", parent_id=None, created_at="2026-12-02"
                ),
                SourceFolder(
                    id="row", name="Row", parent_id="shelf", created_at="2026-12-02"
                ),
            ]
        ledger.organization.placements[session_id] = SourcePlacement(
            folder_id=folder_id
        )


def test_folder_files_reach_tools_and_follow_a_move(tmp_path: Path, home: Path):
    course = home / "course"
    course.mkdir()
    (course / "note.txt").write_text("from the folder")

    async def scenario():
        async with turn_service_context(tmp_path) as (service, session_id):
            database = service.sessions_store.database
            files = SessionFilesStore(database)
            graph = GraphStore(database)
            settings = await service.settings_store.read()
            settings.file_access = FileAccessSettings(restricted=True)
            await service.settings_store.write(settings)
            await place_in_folder(graph, session_id, "row")
            assert await FolderFilesStore(database).save(
                "shelf", [AttachedPath(path=str(course), kind="folder")]
            )

            async def readable() -> bool:
                access = await session_source_access(
                    service.settings_store, files, session_id, tmp_path
                )
                try:
                    access.resolve(str(course / "note.txt"))
                except ValueError:
                    return False
                return True

            assert await readable()
            await place_in_folder(graph, session_id, None)
            assert not await readable()

    asyncio.run(scenario())
