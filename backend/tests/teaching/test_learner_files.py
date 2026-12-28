import asyncio
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from PIL import Image
from pydantic_ai.messages import BinaryContent, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from backend.tests.session.test_sessions_api import client_for
from backend.tests.session.test_turns import (
    completed,
    scripted,
    start,
    turn_service_context,
)
from backend.tests.teaching.test_teaching_flow import call
from verstehen.session.projection import to_llm_messages
from verstehen.store.backup import backup_database
from verstehen.store.database import open_database
from verstehen.store.migrate import migrate
from verstehen.store.settings import (
    FILE_ACCESS_ERROR,
    FILE_ACCESS_UNREADABLE,
    FileAccessSettings,
    SettingsStore,
)
from verstehen.teaching.files.access import SourceAccess
from verstehen.teaching.files.read import read_source
from verstehen.teaching.files.search import find_sources, grep_sources, list_sources
from verstehen.teaching.files.tools import file_tools


@pytest.fixture
def learner_home(tmp_path: Path, monkeypatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("LH_AUTH_FILE", raising=False)
    return home


def test_file_tools_refuse_named_and_canonical_protected_locations_and_paths_outside_allowed_folders(
    tmp_path: Path, learner_home: Path
):
    async def scenario():
        allowed = learner_home / "sources"
        allowed.mkdir()
        outside = learner_home / "outside"
        outside.mkdir()
        (outside / "outside-note.txt").write_text("private")
        (allowed / "escape").symlink_to(outside, target_is_directory=True)
        canonical = tmp_path / "canonical-ssh"
        canonical.mkdir()
        (canonical / "id_test").write_text("synthetic")
        (learner_home / ".SSH").symlink_to(canonical, target_is_directory=True)
        (allowed / "sensitive_alias").symlink_to(canonical, target_is_directory=True)
        (allowed / ".env.local").write_text("synthetic")
        (allowed / "auth.json").write_text("synthetic")
        (tmp_path / "credentials.json").write_text("synthetic")
        (tmp_path / ".credentials-current").write_text("synthetic")
        model = scripted(
            tmp_path,
            [
                {
                    "tool_calls": [
                        call("read", {"path": "~/.SSH/id_test"}),
                        call("ls", {"path": str(canonical)}),
                        call(
                            "read", {"path": str(allowed / "sensitive_alias/id_test")}
                        ),
                        call("read", {"path": str(allowed / ".env.local")}),
                        call("read", {"path": str(allowed / "auth.json")}),
                        call("read", {"path": str(tmp_path / "credentials.json")}),
                        call("read", {"path": str(tmp_path / ".credentials-current")}),
                        call("find", {"path": str(outside), "pattern": "*"}),
                        call(
                            "grep",
                            {"path": str(allowed / "escape"), "pattern": "private"},
                        ),
                    ]
                },
                {"text": "Access checks complete."},
            ],
        )
        async with turn_service_context(tmp_path, model) as (service, session_id):
            settings = await service.settings_store.read()
            settings.file_access = FileAccessSettings(
                restricted=True, folders=[str(allowed)]
            )
            await service.settings_store.write(settings)
            await completed(await start(service, session_id))
            entries = await service.entries_store.list(session_id)
            results = [entry for entry in entries if entry.kind == "tool_result"]
            assert len(results) == 9 and all(result.is_error for result in results)
            assert all(
                "is a protected location." in result.text for result in results[:7]
            )
            assert all(
                "is outside the allowed folders" in result.text
                for result in results[7:]
            )

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "malformed",
    [
        [],
        {"restricted": "false"},
        {"folders": [42]},
        {"folders": ["relative"]},
        {"unknown": True},
    ],
)
def test_malformed_saved_file_access_fails_closed_with_learnharness_error(
    tmp_path: Path, learner_home: Path, malformed
):
    async def scenario():
        model = scripted(
            tmp_path,
            [
                {"tool_calls": [call("ls", {"path": str(learner_home)})]},
                {"text": "File access is blocked."},
            ],
        )
        async with turn_service_context(tmp_path, model) as (service, session_id):
            await service.settings_store.set("file_access", malformed)
            assert (await service.settings_store.read()).file_access.restricted
            await completed(await start(service, session_id))
            entries = await service.entries_store.list(session_id)
            result = next(entry for entry in entries if entry.kind == "tool_result")
            assert result.is_error and result.text == FILE_ACCESS_ERROR

    asyncio.run(scenario())


