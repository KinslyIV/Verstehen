"""The notebook tool for Code agents and the Marimo tab's calls, over fake servers."""

import asyncio
import importlib
import secrets
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed

from verstehen.plugins.context import (
    CodeCall,
    CodeToolCall,
    PluginContext,
    PluginTurnContext,
    code_tool_call,
)
from verstehen.plugins.core import CORE_PLUGINS
from verstehen.plugins.loader import forget_backend, load_backend
from verstehen.plugins.manifest import PluginManifest

DIST = CORE_PLUGINS["marimo-visualizer"] / "dist"
NOTEBOOK = "import marimo\n\napp = marimo.App()\n\n\n@app.cell\ndef _():\n    return\n"
PROJECT_LAUNCH = ("project", "Running in the project's own virtual environment.")
PLUGIN_LAUNCH = ("plugin", "Running in Marimo Visualizer's own environment.")


class FakeServer:
    """A project server that answers checks from a script and records what is published."""

    def __init__(self, launch: tuple[str, str]) -> None:
        self.launch = type("Launch", (), {"environment": launch[0], "note": launch[1]})
        self.alive = True
        self.instance = secrets.token_hex(8)
        self.answers: list[dict[str, Any]] = []
        self.published: dict[str, Path] = {}
        self.tokens: dict[str, str] = {}
        self.unpublished: list[str] = []
        self.validated: list[tuple[str, str]] = []
        self.hold_check: asyncio.Event | None = None
        self.hold_publish: asyncio.Event | None = None
        self.failing_publishes = 0

    async def validate(self, code: str, filename: str) -> dict[str, Any]:
        self.validated.append((code, filename))
        if self.hold_check:
            await self.hold_check.wait()
        if self.answers:
            return self.answers.pop(0)
        return {"ok": True, "warnings": []}

    async def publish(self, notebook_id: str, copy: Path) -> str:
        if self.hold_publish:
            await self.hold_publish.wait()
        if self.failing_publishes:
            self.failing_publishes -= 1
            raise RuntimeError("The notebook server did not answer.")
        assert copy.is_file()
        token = self.tokens.setdefault(notebook_id, secrets.token_hex(32))
        self.published[notebook_id] = copy
        return f"http://127.0.0.2:1/n/{token}/"

    async def unpublish(self, notebook_id: str) -> None:
        self.unpublished.append(notebook_id)
        self.published.pop(notebook_id, None)


class FakeServers:
    """Stands in for `ProjectServers`: one fake server per project folder."""

    launch: tuple[str, str] = PROJECT_LAUNCH

    def __init__(self, *arguments: Any) -> None:
        self.by_folder: dict[Path, FakeServer] = {}
        self.stopped = 0
        self.closed = 0
        self.unreachable = False

    def running(self, folder: Path) -> FakeServer | None:
        return self.by_folder.get(folder.resolve())

    async def ensure(self, folder: Path) -> FakeServer:
        if self.unreachable:
            raise RuntimeError("The notebook server failed to start: no output")
        key = folder.resolve()
        if key not in self.by_folder:
            self.by_folder[key] = FakeServer(self.launch)
        return self.by_folder[key]

    @asynccontextmanager
    async def use(self, folder: Path) -> AsyncIterator[FakeServer]:
        yield await self.ensure(folder)

    async def stop_all(self) -> None:
        self.stopped += 1
        self.by_folder.clear()

    async def close(self) -> None:
        self.closed += 1


class FakeRuntime:
    safe_to_release = True
    status: dict[str, Any] = {"phase": "idle", "installedPackages": []}

    async def update_settings(self, settings: dict[str, Any]) -> None:
        pass

    async def suspend(self) -> None:
        pass

    async def close(self) -> None:
        pass


