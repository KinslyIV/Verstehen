import asyncio
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from pydantic_ai import Agent
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from verstehen.plugins.context import PluginContext, PluginTurnContext
from verstehen.plugins.core import CORE_PLUGINS
from verstehen.plugins.loader import forget_backend, load_backend
from verstehen.plugins.manifest import PluginManifest

DIST = CORE_PLUGINS["marimo-visualizer"] / "dist"
TOOLS = [
    "marimo_visualize",
    "marimo_update_visualizer",
    "marimo_read_visualizer",
    "marimo_widget_help",
    "marimo_install_package",
]
LESSON = {"title": "Waves", "summary": "Move a source", "code": "x = 1\ny = 2"}


class FakeRuntime:
    """Accepts any source; "boom" fails validation and "hang" never finishes it."""

    safe_to_release = True

    def __init__(self):
        self.status: dict[str, Any] = {"phase": "idle", "installedPackages": ["numpy"]}
        self.suspended = 0
        self.cancelled = 0
        self.validating = asyncio.Event()
        self.ended: list[str] = []

    async def normalize(self, code: str, settings: dict[str, Any]) -> str:
        return code

    async def validate(self, code: str, settings: dict[str, Any]) -> dict[str, Any]:
        if "hang" in code:
            self.validating.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                self.cancelled += 1
                raise
        if "boom" in code:
            error = "TypeError: ChartPuck() got an unexpected keyword"
            return {"ok": False, "stage": "runtime", "error": error, "warnings": []}
        return {"ok": True, "warnings": ["Label the axis"], "sliders": 1}

    async def install_packages(
        self, packages: list[str], settings: dict[str, Any]
    ) -> dict[str, Any]:
        self.status["installedPackages"] += packages
        return dict(self.status)

    async def end_session(self, session: str) -> None:
        self.ended.append(session)

    async def update_settings(self, settings: dict[str, Any]) -> None:
        pass

    async def suspend(self) -> None:
        self.suspended += 1

    async def close(self) -> None:
        pass


@dataclass
class Plugin:
    context: PluginContext
    runtime: FakeRuntime
    events: list[tuple[str, Any]]

    async def request(self, operation: str, value: Any = None) -> Any:
        call = {"op": operation, "input": value}
        return await self.context.exposed["request"].function(call)

    async def trust(self, trusted: bool) -> None:
        patch = {"trustLocalPython": trusted}
        await self.request("update-settings", {"patch": patch})

    def tools(self, chat: str = "chat") -> list[Any]:
        create = next(
            item.create_tools
            for item in self.context.contributions
            if item.create_tools
        )
        return list(create(PluginTurnContext(chat, "teacher")))

    async def run(self, name: str, chat: str = "chat", **args: Any) -> Any:
        tool = next(tool for tool in self.tools(chat) if tool.name == name)
        return await tool.function(**args)

    def instructions(self) -> str:
        text = next(
            item.instructions
            for item in self.context.contributions
            if item.instructions
        )
        assert callable(text)
        return text()


@pytest.fixture
def backend() -> Iterator[ModuleType]:
    manifest = PluginManifest.model_validate_json((DIST / "manifest.json").read_text())
    yield load_backend(manifest, DIST)
    forget_backend(manifest.id)


@asynccontextmanager
async def _activated(
    backend: ModuleType, data: Path, *, trusted: bool = True
) -> AsyncIterator[Plugin]:
    events: list[tuple[str, Any]] = []
    context = PluginContext(
        "marimo-visualizer",
        DIST,
        data,
        lambda plugin_id, topic, value: events.append((topic, value)),
        asyncio.get_running_loop(),
    )
    runtime = FakeRuntime()
    setattr(backend, "Runtime", lambda data_directory, emit: runtime)
    await backend.activate(context)
    plugin = Plugin(context, runtime, events)
    try:
        if trusted:
            await plugin.trust(True)
        yield plugin
    finally:
        await context.close()


def test_a_lesson_is_created_edited_and_read_only_in_its_own_chat(
    backend: ModuleType, tmp_path: Path
):
    async def scenario():
        async with _activated(backend, tmp_path) as plugin:
            created = await plugin.run("marimo_visualize", **LESSON)
            details = created.metadata
            key = details["visualizerId"]
            assert details["revision"] == 1
            assert details["sessionId"] == "chat"
            assert details["routeSlug"] == f"waves-{key}-v1"
            assert "1 slider moved end to end" in created.return_value
            assert "It is on screen now" in created.return_value
            assert "- Label the axis" in created.return_value

            updated = await plugin.run(
                "marimo_update_visualizer",
                visualizerId=key,
                expectedRevision=1,
                edit={"before": "y = 2", "after": "y = 3"},
            )
            assert updated.metadata["revision"] == 2
            assert updated.return_value.startswith("Updated “Waves”")

            read = await plugin.run(
                "marimo_read_visualizer", visualizerId=key, startLine=2
            )
            assert read.return_value.endswith("\ny = 3")
            assert read.metadata["totalLines"] == 2
            old = await plugin.run(
                "marimo_read_visualizer", visualizerId=key, revision=1
            )
            assert old.return_value.endswith("\nx = 1\ny = 2")

            with pytest.raises(ToolFailed, match="Stale revision"):
                await plugin.run(
                    "marimo_update_visualizer",
                    visualizerId=key,
                    expectedRevision=1,
                    code="z = 1",
                )
            with pytest.raises(ToolFailed, match="not found in this chat"):
                await plugin.run(
                    "marimo_read_visualizer", chat="other", visualizerId=key
                )
            topics = [topic for topic, _ in plugin.events]
            assert topics[-2:] == ["visualizer-created", "visualizer-updated"]
            state = await plugin.request("get-state")
            assert [item["revision"] for item in state["visualizers"]] == [2]
            source = await plugin.request("get-source", {"id": key})
            assert source["code"] == "x = 1\ny = 3"

    asyncio.run(scenario())


