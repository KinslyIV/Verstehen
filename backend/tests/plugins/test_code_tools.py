import asyncio
import json
import shutil
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed

from backend.tests.terminal.test_code_agent_routes import (
    BASE_URL,
    DESKTOP_TOKEN,
    MCP_HEADERS,
    MCP_TOOLS,
    Backend,
    open_pane,
    pane_headers,
    rpc,
    rpc_result,
)
from verstehen.app import create_app
from verstehen.config import TOKEN_COOKIE, Settings
from verstehen.plugins.code_tools import CWD_DESCRIPTION, admit_code_plugin
from verstehen.plugins.context import AgentContribution, PluginContext
from verstehen.plugins.reserved import CODE_TOOL_NAMES
from verstehen.plugins.service import PluginInfo, PluginService
from verstehen.store.plugins import PluginsStore

FIXTURES = Path(__file__).parent.parent / "fixtures" / "plugins"
COOKIE = {"Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"}
ALL = ("code-clash", "code-tools", "code-twin")


@contextmanager
def start(tmp_path: Path, *names: str) -> Iterator[Backend]:
    data = tmp_path / "data"
    (data / "plugins").mkdir(parents=True)
    for name in names:
        shutil.copytree(FIXTURES / name, data / "plugins" / name)
        PluginsStore(data).set_enabled(name, True)
    app = create_app(Settings(data, desktop=True, plugins=True, token=DESKTOP_TOKEN))
    with TestClient(app, base_url=BASE_URL) as http:
        backend = Backend(app, http)
        wait_for(lambda: all(status(backend, name) == "active" for name in names))
        yield backend


def wait_for(condition: Callable[[], bool], seconds: float = 10) -> None:
    deadline = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.02)


def plugin_info(client: Backend, name: str) -> dict[str, Any]:
    plugins = client.get("/api/plugins", headers=COOKIE).json()["plugins"]
    return next(plugin for plugin in plugins if plugin["id"] == name)


def status(client: Backend, name: str) -> str:
    return plugin_info(client, name)["status"]


def set_enabled(client: Backend, name: str, enabled: bool) -> None:
    response = client.http.put(
        f"/api/plugins/{name}/enabled", json={"enabled": enabled}, headers=COOKIE
    )
    assert response.status_code == 200
    wait_for(lambda: status(client, name) == ("active" if enabled else "disabled"))


@pytest.fixture
def backend(tmp_path: Path) -> Iterator[Backend]:
    with start(tmp_path, "code-tools") as running:
        yield running


@pytest.fixture
def crowded(tmp_path: Path) -> Iterator[Backend]:
    with start(tmp_path, *ALL) as running:
        yield running


def listed(client: Backend, *, external: bool) -> dict[str, dict[str, Any]]:
    response = client.post(
        "/api/code/external/mcp" if external else "/api/code/mcp",
        content=rpc("tools/list"),
        headers={**MCP_HEADERS, **(COOKIE if external else pane_headers())},
    )
    assert response.status_code == 200
    tools = (
        response.json()["result"]["tools"]
        if external
        else rpc_result(response)["tools"]
    )
    return {tool["name"]: tool for tool in tools}


def call(
    client: Backend,
    name: str,
    arguments: dict[str, Any] | None = None,
    *,
    external: bool = False,
    folder: Path | None = None,
) -> dict[str, Any]:
    working = {} if folder is None else {"X-Verstehen-Cwd": str(folder)}
    response = client.post(
        "/api/code/external/mcp" if external else "/api/code/mcp",
        content=rpc("tools/call", {"name": name, "arguments": arguments or {}}),
        headers={**MCP_HEADERS, **(COOKIE if external else pane_headers()), **working},
    )
    assert response.status_code == 200
    return response.json()["result"] if external else rpc_result(response)


def text(result: dict[str, Any]) -> str:
    return result["content"][0]["text"]


def code_sessions(client: Backend) -> list[dict[str, Any]]:
    sessions = client.get("/api/sessions", headers=COOKIE).json()["sessions"]
    return [session for session in sessions if session["kind"] == "code"]


def events(tmp_path: Path) -> list[str]:
    path = tmp_path / "data" / "plugins" / "code-tools" / "data" / "events.txt"
    return path.read_text().splitlines() if path.exists() else []