def test_file_tools_refresh_policy_in_same_turn_and_read_search_from_allowed_folders(
    tmp_path: Path, learner_home: Path
):
    async def scenario():
        allowed = learner_home / "sources"
        allowed.mkdir()
        (allowed / "note.txt").write_text("Start\nAnswer\n")
        (allowed / ".env").write_text("Answer but protected\n")
        nested = allowed / "nested"
        nested.mkdir()
        (nested / "example.md").write_text("Another answer")
        requests = 0
        results: list[ToolReturnPart] = []

        async def stream(messages: list, info: AgentInfo):
            nonlocal requests
            requests += 1
            if requests == 1:
                yield {
                    0: DeltaToolCall(
                        name="read",
                        json_args='{"path":"sources/note.txt","limit":1}',
                        tool_call_id="read",
                    )
                }
            elif requests == 2:
                results.extend(
                    part
                    for part in messages[-1].parts
                    if isinstance(part, ToolReturnPart)
                )
                settings = await service.settings_store.read()
                settings.file_access = FileAccessSettings(
                    restricted=True, folders=[str(allowed)]
                )
                await service.settings_store.write(settings)
                yield {
                    0: DeltaToolCall(name="ls", json_args="{}", tool_call_id="ls"),
                    1: DeltaToolCall(
                        name="find",
                        json_args='{"pattern":"*.{txt,md}"}',
                        tool_call_id="find",
                    ),
                    2: DeltaToolCall(
                        name="grep",
                        json_args='{"pattern":"answer","ignoreCase":true,"context":1}',
                        tool_call_id="grep",
                    ),
                }
            else:
                results.extend(
                    part
                    for part in messages[-1].parts
                    if isinstance(part, ToolReturnPart)
                )
                yield "Done."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            await completed(await start(service, session_id))
            by_name = {part.tool_name: part.content for part in results}
            assert (
                by_name["read"]
                == "Start\n\n[2 more lines in file. Use offset=2 to continue.]"
            )
            assert by_name["ls"] == f"Allowed folders:\n{allowed}"
            assert isinstance(found := by_name["find"], str)
            assert set(found.splitlines()) == {
                str(allowed / "note.txt"),
                str(nested / "example.md"),
            }
            assert isinstance(grep := by_name["grep"], str)
            assert set(grep.splitlines()) == {
                f"{allowed}/note.txt-1- Start",
                f"{allowed}/note.txt:2: Answer",
                f"{allowed}/note.txt-3- ",
                f"{nested}/example.md:1: Another answer",
            }

    asyncio.run(scenario())


def test_read_image_remains_a_tool_attachment_in_saved_model_history(
    tmp_path: Path, learner_home: Path
):
    async def scenario():
        image = learner_home / "diagram.bmp"
        Image.new("RGB", (3, 2)).save(image)
        attachments: list[BinaryContent] = []

        async def stream(messages: list, info: AgentInfo):
            if len(messages) == 1:
                yield {
                    0: DeltaToolCall(
                        name="read",
                        json_args=json.dumps({"path": str(image)}),
                        tool_call_id="image",
                    )
                }
            else:
                result = next(
                    part
                    for part in messages[-1].parts
                    if isinstance(part, ToolReturnPart)
                )
                assert isinstance(result.content, list)
                attachments.extend(
                    item for item in result.content if isinstance(item, BinaryContent)
                )
                yield "I can see it."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            await completed(await start(service, session_id))
            assert len(attachments) == 1 and attachments[0].media_type == "image/png"
            entries = await service.entries_store.list(session_id)
            result = next(entry for entry in entries if entry.kind == "tool_result")
            assert (
                result.text
                == "Read image file [image/png]\n[Image converted from image/bmp to image/png.]"
            )
            messages = to_llm_messages(entries, data_dir=tmp_path)
            returned = next(
                part
                for message in messages
                for part in message.parts
                if isinstance(part, ToolReturnPart)
            )
            assert returned.content == [result.text, attachments[0]]

    asyncio.run(scenario())