def test_a_failed_lesson_is_kept_as_a_draft_that_one_edit_fixes(
    backend: ModuleType, tmp_path: Path
):
    async def scenario():
        async with _activated(backend, tmp_path) as plugin:
            broken = LESSON | {"code": "puck = ChartPuck(boom=1)"}
            failed = await plugin.run("marimo_visualize", **broken)
            assert failed.metadata == {
                "stage": "runtime",
                "error": "TypeError: ChartPuck() got an unexpected keyword",
            }
            assert 'visualizerId "draft"' in failed.return_value
            assert "ChartPuck.from_callback" in failed.return_value
            assert (await plugin.request("get-state"))["visualizers"] == []

            with pytest.raises(ToolFailed, match="no failed draft"):
                await plugin.run(
                    "marimo_update_visualizer", chat="other", visualizerId="draft"
                )
            fixed = await plugin.run(
                "marimo_update_visualizer",
                visualizerId="draft",
                edit={"before": "boom=1", "after": "x=1"},
            )
            assert (fixed.metadata["title"], fixed.metadata["revision"]) == ("Waves", 1)
            with pytest.raises(ToolFailed, match="no failed draft"):
                await plugin.run("marimo_update_visualizer", visualizerId="draft")

    asyncio.run(scenario())


def test_nothing_runs_until_local_python_is_trusted(
    backend: ModuleType, tmp_path: Path
):
    async def scenario():
        async with _activated(backend, tmp_path, trusted=False) as plugin:
            assert plugin.instructions().startswith("Local Python execution is off.")
            with pytest.raises(ToolFailed, match="Local Python is off"):
                await plugin.run("marimo_visualize", **LESSON)
            with pytest.raises(ToolFailed, match="Local Python is off"):
                await plugin.run("marimo_install_package", packages=["numpy"])
            for operation in ("ensure-ready", "restart"):
                with pytest.raises(ValueError, match="Local Python is off"):
                    await plugin.request(operation)

            await plugin.trust(True)
            assert "ALWAYS call `marimo_visualize`" in plugin.instructions()
            assert len(plugin.instructions()) <= 2500
            await plugin.request(
                "update-settings", {"patch": {"preferOverDemo": False}}
            )
            assert plugin.instructions().startswith("Prefer marimo_visualize")

    asyncio.run(scenario())


def test_ending_a_notebook_session_takes_a_plain_session_id_and_reaches_the_runtime(
    backend: ModuleType, tmp_path: Path
):
    async def scenario():
        async with _activated(backend, tmp_path) as plugin:
            with pytest.raises(ValueError, match="Invalid session ID"):
                await plugin.request("end-session", {"session": "../x"})
            await plugin.request("end-session", {"session": "s_abc"})
            assert plugin.runtime.ended == ["s_abc"]

    asyncio.run(scenario())


def test_revoking_trust_cancels_the_running_validation_and_stops_python(
    backend: ModuleType, tmp_path: Path
):
    async def scenario():
        async with _activated(backend, tmp_path) as plugin:
            running = asyncio.create_task(
                plugin.run("marimo_visualize", **LESSON | {"code": "hang"})
            )
            await plugin.runtime.validating.wait()

            await plugin.trust(False)

            with pytest.raises(ToolFailed, match="Local Python is off"):
                await running
            assert plugin.runtime.cancelled == 1
            assert plugin.runtime.suspended == 1
            assert plugin.events[-1][0] == "settings-changed"

    asyncio.run(scenario())


def test_only_approved_packages_are_installed(backend: ModuleType, tmp_path: Path):
    async def scenario():
        async with _activated(backend, tmp_path) as plugin:
            with pytest.raises(ToolFailed, match="Package not approved"):
                await plugin.run("marimo_install_package", packages=["sympy"])
            with pytest.raises(ValueError, match="Package not approved"):
                await plugin.request("install-packages", {"packages": ["sympy"]})

            patch = {"allowedExtraPackages": ["sympy"]}
            await plugin.request("update-settings", {"patch": patch})
            installed = await plugin.run("marimo_install_package", packages=["SymPy"])

            assert installed.return_value == "Active packages: numpy, sympy"

    asyncio.run(scenario())