@dataclass
class Plugin:
    context: PluginContext
    servers: FakeServers
    project: Path
    events: list[tuple[str, Any]]
    window: dict[str, int]
    sessions: set[str] = field(default_factory=lambda: {"s1", "s2"})
    session: str = "s1"

    @property
    def server(self) -> FakeServer:
        found = self.servers.running(self.project)
        assert found is not None
        return found

    async def request(self, operation: str, value: Any = None) -> Any:
        call = {"op": operation, "input": value}
        return await self.context.exposed["request"].function(call)

    async def trust(self, trusted: bool) -> None:
        await self.request("update-settings", {"patch": {"trustLocalPython": trusted}})

    def tool(self) -> Tool[None]:
        create = next(
            item.create_tools
            for item in self.context.contributions
            if item.create_tools and item.agents == ("code",)
        )
        [function] = create(PluginTurnContext(None, "code"))
        assert not isinstance(function, Tool)
        return Tool(function)

    async def show(self, path: str, title: str = "Orbits") -> str:
        token = code_tool_call.set(CodeToolCall(self.context.id, None))
        try:
            return await self.tool().function(path=path, title=title)
        finally:
            code_tool_call.reset(token)

    def write(self, name: str = "orbits.py", code: str = NOTEBOOK) -> Path:
        path = self.project / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code)
        return path

    def topics(self) -> list[str]:
        return [topic for topic, _ in self.events]

    def copies(self) -> list[str]:
        return sorted(
            item.name
            for item in (self.context.data_directory / "code-notebooks").iterdir()
        )


@pytest.fixture
def backend() -> Iterator[ModuleType]:
    manifest = PluginManifest.model_validate_json((DIST / "manifest.json").read_text())
    yield load_backend(manifest, DIST)
    forget_backend(manifest.id)


@asynccontextmanager
async def activated(
    backend: ModuleType,
    tmp_path: Path,
    *,
    trusted: bool = True,
    launch: tuple[str, str] = PROJECT_LAUNCH,
    sessions: set[str] | None = None,
) -> AsyncIterator[Plugin]:
    project = tmp_path / "project"
    project.mkdir(parents=True, exist_ok=True)
    events: list[tuple[str, Any]] = []
    window = {"count": 0}
    state: dict[str, Any] = {}

    async def resolve(cwd: str | None) -> CodeCall:
        return CodeCall(state["plugin"].session, str(project))

    async def existing(ids: Any) -> set[str]:
        return set(ids) & state["plugin"].sessions

    context = PluginContext(
        "marimo-visualizer",
        DIST,
        tmp_path / "data",
        lambda plugin_id, topic, value: events.append((topic, value)),
        asyncio.get_running_loop(),
        resolve_code_call=resolve,
        existing_sessions=existing,
        window_count=lambda: window["count"],
    )
    servers = FakeServers()
    servers.launch = launch
    setattr(backend, "Runtime", lambda directory, emit: FakeRuntime())
    setattr(backend, "ProjectServers", lambda *arguments: servers)
    plugin = Plugin(context, servers, project, events, window)
    if sessions is not None:
        plugin.sessions = sessions
    state["plugin"] = plugin
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    await backend.activate(context)
    try:
        if trusted:
            await plugin.trust(True)
        yield plugin
    finally:
        await context.close()


def run(backend: ModuleType, tmp_path: Path, scenario: Any, **options: Any) -> None:
    async def main() -> None:
        async with activated(backend, tmp_path, **options) as plugin:
            await scenario(plugin)

    asyncio.run(main())