def test_file_access_route_normalizes_folders_and_returns_learnharness_errors(
    tmp_path: Path,
):
    with client_for(tmp_path, [{"text": "ready"}]) as client:
        settings = client.get("/api/settings").json()
        settings["file_access"] = {
            "restricted": True,
            "folders": [" ~/Sources ", "~/Sources", str(tmp_path)],
        }
        saved = client.put("/api/settings", json=settings)
        assert saved.status_code == 200
        assert saved.json()["file_access"] == {
            "restricted": True,
            "folders": ["~/Sources", str(tmp_path)],
        }
        settings["file_access"]["restricted"] = "true"
        malformed = client.put("/api/settings", json=settings)
        assert malformed.status_code == 400
        assert malformed.json() == {"error": "fileAccess.restricted must be a boolean"}
        assert (
            client.get("/api/settings").json()["file_access"]
            == saved.json()["file_access"]
        )


def test_settings_exposes_the_malformed_file_policy_for_repair(tmp_path: Path):
    with client_for(tmp_path, [{"text": "ready"}]) as client:
        assert client.portal is not None
        assert isinstance(client.app, FastAPI)
        client.portal.call(
            client.app.state.provider_service.settings_store.set,
            "file_access",
            {"restricted": "corrupt"},
        )
        settings = client.get("/api/settings").json()
        assert settings.pop("file_access_error") == FILE_ACCESS_UNREADABLE
        assert settings["file_access"] == {"restricted": True, "folders": []}
        settings["file_access"]["folders"] = ["~/Notes"]
        assert client.put("/api/settings", json=settings).status_code == 200
        assert "file_access_error" not in client.get("/api/settings").json()


def test_file_tools_never_open_plugin_data_for_any_agent_search(
    tmp_path: Path, learner_home: Path
):
    async def scenario():
        data = tmp_path / "plugins" / "mcp-servers" / "data"
        data.mkdir(parents=True)
        (data / "servers.json").write_text("PLUGIN-SECRET")
        (tmp_path / "plugins" / "mcp-servers" / "README.md").write_text("PLUGIN-SECRET")
        linked = learner_home / "linked-data"
        linked.mkdir()
        (linked / "token.txt").write_text("PLUGIN-SECRET")
        (tmp_path / "plugins" / "other").mkdir()
        (tmp_path / "plugins" / "other" / "data").symlink_to(
            linked, target_is_directory=True
        )
        (learner_home / "alias").symlink_to(data, target_is_directory=True)
        root = str(tmp_path / "plugins")
        model = scripted(
            tmp_path,
            [
                {
                    "tool_calls": [
                        call("read", {"path": str(data / "servers.json")}),
                        call("read", {"path": "~/alias/servers.json"}),
                        call("read", {"path": "~/linked-data/token.txt"}),
                        call("ls", {"path": str(data)}),
                        call("grep", {"path": str(data), "pattern": "SECRET"}),
                        call("find", {"path": str(data), "pattern": "*"}),
                        call("grep", {"path": root, "pattern": "SECRET"}),
                        call("find", {"path": root, "pattern": "*"}),
                        call("grep", {"path": str(learner_home), "pattern": "SECRET"}),
                    ]
                },
                {"text": "Access checks complete."},
            ],
        )
        async with turn_service_context(tmp_path, model) as (service, session_id):
            await completed(await start(service, session_id))
            entries = await service.entries_store.list(session_id)
            results = [entry for entry in entries if entry.kind == "tool_result"]
            assert len(results) == 9
            assert all(
                result.is_error and "is a protected location." in result.text
                for result in results[:6]
            )
            grep_plugins, find_plugins, grep_home = results[6:]
            assert "README.md" in grep_plugins.text
            assert "servers.json" not in grep_plugins.text
            assert find_plugins.text == "mcp-servers/README.md"
            assert grep_home.text == "No matches found"

    asyncio.run(scenario())