def test_a_code_plugins_tool_is_offered_by_both_endpoints_while_it_is_enabled(
    backend: Backend, tmp_path: Path
):
    open_pane(backend, tmp_path)
    for external in (False, True):
        tools = listed(backend, external=external)
        assert {"where_am_i", "echo"} <= set(tools)
        assert MCP_TOOLS <= set(tools) or external
        echo = tools["echo"]
        assert set(echo["inputSchema"]["properties"]) == {"word", "times", "cwd"}
        assert (
            echo["inputSchema"]["properties"]["cwd"]["description"] == CWD_DESCRIPTION
        )
        assert echo["inputSchema"]["required"] == ["word"]
        assert echo["description"] == "Repeat a word."


def test_a_tool_appears_and_disappears_with_its_plugin_without_a_restart(
    backend: Backend, tmp_path: Path
):
    open_pane(backend, tmp_path)
    set_enabled(backend, "code-tools", False)
    assert "echo" not in listed(backend, external=False)
    assert "echo" not in listed(backend, external=True)
    set_enabled(backend, "code-tools", True)
    assert "echo" in listed(backend, external=False)
    assert "echo" in listed(backend, external=True)


def test_a_call_to_a_disabled_plugins_tool_is_a_clear_error(
    backend: Backend, tmp_path: Path
):
    open_pane(backend, tmp_path)
    assert text(call(backend, "echo", {"word": "hi", "times": 2})) == "hi hi"
    set_enabled(backend, "code-tools", False)
    for external in (False, True):
        result = call(backend, "echo", {"word": "hi"}, external=external)
        assert result["isError"]
        assert "disabled in Settings → Plugins" in text(result)


def test_listing_the_tools_never_creates_a_session(backend: Backend, tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    for _ in range(2):
        response = backend.post(
            "/api/code/external/mcp",
            content=rpc("tools/list"),
            headers={**MCP_HEADERS, **COOKIE, "X-Verstehen-Cwd": str(project)},
        )
        assert "where_am_i" in {
            tool["name"] for tool in response.json()["result"]["tools"]
        }
    assert code_sessions(backend) == []


def test_an_embedded_tool_call_learns_its_own_session_and_project_folder(
    backend: Backend, tmp_path: Path
):
    session_id, _ = open_pane(backend, tmp_path)
    result = call(backend, "where_am_i", {"cwd": str(tmp_path / "elsewhere")})
    assert text(result) == f"{session_id} {tmp_path / 'project'}"


def test_an_external_tool_call_is_placed_by_cwd_or_the_bridge_folder_like_show_demo(
    backend: Backend, tmp_path: Path
):
    project = tmp_path / "external"
    (project / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(project)], check=True)

    by_argument = call(
        backend, "where_am_i", {"cwd": str(project / "src")}, external=True
    )
    by_bridge = call(backend, "where_am_i", external=True, folder=project)

    assert not by_argument["isError"], text(by_argument)
    (session,) = code_sessions(backend)
    assert text(by_bridge).split()[0] == session["id"]
    assert text(by_argument).split()[0] == session["id"]


def test_an_external_tool_call_without_a_usable_directory_is_refused_and_creates_nothing(
    backend: Backend, tmp_path: Path
):
    for cwd in (None, "relative/dir", str(tmp_path / "missing")):
        arguments = {} if cwd is None else {"cwd": cwd}
        result = call(backend, "where_am_i", arguments, external=True)
        assert result["isError"]
        assert "cwd" in text(result)
    assert code_sessions(backend) == []


def test_a_tool_asking_for_the_session_outside_a_code_call_is_refused(
    backend: Backend,
):
    response = backend.post(
        "/api/plugins/code-tools/call/outside_a_tool", json=None, headers=COOKIE
    )
    assert response.status_code == 500
    assert (
        "only inside a tool registered for the code agent" in response.json()["error"]
    )


def test_a_synchronous_tool_gets_its_arguments_checked(
    backend: Backend, tmp_path: Path
):
    open_pane(backend, tmp_path)
    result = call(backend, "echo", {"word": "hi", "times": "many"})
    assert result["isError"]
    assert "times" in text(result)