def test_the_tool_is_offered_to_code_agents_only_with_short_instructions(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        agents = {item.agents for item in plugin.context.contributions}
        assert ("code",) in agents
        assert plugin.tool().name == "marimo_show_notebook"
        [text] = [
            item.instructions
            for item in plugin.context.contributions
            if item.agents == ("code",) and item.instructions
        ]
        assert callable(text)
        assert len(text()) < 700 and "marimo_show_notebook" in text()
        for item in plugin.context.contributions:
            if item.agents != ("code",):
                assert "code" not in item.agents

    run(backend, tmp_path, scenario)


def test_nothing_runs_while_trust_is_off_and_the_agent_is_told_how_to_turn_it_on(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        with pytest.raises(ToolFailed, match=r"Settings → Plugins → Marimo Visualizer"):
            await plugin.show("orbits.py")
        assert plugin.servers.by_folder == {}
        state = await plugin.request("code-state", {"sessionId": "s1"})
        assert state["trusted"] is False
        with pytest.raises(ValueError, match="no longer exists"):
            await plugin.request("code-open", {"sessionId": "s1", "id": "x"})

    run(backend, tmp_path, scenario, trusted=False)


def test_turning_trust_off_stops_every_project_server(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        assert plugin.servers.by_folder
        await plugin.trust(False)
        assert plugin.servers.stopped == 1
        assert plugin.servers.by_folder == {}
        with pytest.raises(ToolFailed, match="Trust local Python execution is off"):
            await plugin.show("orbits.py")

    run(backend, tmp_path, scenario)


def test_disabling_the_plugin_stops_its_project_servers(
    backend: ModuleType, tmp_path: Path
):
    async def main():
        async with activated(backend, tmp_path) as plugin:
            servers = plugin.servers
        assert servers.closed == 1

    asyncio.run(main())


@pytest.mark.parametrize("kind", ["outside", "parent", "symlink", "missing", "text"])
def test_a_file_outside_the_project_or_not_a_notebook_is_refused(
    backend: ModuleType, tmp_path: Path, kind: str
):
    async def scenario(plugin: Plugin):
        other = tmp_path / "other.py"
        other.write_text(NOTEBOOK)
        plugin.write()
        (plugin.project / "notes.txt").write_text("x")
        (plugin.project / "link.py").symlink_to(other)
        path = {
            "outside": str(other),
            "parent": "../other.py",
            "symlink": "link.py",
            "missing": "nope.py",
            "text": "notes.txt",
        }[kind]
        with pytest.raises(ToolFailed) as refused:
            await plugin.show(path)
        text = str(refused.value)
        assert ("not inside the project folder" in text) == (
            kind in ("outside", "parent", "symlink")
        )
        assert plugin.servers.by_folder == {} and plugin.copies() == []

    run(backend, tmp_path, scenario)


def test_a_file_that_is_too_large_or_not_text_is_refused(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write("big.py", "x = 1\n" * 100_000)
        (plugin.project / "binary.py").write_bytes(b"\xff\xfe\x00")
        with pytest.raises(ToolFailed, match="larger than"):
            await plugin.show("big.py")
        with pytest.raises(ToolFailed, match="not UTF-8"):
            await plugin.show("binary.py")

    run(backend, tmp_path, scenario)


def test_a_path_inside_the_project_works_absolute_or_relative(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        path = plugin.write("notebooks/a.py")
        await plugin.show(str(path), "Absolute")
        await plugin.show("notebooks/a.py", "Relative")
        state = await plugin.request("code-state", {"sessionId": "s1"})
        [record] = state["notebooks"]
        assert (record["path"], record["title"], record["revision"]) == (
            "notebooks/a.py",
            "Relative",
            2,
        )

    run(backend, tmp_path, scenario)


def test_a_checked_notebook_is_saved_for_its_session_and_each_version_announced(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        text = await plugin.show("orbits.py")
        assert text.startswith('Saved notebook "Orbits" (orbits.py, revision 1)')
        [(_, new)] = [item for item in plugin.events if item[0] == "code-notebook-new"]
        assert new["sessionId"] == "s1" and new["title"] == "Orbits"
        assert plugin.server.validated == [(NOTEBOOK, "orbits.py")]
        [copy] = plugin.copies()
        assert copy == f"{new['id']}-v1.py"
        assert (
            plugin.context.data_directory / "code-notebooks" / copy
        ).read_text() == NOTEBOOK

        plugin.write(code=NOTEBOOK + "# changed\n")
        again = await plugin.show("orbits.py", "Orbits 2")
        assert again.startswith('Updated notebook "Orbits 2" (orbits.py, revision 2)')
        assert plugin.topics().count("code-notebook-new") == 2
        assert plugin.topics().count("code-notebooks-changed") == 2
        [state_copy] = plugin.copies()
        assert state_copy == f"{new['id']}-v2.py"
        state = await plugin.request("code-state", {"sessionId": "s1"})
        assert [item["id"] for item in state["notebooks"]] == [new["id"]]
        assert (await plugin.request("code-state", {"sessionId": "s2"}))[
            "notebooks"
        ] == []

    run(backend, tmp_path, scenario)


def test_the_browser_link_is_given_only_while_no_window_is_open(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        closed = await plugin.show("orbits.py")
        link = plugin.server.tokens
        assert "No Verstehen window is open" in closed
        [token] = link.values()
        assert f"http://127.0.0.2:1/n/{token}/" in closed
        assert len(token) == 64 and "about a minute" in closed
        plugin.window["count"] = 1
        opened = await plugin.show("orbits.py")
        assert "http://" not in opened and "No Verstehen window" not in opened

    run(backend, tmp_path, scenario)


def test_each_notebook_has_its_own_link(backend: ModuleType, tmp_path: Path):
    async def scenario(plugin: Plugin):
        plugin.write("a.py")
        plugin.write("b.py")
        await plugin.show("a.py", "A")
        await plugin.show("b.py", "B")
        assert len(set(plugin.server.tokens.values())) == 2

    run(backend, tmp_path, scenario)


def test_a_failed_check_names_the_error_and_saves_nothing(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        plugin.server.answers.append(
            {
                "ok": False,
                "stage": "runtime",
                "error": "NameError: name 'rate' is not defined\nAt: y = rate * 2",
                "warnings": [],
            }
        )
        plugin.write(code=NOTEBOOK + "# broken\n")
        with pytest.raises(ToolFailed) as failed:
            await plugin.show("orbits.py")
        text = str(failed.value)
        assert "did not pass its check (runtime): NameError: name 'rate'" in text
        assert "last working copy (revision 1) is still the one shown" in text
        assert "orbits.py" in text and "marimo_show_notebook again" in text
        state = await plugin.request("code-state", {"sessionId": "s1"})
        assert [item["revision"] for item in state["notebooks"]] == [1]
        assert len(plugin.copies()) == 1

    run(backend, tmp_path, scenario)


def test_a_first_notebook_that_fails_leaves_nothing_behind(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        plugin.servers.by_folder[plugin.project.resolve()] = server = FakeServer(
            PROJECT_LAUNCH
        )
        server.answers.append(
            {"ok": False, "stage": "syntax", "error": "invalid syntax"}
        )
        with pytest.raises(ToolFailed, match="Nothing is shown yet"):
            await plugin.show("orbits.py")
        assert plugin.copies() == []
        assert "code-notebook-new" not in plugin.topics()

    run(backend, tmp_path, scenario)


def test_a_missing_package_is_named_and_the_agent_told_where_to_install_it(
    backend: ModuleType, tmp_path: Path
):
    error = "ModuleNotFoundError: No module named 'pandas.core'"

    async def project(plugin: Plugin):
        plugin.write()
        plugin.servers.by_folder[plugin.project.resolve()] = server = FakeServer(
            PROJECT_LAUNCH
        )
        server.answers.append({"ok": False, "stage": "runtime", "error": error})
        with pytest.raises(ToolFailed) as failed:
            await plugin.show("orbits.py")
        assert "`pandas` is not installed in the project's environment" in str(
            failed.value
        )
        assert "uv add pandas" in str(failed.value)

    async def own(plugin: Plugin):
        plugin.write()
        plugin.servers.by_folder[plugin.project.resolve()] = server = FakeServer(
            PLUGIN_LAUNCH
        )
        server.answers.append({"ok": False, "stage": "runtime", "error": error})
        with pytest.raises(ToolFailed) as failed:
            await plugin.show("orbits.py")
        assert "`pandas` is not available" in str(failed.value)
        assert "approved packages" in str(failed.value)

    run(backend, tmp_path / "a", project)
    run(backend, tmp_path / "b", own, launch=PLUGIN_LAUNCH)


def test_layout_findings_and_notes_come_back_as_warnings_with_the_result(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        plugin.servers.by_folder[plugin.project.resolve()] = server = FakeServer(
            PROJECT_LAUNCH
        )
        server.answers.append(
            {"ok": True, "warnings": ["Authoring rule [single-job]: use one job"]}
        )
        text = await plugin.show("orbits.py")
        assert "Notes (consider fixing):\n- Authoring rule [single-job]" in text
        [record] = (await plugin.request("code-state", {"sessionId": "s1"}))[
            "notebooks"
        ]
        assert record["warnings"] == ["Authoring rule [single-job]: use one job"]

    run(backend, tmp_path, scenario)


def test_the_plugins_own_environment_is_named_in_the_result(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        text = await plugin.show("orbits.py")
        assert "Running in Marimo Visualizer's own environment." in text

    run(backend, tmp_path, scenario, launch=PLUGIN_LAUNCH)


def test_a_server_that_cannot_start_tells_the_agent(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        plugin.servers.unreachable = True
        with pytest.raises(ToolFailed, match="failed to start"):
            await plugin.show("orbits.py")
        assert plugin.copies() == []

    run(backend, tmp_path, scenario)


def test_a_session_keeps_at_most_fifty_notebooks_but_may_update_them(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        for number in range(50):
            plugin.write(f"n{number}.py")
            await plugin.show(f"n{number}.py", f"N{number}")
        plugin.write("extra.py")
        with pytest.raises(ToolFailed, match="already has 50 notebooks"):
            await plugin.show("extra.py", "Extra")
        await plugin.show("n0.py", "N0 again")
        plugin.session = "s2"
        await plugin.show("extra.py", "Extra")

    run(backend, tmp_path, scenario)


def test_reload_rereads_the_project_file_and_shows_the_new_revision(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        [record] = (await plugin.request("code-state", {"sessionId": "s1"}))[
            "notebooks"
        ]
        plugin.write(code=NOTEBOOK + "# edited by the learner\n")
        result = await plugin.request(
            "code-reload", {"sessionId": "s1", "id": record["id"]}
        )
        assert result["ok"] and result["notebook"]["revision"] == 2
        assert result["url"].startswith("http://127.0.0.2:1/n/")
        [copy] = plugin.copies()
        assert (
            (plugin.context.data_directory / "code-notebooks" / copy)
            .read_text()
            .endswith("# edited by the learner\n")
        )
        assert plugin.topics().count("code-notebook-new") == 1

    run(backend, tmp_path, scenario)


def test_a_failed_reload_keeps_the_last_good_version_and_shows_the_error(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        [record] = (await plugin.request("code-state", {"sessionId": "s1"}))[
            "notebooks"
        ]
        plugin.server.answers.append(
            {
                "ok": False,
                "stage": "runtime",
                "error": "ZeroDivisionError: division by zero",
            }
        )
        plugin.write(code=NOTEBOOK + "# broken\n")
        result = await plugin.request(
            "code-reload", {"sessionId": "s1", "id": record["id"]}
        )
        assert result["ok"] is False
        assert "ZeroDivisionError" in result["error"]
        [shown] = (await plugin.request("code-state", {"sessionId": "s1"}))["notebooks"]
        assert shown["revision"] == 1 and "ZeroDivisionError" in shown["error"]
        [copy] = plugin.copies()
        assert (
            plugin.context.data_directory / "code-notebooks" / copy
        ).read_text() == NOTEBOOK
        assert plugin.topics()[-1] == "code-notebooks-changed"

        fixed = await plugin.request(
            "code-reload", {"sessionId": "s1", "id": record["id"]}
        )
        assert fixed["ok"] and fixed["notebook"]["error"] is None

    run(backend, tmp_path, scenario)


def test_reload_of_a_file_that_was_deleted_or_moved_outside_reports_it(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        path = plugin.write()
        await plugin.show("orbits.py")
        [record] = (await plugin.request("code-state", {"sessionId": "s1"}))[
            "notebooks"
        ]
        path.unlink()
        result = await plugin.request(
            "code-reload", {"sessionId": "s1", "id": record["id"]}
        )
        assert (
            result["ok"] is False
            and "not a Python file in the project" in result["error"]
        )
        outside = tmp_path / "outside.py"
        outside.write_text(NOTEBOOK)
        path.symlink_to(outside)
        result = await plugin.request(
            "code-reload", {"sessionId": "s1", "id": record["id"]}
        )
        assert (
            result["ok"] is False and "not inside the project folder" in result["error"]
        )
        assert len(plugin.copies()) == 1

    run(backend, tmp_path, scenario)


def test_open_serves_the_saved_copy_even_after_the_server_restarted(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        [record] = (await plugin.request("code-state", {"sessionId": "s1"}))[
            "notebooks"
        ]
        plugin.servers.by_folder.clear()
        opened = await plugin.request(
            "code-open", {"sessionId": "s1", "id": record["id"]}
        )
        assert opened["url"].startswith("http://127.0.0.2:1/n/")
        assert opened["environment"] == "project"
        assert plugin.server.published[record["id"]].name == f"{record['id']}-v1.py"
        with pytest.raises(ValueError, match="no longer exists"):
            await plugin.request("code-open", {"sessionId": "s2", "id": record["id"]})

    run(backend, tmp_path, scenario)


def test_a_deleted_session_loses_its_notebooks_copies_and_links(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        plugin.session = "s2"
        plugin.write("other.py")
        await plugin.show("other.py", "Other")
        assert len(plugin.copies()) == 2
        for observer in plugin.context.observers["session-deleted"]:
            finished = observer("s1")
            assert finished is not None
            await finished
        assert len(plugin.copies()) == 1
        assert (await plugin.request("code-state", {"sessionId": "s1"}))[
            "notebooks"
        ] == []
        assert (
            len((await plugin.request("code-state", {"sessionId": "s2"}))["notebooks"])
            == 1
        )
        assert len(plugin.server.unpublished) == 1

    run(backend, tmp_path, scenario)


def test_a_session_deleted_while_the_plugin_was_off_loses_its_notebooks_on_activation(
    backend: ModuleType, tmp_path: Path
):
    async def first(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        plugin.session = "s2"
        await plugin.show("orbits.py", "Other session")
        assert len(plugin.copies()) == 2

    async def second(plugin: Plugin):
        assert plugin.copies() == [plugin.copies()[0]]
        assert (await plugin.request("code-state", {"sessionId": "s1"}))[
            "notebooks"
        ] == []
        assert (
            len((await plugin.request("code-state", {"sessionId": "s2"}))["notebooks"])
            == 1
        )

    run(backend, tmp_path, first)
    run(backend, tmp_path, second, sessions={"s2"})


def test_a_copy_left_by_an_unfinished_write_is_swept_on_activation(
    backend: ModuleType, tmp_path: Path
):
    async def first(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        (plugin.context.data_directory / "code-notebooks" / "stray-v1.py").write_text(
            "x"
        )

    async def second(plugin: Plugin):
        assert len(plugin.copies()) == 1 and "stray-v1.py" not in plugin.copies()

    run(backend, tmp_path, first)
    run(backend, tmp_path, second)


def test_lessons_keep_their_own_tools_and_the_code_tool_never_reaches_them(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        lesson = [
            item
            for item in plugin.context.contributions
            if item.create_tools and item.agents == ("teacher", "practice")
        ]
        [item] = lesson
        assert item.create_tools is not None
        tools = item.create_tools(PluginTurnContext("chat", "teacher"))
        names = [tool.name for tool in tools if isinstance(tool, Tool)]
        assert "marimo_show_notebook" not in names and "marimo_visualize" in names

    run(backend, tmp_path, scenario)


async def until(condition: Callable[[], bool], seconds: float = 5) -> None:
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.01)


async def delete_session(plugin: Plugin, session_id: str) -> None:
    for observer in plugin.context.observers["session-deleted"]:
        finished = observer(session_id)
        assert finished is not None
        await finished


def test_a_session_deleted_during_its_check_saves_no_notebook(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        plugin.session = "s2"
        plugin.server.hold_check = asyncio.Event()
        checking = asyncio.create_task(plugin.show("orbits.py", "Late"))
        await until(lambda: bool(plugin.server.validated[1:]))
        await delete_session(plugin, "s2")
        plugin.server.hold_check.set()
        with pytest.raises(ToolFailed, match="session was deleted"):
            await checking
        assert (await plugin.request("code-state", {"sessionId": "s2"}))[
            "notebooks"
        ] == []
        assert len(plugin.copies()) == 1

    run(backend, tmp_path, scenario)


def test_a_session_deleted_during_a_reload_saves_nothing_and_the_reload_says_so(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        [record] = (await plugin.request("code-state", {"sessionId": "s1"}))[
            "notebooks"
        ]
        plugin.server.hold_check = asyncio.Event()
        reloading = asyncio.create_task(
            plugin.request("code-reload", {"sessionId": "s1", "id": record["id"]})
        )
        await until(lambda: len(plugin.server.validated) == 2)
        await delete_session(plugin, "s1")
        plugin.server.hold_check.set()
        with pytest.raises(ValueError, match="no longer exists"):
            await reloading
        assert plugin.copies() == []
        assert plugin.server.published == {}

    run(backend, tmp_path, scenario)


def test_a_session_deleted_while_its_notebook_is_being_served_waits_and_then_unserves_it(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        plugin.server.hold_publish = asyncio.Event()
        showing = asyncio.create_task(plugin.show("orbits.py", "Again"))
        await until(lambda: plugin.server.validated[1:] != [])
        await asyncio.sleep(0.05)
        deleting = asyncio.create_task(delete_session(plugin, "s1"))
        await asyncio.sleep(0.1)
        assert not deleting.done()
        plugin.server.hold_publish.set()
        await showing
        await deleting
        assert plugin.copies() == []
        assert plugin.server.published == {}
        assert len(plugin.server.unpublished) == 1

    run(backend, tmp_path, scenario)


def test_a_failed_publish_keeps_the_previous_copy_and_a_first_one_leaves_nothing(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        plugin.write("first.py")
        await plugin.show("orbits.py")
        [before] = plugin.copies()
        plugin.server.failing_publishes = 2
        plugin.write(code=NOTEBOOK + "# second\n")
        with pytest.raises(ToolFailed, match="did not answer"):
            await plugin.show("orbits.py")
        assert plugin.copies() == [before]
        [record] = (await plugin.request("code-state", {"sessionId": "s1"}))[
            "notebooks"
        ]
        assert record["revision"] == 1
        with pytest.raises(ToolFailed):
            await plugin.show("first.py", "First")
        plugin.server.failing_publishes = 0
        assert plugin.copies() == [before]

    run(backend, tmp_path, scenario)


def test_a_failure_applies_to_the_current_record_and_never_to_a_deleted_one(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        [old] = (await plugin.request("code-state", {"sessionId": "s1"}))["notebooks"]
        plugin.write(code=NOTEBOOK + "# two\n")
        await plugin.show("orbits.py")
        notebooks = plugin.context.data_directory
        store = importlib.import_module(f"{backend.__name__}.code_store")
        records = store.CodeNotebooks(
            importlib.import_module(f"{backend.__name__}.store").Store(notebooks),
            notebooks,
        )
        failed = records.fail("s1", old["id"], "It broke.")
        assert failed is not None
        assert (failed.revision, failed.file) == (2, f"{old['id']}-v2.py")
        assert records.copy_path(failed).is_file()
        assert records.fail("s2", old["id"], "Other session") is None
        assert records.fail("s1", "missing", "No such notebook") is None

    run(backend, tmp_path, scenario)


def test_the_state_says_whether_the_projects_server_is_running(
    backend: ModuleType, tmp_path: Path
):
    async def scenario(plugin: Plugin):
        plugin.write()
        await plugin.show("orbits.py")
        [record] = (await plugin.request("code-state", {"sessionId": "s1"}))[
            "notebooks"
        ]
        assert (await plugin.request("code-state", {"sessionId": "s1"}))["serving"]
        plugin.servers.by_folder.clear()
        assert not (await plugin.request("code-state", {"sessionId": "s1"}))["serving"]
        await plugin.request("code-open", {"sessionId": "s1", "id": record["id"]})
        assert (await plugin.request("code-state", {"sessionId": "s1"}))["serving"]

    run(backend, tmp_path, scenario)