@pytest.mark.parametrize("linked", [False, True])
def test_file_tools_never_open_the_app_database_or_its_sidecars(
    tmp_path: Path, learner_home: Path, linked: bool
):
    data = tmp_path / "data"
    data.mkdir()
    elsewhere = learner_home / "elsewhere"
    elsewhere.mkdir()
    suffixes = ("", "-wal", "-shm", "-journal")
    folder = elsewhere if linked else data
    for suffix in suffixes:
        (folder / f"verstehen.db{suffix}").write_text("DB-SECRET")
        if linked:
            (data / f"verstehen.db{suffix}").symlink_to(
                folder / f"verstehen.db{suffix}"
            )
    (folder / "notes.txt").write_text("DB-SECRET")
    (learner_home / "alias").symlink_to(
        folder / "verstehen.db", target_is_directory=False
    )
    access = SourceAccess(FileAccessSettings(restricted=False), data, learner_home)
    for suffix in suffixes:
        for path in (data / f"verstehen.db{suffix}", folder / f"verstehen.db{suffix}"):
            with pytest.raises(ValueError, match="is a protected location."):
                access.resolve(str(path))
    with pytest.raises(ValueError, match="is a protected location."):
        grep_sources(access, "~/alias", "SECRET", None, False, False, 0, 10)
    assert find_sources(access, str(folder), "*", 10) == "notes.txt"
    restricted = SourceAccess(
        FileAccessSettings(restricted=True, folders=[str(folder)]), data, learner_home
    )
    assert list_sources(restricted, str(folder), 10) == "notes.txt"
    assert (
        grep_sources(access, str(folder), "SECRET", None, False, False, 0, 10)
        == "notes.txt:1: DB-SECRET"
    )


def test_sidecars_beside_a_linked_database_are_protected(
    tmp_path: Path, learner_home: Path
):
    data = tmp_path / "data"
    data.mkdir()
    target = learner_home / "moved.sqlite"
    target.write_text("synthetic")
    (data / "verstehen.db").symlink_to(target)
    access = SourceAccess(FileAccessSettings(restricted=False), data, learner_home)
    for suffix in ("", "-wal", "-shm", "-journal"):
        with pytest.raises(ValueError, match="is a protected location."):
            access.resolve(f"{target}{suffix}")


@pytest.mark.parametrize("linked", [False, True])
def test_file_tools_never_open_learnharness_import_backups(
    tmp_path: Path, learner_home: Path, linked: bool
):
    data = tmp_path / "data"
    data.mkdir()
    if linked:
        elsewhere = learner_home / "moved-backups"
        elsewhere.mkdir()
        (data / "backups").symlink_to(elsewhere, target_is_directory=True)

    async def save_database():
        async with open_database(data / "verstehen.db") as database:
            await migrate(database)
            await SettingsStore(database).set("note", "BACKUP-SECRET")

    asyncio.run(save_database())
    backup = data / "backups" / "transfer" / "verstehen.db"
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup_database(data / "verstehen.db", backup)
    assert b"BACKUP-SECRET" in backup.read_bytes()
    (data / "verstehen.db").unlink()
    (learner_home / "alias").symlink_to(backup)
    access = SourceAccess(FileAccessSettings(restricted=False), data, learner_home)
    for path in (backup, backup.resolve(), learner_home / "alias"):
        for tool in (
            lambda: access.resolve(str(path)),
            lambda: grep_sources(
                access, str(path), "SECRET", None, False, False, 0, 10
            ),
            lambda: find_sources(access, str(path), "*", 10),
        ):
            with pytest.raises(ValueError, match="is a protected location."):
                tool()
    for root in (data, learner_home):
        assert "verstehen.db" not in find_sources(access, str(root), "**/*", 10)
        assert (
            grep_sources(access, str(root), "SECRET", None, False, False, 0, 10)
            == "No matches found"
        )