def test_a_tool_that_raises_tells_the_agent_and_marks_the_plugin(
    backend: Backend, tmp_path: Path
):
    open_pane(backend, tmp_path)
    result = call(backend, "explode")
    assert result["isError"]
    assert text(result) == "Tool explode failed: boom"
    assert plugin_info(backend, "code-tools")["warnings"] == [
        "Tool explode failed: boom"
    ]
    listed(backend, external=False)
    assert plugin_info(backend, "code-tools")["warnings"] == []
    assert not call(backend, "echo", {"word": "ok"})["isError"]


def test_a_tool_named_like_a_core_code_tool_makes_its_whole_plugin_add_nothing(
    crowded: Backend, tmp_path: Path
):
    open_pane(crowded, tmp_path)
    tools = listed(crowded, external=False)
    assert "harmless" not in tools
    assert tools["show_demo"]["description"].startswith("Show the learner")
    assert plugin_info(crowded, "code-clash")["warnings"] == [
        "Added nothing to a code turn: tool name already in use: show_demo"
    ]
    external = call(crowded, "get_teaching_instructions", external=True)
    assert "Clash rule" not in text(external)


def test_two_plugins_with_one_tool_name_leave_it_to_the_first_by_id(
    crowded: Backend, tmp_path: Path
):
    open_pane(crowded, tmp_path)
    assert text(call(crowded, "echo", {"word": "a"})) == "a"
    assert plugin_info(crowded, "code-twin")["warnings"] == [
        "Added nothing to a code turn: tool name already in use: echo"
    ]
    assert plugin_info(crowded, "code-tools")["warnings"] == []


def test_the_core_code_tool_names_are_all_reserved_for_plugins(
    backend: Backend, tmp_path: Path
):
    open_pane(backend, tmp_path)
    own = {"echo", "where_am_i", "wait_forever", "explode", "start_late_task"}
    embedded = set(listed(backend, external=False)) - own
    external = set(listed(backend, external=True)) - own
    assert embedded | external == set(CODE_TOOL_NAMES)


def test_plugin_instructions_for_code_follow_the_composed_prompt_while_enabled(
    backend: Backend,
):
    composed = text(call(backend, "get_teaching_instructions", external=True))
    assert composed.endswith(
        "\n\n---\n\nPlugin rule: show notebooks beside the terminal."
    )
    set_enabled(backend, "code-tools", False)
    assert "Plugin rule" not in text(
        call(backend, "get_teaching_instructions", external=True)
    )


def test_a_launching_pane_reads_the_same_composed_instructions(backend: Backend):
    launcher = backend.app.state.terminal_service._code_agents
    composed = text(call(backend, "get_teaching_instructions", external=True))
    assert backend.run(launcher.compose_prompt) == composed


def test_plugin_tools_never_reach_the_chat_or_lesson_agents(
    backend: Backend, tmp_path: Path
):
    service: PluginService = backend.app.state.plugin_service

    async def lesson_toolsets() -> list[object | None]:
        return [
            await service.toolset_for(agent, "session")
            for agent in ("prober", "teacher", "practice", "chat")
        ]

    assert backend.run(lesson_toolsets) == [None, None, None, None]


def test_lesson_tools_never_reach_the_code_agents(tmp_path: Path):
    with start(tmp_path, "agent-hooks") as backend:
        open_pane(backend, tmp_path)
        names = set(listed(backend, external=False))
        assert "lookup" not in names and "explode" not in names
        assert plugin_info(backend, "agent-hooks")["warnings"] == []


def test_a_session_deleted_reaches_a_plugin_that_listens(
    backend: Backend, tmp_path: Path
):
    session_id, _ = open_pane(backend, tmp_path)
    response = backend.http.delete(
        f"/api/sessions/{session_id}?mode=preserve-graph", headers=COOKIE
    )
    assert response.status_code in (200, 204)
    wait_for(lambda: f"deleted {session_id}" in events(tmp_path))
    assert events(tmp_path).count(f"deleted {session_id}") == 1


def test_a_code_session_deleted_by_sync_reaches_the_plugin_too(
    backend: Backend, tmp_path: Path
):
    session_id, _ = open_pane(backend, tmp_path)
    backend.run(
        backend.app.state.session_service.release_deleted_code_sessions, {session_id}
    )
    wait_for(lambda: f"deleted {session_id}" in events(tmp_path))