def test_library_maintenance_waits_until_local_python_is_off(
    backend: ModuleType, tmp_path: Path
):
    async def scenario():
        async with _activated(backend, tmp_path) as plugin:
            created = await plugin.run("marimo_visualize", **LESSON)
            head = {"id": created.metadata["visualizerId"], "expectedRevision": 1}
            with pytest.raises(ValueError, match="Turn off local Python"):
                await plugin.request("delete-visualizer", head)

            await plugin.trust(False)

            assert await plugin.request("prune-revisions") == {
                "removed": 0,
                "retained": 1,
                "errors": 0,
            }
            deleted = await plugin.request("delete-visualizer", head)
            assert deleted == {"id": head["id"], "errors": 0}
            assert plugin.events[-1] == ("visualizer-deleted", {"id": head["id"]})

    asyncio.run(scenario())


def test_teacher_and_practice_call_the_tools_and_their_cards_get_the_details(
    backend: ModuleType, tmp_path: Path
):
    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        assert [tool.name for tool in info.function_tools] == TOOLS
        visualize = info.function_tools[0].parameters_json_schema
        assert visualize["required"] == ["title", "summary", "code"]
        if len(messages) == 1:
            return ModelResponse(parts=[ToolCallPart("marimo_visualize", LESSON)])
        return ModelResponse(parts=[TextPart("done")])

    async def scenario():
        async with _activated(backend, tmp_path) as plugin:
            assert {item.agents for item in plugin.context.contributions} == {
                ("teacher", "practice"),
                ("code",),
            }
            agent = Agent(FunctionModel(respond), tools=plugin.tools())
            result = await agent.run("show me")
            returned = [
                part
                for message in result.all_messages()
                for part in message.parts
                if isinstance(part, ToolReturnPart)
            ]
            assert returned[0].metadata["packages"] == []
            assert returned[0].metadata["title"] == "Waves"

    asyncio.run(scenario())


def test_exact_edits_need_one_anchor_and_reach_indented_cells(backend: ModuleType):
    edit = backend.edits.apply_exact_edit
    cell = "def _():\n    a = 1\n    b = 2\n    return"

    assert edit(cell, {"before": "a = 1\nb = 2", "after": "a = 3\nb = 4"}) == (
        "def _():\n    a = 3\n    b = 4\n    return"
    )
    for source, before, after in (
        ("a", "", "x"),
        ("aaa", "aa", "x"),
        ("a", "b", "c"),
        ("a", "a", "a"),
    ):
        with pytest.raises(ValueError):
            edit(source, {"before": before, "after": after})
    helper = "@app.cell\ndef _(mo):\n    def lh_line():\n        pass\n\n    return (lh_line,)\n"
    assert backend.edits.without_helpers(helper) == (
        "# Plugin helper cell, not shown: lh_line,\n"
    )


def test_widget_help_answers_by_constructor_name_or_alias(backend: ModuleType):
    help_for = backend.instructions.widget_help

    assert help_for().startswith("Available widgets: formula, example, choose")
    assert help_for(["mo.ui.form"]) == help_for(["perf"])
    assert help_for(["wigglystuff.TangleLatex"]).startswith("TangleLatex(")
    assert help_for(["mo.ui.table"]).startswith("lh_table(")
    assert "Show 4–8 summary rows" in help_for(["altair"])
    assert "Available widgets:" in help_for(["nonsense"])
    assert "${" not in help_for(list(backend.recipes.WIDGET_RECIPES))


def test_revoking_before_a_scheduled_install_starts_never_calls_python(
    backend: ModuleType, tmp_path: Path
):
    async def scenario():
        async with _activated(backend, tmp_path) as plugin:
            install = asyncio.create_task(
                plugin.run("marimo_install_package", packages=["scipy"])
            )
            revoke = asyncio.create_task(plugin.trust(False))
            await revoke
            with pytest.raises(ToolFailed, match="Local Python is off"):
                await install
            assert plugin.runtime.status["installedPackages"] == ["numpy"]

    asyncio.run(scenario())


def test_parallel_repairs_of_one_failed_draft_create_only_one_notebook(
    backend: ModuleType, tmp_path: Path
):
    async def scenario():
        async with _activated(backend, tmp_path) as plugin:
            await plugin.run("marimo_visualize", **(LESSON | {"code": "boom"}))
            repairs = [
                plugin.run(
                    "marimo_update_visualizer",
                    visualizerId="draft",
                    edit={"before": "boom", "after": "x = 1"},
                )
                for _ in range(2)
            ]
            results = await asyncio.gather(*repairs, return_exceptions=True)
            assert sum(isinstance(item, ToolFailed) for item in results) == 1
            assert len((await plugin.request("get-state"))["visualizers"]) == 1

    asyncio.run(scenario())