def test_read_truncates_oversized_first_line_at_utf8_boundary_and_advances_offset(
    tmp_path: Path, learner_home: Path
):
    single = learner_home / "single-long.txt"
    single.write_text("a" * 60_000)
    single_out = read_source(
        single, 1, None, tmp_path, accepts_images=False
    ).return_value
    assert isinstance(single_out, str)
    assert single_out.splitlines()[0] == "a" * 51_200
    assert (
        "[Showing line 1 of 1 (truncated at 50.0KB limit; remainder of line omitted).]"
        in single_out
    )
    assert "Use offset=" not in single_out

    multi = learner_home / "multi-long.txt"
    multi.write_text("a" + "😀" * 15_000 + "\nsecond line\nthird line")
    first_out = read_source(multi, 1, None, tmp_path, accepts_images=False).return_value
    assert isinstance(first_out, str)
    head = first_out.splitlines()[0]
    assert head == "a" + "😀" * 12_799
    assert len(head.encode("utf-8")) <= 51_200
    assert "\ufffd" not in first_out
    assert (
        "[Showing line 1 of 3 (truncated at 50.0KB limit; remainder of line omitted). Use offset=2 to continue.]"
        in first_out
    )
    second_out = read_source(
        multi, 2, None, tmp_path, accepts_images=False
    ).return_value
    assert second_out == "second line\nthird line"

    later = learner_home / "later-long.txt"
    later.write_text("first line\n" + "b" * 60_000 + "\nlast line")
    later_out = read_source(later, 2, 1, tmp_path, accepts_images=False).return_value
    assert isinstance(later_out, str)
    assert later_out.splitlines()[0] == "b" * 51_200
    assert (
        "[Showing line 2 of 3 (truncated at 50.0KB limit; remainder of line omitted). Use offset=3 to continue.]"
        in later_out
    )


def test_ls_and_find_reject_nonpositive_limits_in_schema_and_validation(
    tmp_path: Path, learner_home: Path
):
    (learner_home / "lesson.md").write_text("learner notes\n")

    async def scenario():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            tools = {
                tool.name: tool
                for tool in file_tools(settings_store, tmp_path, accepts_images=False)
            }
            for name in ("ls", "find"):
                tool = tools[name]
                schema = tool.function_schema.json_schema
                assert schema["properties"]["limit"]["minimum"] == 1
                base: dict[str, object] = {"path": str(learner_home)}
                if name == "find":
                    base["pattern"] = "*.md"
                for bad_limit in (0, -1):
                    with pytest.raises(Exception, match="limit"):
                        tool.function_schema.validator.validate_python(
                            {**base, "limit": bad_limit}
                        )
                for good_limit in (None, 1):
                    args = dict(base)
                    if good_limit is not None:
                        args["limit"] = good_limit
                    validated = tool.function_schema.validator.validate_python(args)
                    result = await tool.function(**validated)
                    assert result.return_value.splitlines()[0] == "lesson.md"

    asyncio.run(scenario())


def test_globstar_preserves_directory_boundaries(tmp_path: Path, learner_home: Path):
    access = SourceAccess(FileAccessSettings(restricted=False), tmp_path, learner_home)
    for folder in ("notes", "mynotes", "deep/notes", "deep/mynotes"):
        target = learner_home / folder
        target.mkdir(parents=True)
        (target / "lesson.md").write_text("source marker\n")
    for pattern in ("**/notes/*.md", "notes/*.md", "/**/notes/*.md"):
        found = sorted(
            find_sources(access, str(learner_home), pattern, 100).splitlines()
        )
        assert found == ["deep/notes/lesson.md", "notes/lesson.md"]
        searched = sorted(
            grep_sources(
                access, str(learner_home), "marker", pattern, False, False, 0, 100
            ).splitlines()
        )
        assert searched == [
            "deep/notes/lesson.md:1: source marker",
            "notes/lesson.md:1: source marker",
        ]

    for folder in ("src", "src/deep", "src/deep/more"):
        target = learner_home / folder
        target.mkdir(parents=True)
        (target / "test.ts").write_text("example\n")
        (target / "contest.ts").write_text("example\n")
    found_ts = sorted(
        find_sources(access, str(learner_home), "src/**/test.ts", 100).splitlines()
    )
    assert found_ts == ["src/deep/more/test.ts", "src/deep/test.ts", "src/test.ts"]