def test_a_plugin_can_ask_which_sessions_still_exist(backend: Backend, tmp_path: Path):
    kept, _ = open_pane(backend, tmp_path)
    gone = backend.post(
        "/api/code/sessions", json={"folder": str(tmp_path)}, headers=COOKIE
    ).json()["id"]
    backend.http.delete(f"/api/sessions/{gone}?mode=preserve-graph", headers=COOKIE)
    response = backend.post(
        "/api/plugins/code-tools/call/survivors",
        json=[kept, gone, "never-was"],
        headers=COOKIE,
    )
    assert response.json() == [kept]


def test_a_deletion_made_while_the_plugin_is_disabled_shows_in_the_existing_sessions(
    backend: Backend, tmp_path: Path
):
    session_id, _ = open_pane(backend, tmp_path)
    set_enabled(backend, "code-tools", False)
    backend.http.delete(
        f"/api/sessions/{session_id}?mode=preserve-graph", headers=COOKIE
    )
    set_enabled(backend, "code-tools", True)
    assert f"deleted {session_id}" not in events(tmp_path)
    response = backend.post(
        "/api/plugins/code-tools/call/survivors", json=[session_id], headers=COOKIE
    )
    assert response.json() == []


def in_service(tmp_path: Path, *names: str) -> PluginService:
    for name in names:
        shutil.copytree(FIXTURES / name, tmp_path / "plugins" / name)
    return PluginService(
        PluginsStore(tmp_path),
        tmp_path / "plugins",
        "0.2.0",
        True,
        lambda: None,
        lambda plugin_id, topic, data: None,
    )


def test_disabling_a_plugin_cancels_its_code_tool_call_in_flight(tmp_path: Path):
    service = in_service(tmp_path, "code-tools")

    async def scenario() -> None:
        await service.discover()
        await service.set_enabled("code-tools", True)
        await service.settled()
        tools = {tool.name: tool for tool in await service.code_tools(frozenset())}
        running = asyncio.ensure_future(tools["wait_forever"].run({}))
        log = tmp_path / "plugins" / "code-tools" / "data" / "events.txt"
        while not log.exists() or "waiting" not in log.read_text():
            await asyncio.sleep(0.01)
        info = await service.set_enabled("code-tools", False)
        assert isinstance(info, PluginInfo)
        with pytest.raises(ToolFailed, match="Plugin code-tools is no longer running"):
            await running
        assert "interrupted" in log.read_text()
        assert await service.code_tools(frozenset()) == []
        await service.close()

    asyncio.run(scenario())


def test_a_code_toolset_is_refused_with_a_message_that_says_what_to_do(tmp_path: Path):
    context = PluginContext("p", tmp_path, tmp_path, lambda *args: None)
    from pydantic_ai.toolsets import FunctionToolset

    with pytest.raises(ValueError, match="register its tools with register_tools"):
        context.register_toolset(["code"], FunctionToolset([]))
    context.register_toolset(["teacher"], FunctionToolset([]))


def admit(*tools: Any, taken: set[str] | None = None) -> tuple[Any, list[list[str]]]:
    context = PluginContext("p", Path("."), Path("."), lambda *args: None)
    context.register_tools(["code"], lambda turn: tools)
    reports: list[list[str]] = []
    admitted = admit_code_plugin(
        "p",
        context,
        context.contributions,
        taken if taken is not None else set(),
        lambda plugin_id, warnings: reports.append(warnings),
    )
    return admitted, reports


def test_a_plugin_whose_tool_cannot_be_described_is_refused_and_core_tools_still_list(
    tmp_path: Path,
):
    with start(tmp_path, "code-broken") as backend:
        open_pane(backend, tmp_path)
        tools = listed(backend, external=False)
        assert MCP_TOOLS <= set(tools) and "numbered" not in tools
        assert "numbered" not in listed(backend, external=True)
        assert (
            "Added nothing to a code turn"
            in plugin_info(backend, "code-broken")["warnings"][0]
        )
        assert not call(backend, "list_sessions_and_folders").get("isError")


def test_a_tool_that_needs_approval_or_validates_arguments_is_refused():
    def tool(x: int) -> str:
        return "ok"

    for refused in (
        Tool(tool, requires_approval=True),
        Tool(tool, args_validator=lambda ctx, x: None),
    ):
        admitted, reports = admit(refused)
        assert admitted is None
        assert "needs approval, an args validator" in reports[-1][0]


def test_a_task_started_by_a_tool_cannot_use_the_call_after_it_returned(
    backend: Backend, tmp_path: Path
):
    open_pane(backend, tmp_path)
    assert text(call(backend, "start_late_task")) == "started"
    wait_for(lambda: any(line.startswith("late call") for line in events(tmp_path)))
    assert "late call refused" in events(tmp_path)
    assert "late call resolved" not in events(tmp_path)


def test_a_code_tool_with_its_own_cwd_parameter_is_refused(tmp_path: Path):
    def mine(cwd: str) -> str:
        """Has a `cwd` of its own."""
        return cwd

    admitted, reports = admit(mine)
    assert admitted is None
    assert "has its own `cwd`" in reports[-1][0]


def test_a_code_tool_that_wants_a_run_context_is_refused():
    from pydantic_ai import RunContext

    def mine(ctx: RunContext[None]) -> str:
        """Wants a run context."""
        return "x"

    admitted, reports = admit(mine)
    assert admitted is None
    assert "run context" in reports[-1][0]


def test_a_code_tool_that_returns_a_structure_gives_the_agent_json():
    def table() -> dict[str, int]:
        """Return numbers."""
        return {"a": 1}

    admitted, _ = admit(Tool(table))
    assert admitted is not None
    assert asyncio.run(admitted.tools[0].run({})) == '{"a":1}'


def test_a_failing_factory_adds_nothing_and_says_why():
    context = PluginContext("p", Path("."), Path("."), lambda *args: None)

    def broken(turn: Any) -> list[Any]:
        raise RuntimeError("no tools today")

    context.register_tools(["code"], broken)
    reports: list[list[str]] = []
    admitted = admit_code_plugin(
        "p",
        context,
        context.contributions,
        set(),
        lambda plugin_id, warnings: reports.append(warnings),
    )
    assert admitted is None
    assert reports == [["Added nothing to a code turn: no tools today"]]


def test_the_instructions_of_a_plugin_without_tools_still_reach_the_code_prompt():
    context = PluginContext("p", Path("."), Path("."), lambda *args: None)
    context.register_instructions(["code"], lambda: "Current rule.")
    admitted = admit_code_plugin(
        "p",
        context,
        [AgentContribution(("code",), "Fixed rule.")],
        set(),
        lambda *a: None,
    )
    assert admitted is not None and admitted.instructions == ["Fixed rule."]
    assert json.dumps(admitted.tools) == "[]"


def test_a_plugin_page_in_an_outside_browser_keeps_the_backend_from_idling(
    backend: Backend,
):
    touched: list[int] = []
    backend.app.state.touch_activity = lambda: touched.append(1)
    for _ in range(2):
        assert (
            backend.post(
                "/api/plugins/code-tools/call/keep", json=None, headers=COOKIE
            ).status_code
            == 200
        )
    assert touched == [1, 1]


def test_keeping_alive_after_the_plugin_stopped_does_nothing(tmp_path: Path):
    touched: list[int] = []
    context = PluginContext(
        "p",
        tmp_path,
        tmp_path,
        lambda *args: None,
        touch_activity=lambda: touched.append(1),
    )
    context.keep_alive()
    asyncio.run(context.close())
    context.keep_alive()
    assert touched == [1]


def test_a_plugin_can_ask_whether_a_window_is_open(tmp_path: Path):
    windows = [0]
    plain = PluginContext("p", tmp_path, tmp_path, lambda *args: None)
    counted = PluginContext(
        "p", tmp_path, tmp_path, lambda *args: None, window_count=lambda: windows[0]
    )
    assert not plain.window_open() and not counted.window_open()
    windows[0] = 2
    assert counted.window_open()


def test_a_tool_can_tell_the_window_which_session_an_item_arrived_in(tmp_path: Path):
    with start(tmp_path, "code-notebook") as backend:
        session_id, _ = open_pane(backend, tmp_path)
        inbox: asyncio.Queue[Any] = asyncio.Queue()
        backend.app.state.notifications.subscribers.add(inbox)
        result = call(backend, "open_notebook", {"title": "Orbits"})
        assert not result.get("isError")
        message = inbox.get_nowait()
        assert (message.type, message.plugin_id, message.topic) == (
            "plugin-message",
            "code-notebook",
            "notebook",
        )
        assert message.data == {"sessionId": session_id, "title": "Orbits"}
