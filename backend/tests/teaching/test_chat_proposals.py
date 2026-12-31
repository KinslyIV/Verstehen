import asyncio
import importlib
import json
import sys
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path

import jsonschema
import pytest
from pydantic_ai.messages import ModelMessage, ModelRequest
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.tests.session.test_turns import turn_service_context
from backend.tests.teaching.test_chat import (
    calls,
    chat_session,
    run_turn,
    scripted_stream,
)
from verstehen.plugins.core import CORE_PLUGINS
from verstehen.plugins.service import PluginService
from verstehen.session.turns import TurnInput
from verstehen.store.entries import ToolResultEntry
from verstehen.store.graph import MAX_FOLDER_INSTRUCTIONS, SourceFolder
from verstehen.store.plugins import PluginsStore
from verstehen.store.settings import ModelPick
from verstehen.teaching.chat import ChatAccountCatalog, ChatCatalogModel
from verstehen.teaching.chat.proposals import SETTINGS_CHANGES, find_executable
from verstehen.teaching.prompts import source_text

PLUGIN_ID = "mcp-servers"
SECRET = "SAVED-SECRET-VALUE-1234"
CATALOG = [
    ChatAccountCatalog(
        account_id="fake",
        label="Fake account",
        usable=True,
        models=[
            ChatCatalogModel(
                id="fake",
                name="Fake model",
                thinking_levels=["low", "medium"],
                default_thinking_level="medium",
            ),
            ChatCatalogModel(id="eyes", name="Seeing model", accepts_images=True),
        ],
    ),
    ChatAccountCatalog(account_id="gone", label="Gone", usable=False, models=[]),
]
SERVER = {
    "id": "zotero",
    "name": "Zotero",
    "command": sys.executable,
    "args": ["-m", "zotero"],
    "env": {"TOKEN": SECRET, "MODE": "SAVED-MODE-VALUE"},
    "tools": [{"name": "read", "description": "Read"}, {"name": "search"}],
    "selections": {"chat": ["search"]},
}


@asynccontextmanager
async def proposal_context(
    tmp_path: Path,
    model,
    *,
    mcp: bool = True,
    server: dict = SERVER,
    terminal: bool = True,
):
    """A chat turn service with a saved catalog, the running MCP plugin when `mcp`,
    and Code terminals when `terminal`.
    """
    data = tmp_path / "plugins" / PLUGIN_ID / "data"
    data.mkdir(parents=True)
    (data / "servers.json").write_text(json.dumps({"servers": {"zotero": server}}))
    plugin_service = PluginService(
        PluginsStore(tmp_path),
        tmp_path / "plugins",
        "0.3.0",
        True,
        lambda: None,
        lambda *_: None,
        core_plugins=CORE_PLUGINS,
    )
    await plugin_service.discover()
    if mcp:
        # The first MCP toolset imports the client for about 2 s, which a turn must not wait for.
        for module in ("fastmcp.client.transports", "pydantic_ai.mcp"):
            await asyncio.to_thread(importlib.import_module, module)
        await plugin_service.set_enabled(PLUGIN_ID, True)
        await plugin_service.settled()
    try:
        async with turn_service_context(
            tmp_path,
            model,
            plugin_service=plugin_service,
            catalog=tuple(CATALOG),
            terminal_available=terminal,
        ) as (service, _):
            yield service
    finally:
        await plugin_service.close()


def files_of(tmp_path: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(tmp_path)): path.read_bytes()
        for folder in ("prompts", "plugins")
        for path in (tmp_path / folder).rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


def run_calls(
    tmp_path: Path,
    *tool_calls: tuple[str, dict],
    mcp: bool = True,
    server: dict = SERVER,
    terminal: bool = True,
):
    """Run one chat turn making these calls; returns their results by position."""

    async def scenario() -> list[ToolResultEntry]:
        model, _ = scripted_stream(
            calls(
                *(
                    (name, arguments, f"c{index}")
                    for index, (name, arguments) in enumerate(tool_calls)
                )
            ),
            "Done.",
        )
        async with proposal_context(
            tmp_path, model, mcp=mcp, server=server, terminal=terminal
        ) as service:
            settings_before = await service.settings_store.read()
            switches_before = await service.settings_store.get("agent.prompts")
            files_before = files_of(tmp_path)
            session_id = await chat_session(service)
            await run_turn(service, session_id, TurnInput(type="text", text="Change"))
            assert await service.settings_store.read() == settings_before
            assert await service.settings_store.get("agent.prompts") == switches_before
            assert files_of(tmp_path) == files_before
            entries = await service.entries_store.list(session_id)
            results = {
                entry.tool_call_id: entry
                for entry in entries
                if isinstance(entry, ToolResultEntry)
            }
            return [results[f"c{index}"] for index in range(len(tool_calls))]

    return asyncio.run(scenario())


def proposal(*items: dict) -> tuple[str, dict]:
    return (
        "propose_settings_change",
        {"summary": "A change", "items": list(items)},
    )


def setting(kind: str, name: str, value: object) -> dict:
    return {"type": f"{kind}_setting", "setting": name, "value": value}


def items_of(result: ToolResultEntry) -> list[dict]:
    assert not result.is_error, result.text
    assert isinstance(result.details, dict)
    items = result.details["items"]
    assert isinstance(items, list)
    return [item for item in items if isinstance(item, dict)]


def refused(result: ToolResultEntry, message: str) -> None:
    assert result.is_error
    assert message in result.text, result.text
    assert not result.details


def test_settings_outside_the_allowlist_are_refused(tmp_path: Path):
    outside = [
        "background.chatgpt",
        "background.claude_code",
        "file_access",
        "file_access.restricted",
        "demo_browser",
        "search_keys.tavily",
        "accounts",
        "sync",
        "plugins.hello",
        "models",
        "tools",
    ]
    results = run_calls(
        tmp_path,
        *(proposal(setting("tool", name, False)) for name in outside[:3]),
        proposal(*(setting("lesson", name, False) for name in outside[3:])),
        proposal(setting("lesson", "tools.research", False)),
    )
    for result in results:
        refused(result, "cannot be proposed")
    assert all(name in results[3].text for name in outside[3:])


def test_unknown_item_types_and_extra_fields_are_refused(tmp_path: Path):
    results = run_calls(
        tmp_path,
        proposal({"type": "mcp_remove_server", "server_id": "zotero"}),
        proposal({"type": "prompt_delete", "path": "chat/00-base.md"}),
        proposal(
            {
                "type": "mcp_add_server",
                "name": "New",
                "command": sys.executable,
                "selections": {"chat": []},
            }
        ),
    )
    assert all(result.is_error for result in results)


def test_one_invalid_item_refuses_the_whole_proposal(tmp_path: Path):
    (result,) = run_calls(
        tmp_path,
        proposal(
            setting("lesson", "quizzing", "free"),
            setting("lesson", "graph.enabled", "no"),
        ),
    )
    refused(result, "Item 2 (lesson_setting): graph.enabled must be true or false.")


def test_lesson_and_tool_settings_validate_and_snapshot_current_values(tmp_path: Path):
    (result, both_result) = run_calls(
        tmp_path,
        proposal(
            setting("lesson", "quizzing", "free"),
            setting("lesson", "graph.enabled", False),
            setting("lesson", "graph.rendering", False),
            setting("lesson", "graph.extraction_chunk_tokens", 500),
            setting("lesson", "agent.graph_tools", False),
            setting("lesson", "compaction_limit", 32_000),
            setting("tool", "tools.research", False),
            setting("tool", "tools.demo", False),
            setting("tool", "tools.visual", False),
            setting("tool", "tools.pdf", False),
            setting("tool", "search_engine", "brave"),
            setting("tool", "worker_request_concurrency", 2),
        ),
        proposal(setting("lesson", "quizzing", "both")),
    )
    items = items_of(result)
    assert [item["id"] for item in items] == [f"item-{n}" for n in range(1, 13)]
    assert [item["snapshot"]["value"] for item in items] == [
        "choice",
        True,
        True,
        4096,
        True,
        None,
        True,
        True,
        True,
        True,
        "native",
        None,
    ]
    assert items[0]["preview"] == {
        "kind": "setting",
        "current": "choice",
        "proposed": "free",
    }
    assert "Nothing has changed" in result.text
    assert items_of(both_result)[0]["preview"] == {
        "kind": "setting",
        "current": "choice",
        "proposed": "both",
    }


def test_setting_values_the_app_would_replace_and_no_ops_are_refused(tmp_path: Path):
    cases = [
        ("lesson", "quizzing", "essay"),
        ("lesson", "quizzing", "choice"),
        ("lesson", "graph.extraction_chunk_tokens", 499),
        ("lesson", "compaction_limit", 31_999),
        ("lesson", "agent.graph_tools", 0),
        ("tool", "search_engine", "bing"),
        ("tool", "worker_request_concurrency", 0),
        ("tool", "worker_request_concurrency", True),
    ]
    results = run_calls(tmp_path, *(proposal(setting(*case)) for case in cases))
    assert all(result.is_error for result in results)


def test_two_items_changing_the_same_thing_are_refused(tmp_path: Path):
    (result,) = run_calls(
        tmp_path,
        proposal(
            setting("lesson", "quizzing", "free"),
            setting("lesson", "quizzing", "free"),
        ),
    )
    refused(result, "another item already changes this")


def test_model_slots_validate_against_the_saved_catalog(tmp_path: Path):
    def slot(slot: str, account: str, model: str, **extra: str) -> dict:
        return {
            "type": "model_slot",
            "slot": slot,
            "account": account,
            "model": model,
            **extra,
        }

    good, account, model, level, vision, unusable = run_calls(
        tmp_path,
        proposal(slot("cheap", "fake", "fake"), slot("vision", "fake", "eyes")),
        proposal(slot("cheap", "nobody", "fake")),
        proposal(slot("cheap", "fake", "imaginary")),
        proposal(slot("cheap", "fake", "fake", thinking_level="max")),
        proposal(slot("vision", "fake", "fake")),
        proposal(slot("cheap", "gone", "fake")),
    )
    cheap, seeing = items_of(good)
    assert cheap["change"]["thinking_level"] == "medium"
    assert cheap["snapshot"] == {"kind": "model_slot", "pick": None}
    assert cheap["preview"]["proposed"] == {
        "account_label": "Fake account",
        "model_name": "Fake model",
        "thinking_level": "medium",
    }
    assert seeing["change"]["thinking_level"] is None
    refused(account, "is not in the saved model catalog. Saved accounts: fake, gone")
    refused(model, "Its models: fake, eyes")
    refused(level, "Its levels: low, medium")
    refused(vision, "requires a model that accepts images")
    refused(unusable, "is not usable")


def test_model_slot_snapshot_holds_the_current_pick(tmp_path: Path):
    (result,) = run_calls(
        tmp_path,
        proposal(
            {
                "type": "model_slot",
                "slot": "strong",
                "account": "fake",
                "model": "eyes",
            }
        ),
    )
    (item,) = items_of(result)
    assert item["snapshot"]["pick"] == ModelPick(
        account="fake", model="fake"
    ).model_dump(mode="json")


def digest(text: str) -> str:
    return sha256(text.encode()).hexdigest()


def test_prompt_text_snapshots_the_text_in_use(tmp_path: Path):
    override = tmp_path / "prompts" / "chat" / "00-base.md"
    override.parent.mkdir(parents=True)
    override.write_text("Saved but switched off")
    (result,) = run_calls(
        tmp_path,
        proposal({"type": "prompt_text", "path": "chat/00-base.md", "text": "New"}),
    )
    (item,) = items_of(result)
    shipped = source_text("chat/00-base.md")
    assert item["snapshot"] == {
        "kind": "prompt",
        "text_sha256": digest(shipped),
        "override_sha256": digest("Saved but switched off"),
        "enabled": False,
    }
    assert item["preview"]["current_text"] == shipped
    assert item["preview"]["proposed_text"] == "New"


def test_prompt_switch_shows_the_text_it_would_use(tmp_path: Path):
    override = tmp_path / "prompts" / "shared" / "10-voice.md"
    override.parent.mkdir(parents=True)
    override.write_text("My voice")
    on, off, missing = run_calls(
        tmp_path,
        proposal(
            {"type": "prompt_switch", "path": "shared/10-voice.md", "enabled": True}
        ),
        proposal(
            {"type": "prompt_switch", "path": "shared/10-voice.md", "enabled": False}
        ),
        proposal({"type": "prompt_switch", "path": "chat/00-base.md", "enabled": True}),
    )
    (item,) = items_of(on)
    assert item["preview"]["proposed_text"] == "My voice"
    assert item["snapshot"]["enabled"] is False
    refused(off, "already off")
    refused(missing, "no saved override")


def test_prompt_fragments_outside_chat_proposal_scope_are_refused(tmp_path: Path):
    paths = ["chat/guide.md", "side-chat/00-base.md", "../secret.md", "teacher/no.md"]
    results = run_calls(
        tmp_path,
        *(proposal({"type": "prompt_text", "path": p, "text": "x"}) for p in paths),
    )
    for result in results:
        refused(result, "is not a prompt fragment Chat can propose editing")


def test_read_mcp_servers_lists_env_names_without_values(tmp_path: Path):
    (result,) = run_calls(tmp_path, ("read_mcp_servers", {}))
    assert not result.is_error
    assert SECRET not in result.text and "SAVED-MODE-VALUE" not in result.text
    (server,) = json.loads(result.text)["servers"]
    assert server["env_names"] == ["MODE", "TOKEN"]
    assert "env" not in server
    assert server["args"] == ["-m", "zotero"]
    assert [tool["name"] for tool in server["tools"]] == ["read", "search"]
    assert server["selections"] == {"chat": ["search"]}


def test_read_mcp_servers_describes_only_selected_tools(tmp_path: Path):
    tools = [
        {"name": "read", "description": "Read"},
        {"name": "search", "description": "Search"},
        {"name": "write", "description": "Write"},
    ]
    saved = SERVER | {
        "tools": tools,
        "selections": {"chat": ["search"], "teacher": ["write"], "prober": []},
    }
    (result,) = run_calls(tmp_path, ("read_mcp_servers", {}), server=saved)
    (server,) = json.loads(result.text)["servers"]
    assert server["tools"] == [{"name": "read"}, tools[1], tools[2]]


def secret_server(*args: str) -> dict:
    return SERVER | {"args": list(args)}


SECRET_ARGS = (
    "serve",
    "--API-Key",
    "hidden-one",
    "--apikey=hidden-two",
    "--token",
    "hidden-three",
    "--SECRET=hidden=four",
    "--password",
    "--hidden-five",
    "--port",
    "8000",
)
SHOWN_ARGS = [
    "serve",
    "--API-Key",
    "<hidden>",
    "--apikey=<hidden>",
    "--token",
    "<hidden>",
    "--SECRET=<hidden>",
    "--password",
    "<hidden>",
    "--port",
    "8000",
]


def test_secret_arguments_are_hidden_from_the_model_and_the_card(tmp_path: Path):
    listed, edit, command_only, selection = run_calls(
        tmp_path,
        ("read_mcp_servers", {}),
        proposal(
            {
                "type": "mcp_edit_server",
                "server_id": "zotero",
                "args": [*SHOWN_ARGS[:-1], "9000"],
            }
        ),
        proposal(
            {"type": "mcp_edit_server", "server_id": "zotero", "env": {"TOKEN": None}}
        ),
        proposal(
            {
                "type": "mcp_tool_selection",
                "server_id": "zotero",
                "agent": "chat",
                "tools": ["read"],
            }
        ),
        server=secret_server(*SECRET_ARGS),
    )
    assert json.loads(listed.text)["servers"][0]["args"] == SHOWN_ARGS
    for result in (listed, edit, command_only, selection):
        assert not result.is_error, result.text
        stored = json.dumps(result.details) + result.text
        assert "hidden-" not in stored and "hidden=four" not in stored
    (item,) = items_of(edit)
    assert item["preview"]["current"]["args"] == SHOWN_ARGS
    assert item["preview"]["args"] == [*SHOWN_ARGS[:-1], "9000"]
    (unchanged,) = items_of(command_only)
    assert unchanged["preview"]["args"] == SHOWN_ARGS


def test_an_edit_cannot_change_drop_move_or_add_hidden_arguments(tmp_path: Path):
    saved = ("--token", "hidden-one", "--api-key=hidden-two")
    cases = [
        ["--token", "new-value", "--api-key=<hidden>"],
        ["--token", "<hidden>", "--api-key=new-value"],
        ["--token", "<hidden>"],
        [],
        ["--api-key=<hidden>", "--token", "<hidden>"],
        ["--password", "<hidden>", "--api-key=<hidden>"],
        ["--token", "<hidden>", "--api-key=<hidden>", "--secret=mine"],
        ["--token", "<hidden>", "--api-key=<hidden>", "<hidden>"],
        ["--token", "<hidden>", "--api-key=<hidden>", "--url=<hidden>"],
        ["--token", "<hidden>", "--api-key=<hidden>"],
    ]
    results = run_calls(
        tmp_path,
        *(
            proposal({"type": "mcp_edit_server", "server_id": "zotero", "args": args})
            for args in cases
        ),
        server=secret_server(*saved),
    )
    for result in results[:7]:
        refused(result, "This server has hidden argument values.")
    for result in results[7:9]:
        refused(result, "<hidden> only stands for a saved hidden value")
    refused(results[9], "changes nothing")
    assert all("hidden-" not in result.text for result in results)


@pytest.mark.parametrize(
    ("saved", "proposed"),
    [
        (["--token", "hidden-one"], ["--token", "<hidden>", "--token"]),
        (["--token", "hidden-one"], ["--token", "<hidden>", "--Password"]),
        (["--token=hidden-one", "--secret"], ["--token=<hidden>"]),
        (
            ["--token=hidden-one", "--secret"],
            ["--token=<hidden>", "--secret", "--secret"],
        ),
        (
            ["--token=hidden-one", "--port", "1", "--secret"],
            ["--secret", "--port", "1", "--token=<hidden>"],
        ),
    ],
)
def test_an_edit_cannot_add_drop_or_move_a_bare_secret_flag(
    tmp_path: Path, saved: list[str], proposed: list[str]
):
    (result,) = run_calls(
        tmp_path,
        proposal({"type": "mcp_edit_server", "server_id": "zotero", "args": proposed}),
        server=secret_server(*saved),
    )
    refused(result, "This server has hidden argument values.")
    assert "hidden-one" not in result.text


def test_an_edit_may_keep_a_saved_bare_secret_flag(tmp_path: Path):
    (result,) = run_calls(
        tmp_path,
        proposal(
            {
                "type": "mcp_edit_server",
                "server_id": "zotero",
                "args": ["--token=<hidden>", "--verbose", "--secret"],
            }
        ),
        server=secret_server("--token=hidden-one", "--secret"),
    )
    assert not result.is_error, result.text


@pytest.mark.parametrize(
    ("saved", "proposed"),
    [
        (["--token", "hidden-one"], ["--", "--token", "<hidden>"]),
        (["--token=hidden-one"], ["--", "--token=<hidden>"]),
        (["--", "--token", "hidden-one"], ["--token", "<hidden>"]),
        (["--token=hidden-one", "--"], ["--", "--token=<hidden>"]),
    ],
)
def test_an_edit_cannot_move_a_secret_flag_across_the_end_of_options(
    tmp_path: Path, saved: list[str], proposed: list[str]
):
    (result,) = run_calls(
        tmp_path,
        proposal({"type": "mcp_edit_server", "server_id": "zotero", "args": proposed}),
        server=secret_server(*saved),
    )
    refused(result, "This server has hidden argument values.")
    assert "hidden-one" not in result.text


@pytest.mark.parametrize("secret", [["--token", "<hidden>"], ["--token=<hidden>"]])
def test_an_edit_may_change_ordinary_arguments_around_the_end_of_options(
    tmp_path: Path, secret: list[str]
):
    saved = [arg.replace("<hidden>", "hidden-one") for arg in secret]
    (result,) = run_calls(
        tmp_path,
        proposal(
            {
                "type": "mcp_edit_server",
                "server_id": "zotero",
                "args": ["--verbose", *secret, "--", "new-file"],
            }
        ),
        server=secret_server(*saved, "--", "old-file"),
    )
    assert not result.is_error, result.text


def test_a_secret_flag_after_a_secret_flag_hides_both_and_refuses_new_args(
    tmp_path: Path,
):
    listed, edit = run_calls(
        tmp_path,
        ("read_mcp_servers", {}),
        proposal({"type": "mcp_edit_server", "server_id": "zotero", "args": []}),
        server=secret_server("--token", "--password", "hidden-one"),
    )
    assert json.loads(listed.text)["servers"][0]["args"] == [
        "--token",
        "<hidden>",
        "<hidden>",
    ]
    refused(edit, "This server has hidden argument values.")


def test_the_placeholder_is_refused_where_nothing_is_saved(tmp_path: Path):
    edit, add, own_secret = run_calls(
        tmp_path,
        proposal(
            {
                "type": "mcp_edit_server",
                "server_id": "zotero",
                "args": ["--token", "<hidden>"],
            }
        ),
        proposal(
            {
                "type": "mcp_add_server",
                "name": "New",
                "command": sys.executable,
                "args": ["--token=<hidden>"],
            }
        ),
        proposal(
            {
                "type": "mcp_add_server",
                "name": "Mine",
                "command": sys.executable,
                "args": ["--token", "proposed-token"],
            }
        ),
    )
    for result in (edit, add):
        refused(result, "<hidden> only stands for a saved hidden value")
    (item,) = items_of(own_secret)
    assert item["preview"]["args"] == ["--token", "proposed-token"]


def test_mcp_proposals_are_refused_when_the_plugin_is_disabled(tmp_path: Path):
    add, edit, select, setting_result = run_calls(
        tmp_path,
        proposal({"type": "mcp_add_server", "name": "N", "command": sys.executable}),
        proposal({"type": "mcp_edit_server", "server_id": "zotero", "args": []}),
        proposal(
            {
                "type": "mcp_tool_selection",
                "server_id": "zotero",
                "agent": "chat",
                "tools": [],
            }
        ),
        proposal(setting("lesson", "quizzing", "free")),
        mcp=False,
    )
    for result in (add, edit, select):
        refused(result, "MCP Servers isn't enabled here (desktop app only).")
        assert SECRET not in result.text
    assert items_of(setting_result)


@pytest.mark.parametrize("mcp", [True, False])
def test_read_mcp_servers_is_offered_only_while_mcp_servers_runs(
    tmp_path: Path, mcp: bool
):
    async def scenario():
        offered: list[set[str]] = []

        async def stream(messages, info: AgentInfo):
            offered.append({tool.name for tool in info.function_tools})
            yield "Done."

        async with proposal_context(
            tmp_path, FunctionModel(stream_function=stream), mcp=mcp
        ) as service:
            session_id = await chat_session(service)
            await run_turn(service, session_id, TurnInput(type="text", text="MCP"))
        assert ("read_mcp_servers" in offered[0]) is mcp
        assert "propose_settings_change" in offered[0]

    asyncio.run(scenario())


def test_read_mcp_servers_is_refused_when_the_plugin_is_disabled_mid_turn(
    tmp_path: Path,
):
    async def scenario():
        step = 0

        async def stream(messages, info: AgentInfo):
            nonlocal step
            step += 1
            if step == 1:
                assert service.plugin_service is not None
                await service.plugin_service.set_enabled(PLUGIN_ID, False)
                await service.plugin_service.settled()
                yield calls(("read_mcp_servers", {}, "r"))
            else:
                yield "Done."

        async with proposal_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as service:
            session_id = await chat_session(service)
            await run_turn(service, session_id, TurnInput(type="text", text="MCP"))
            (result,) = [
                entry
                for entry in await service.entries_store.list(session_id)
                if isinstance(entry, ToolResultEntry)
            ]
        refused(result, "MCP Servers isn't enabled here (desktop app only).")
        assert SECRET not in result.text

    asyncio.run(scenario())


def test_mcp_add_shows_the_resolved_program_and_its_environment(tmp_path: Path):
    program = tmp_path / "bin" / "my-server"
    program.parent.mkdir()
    program.write_text("#!/bin/sh\n")
    program.chmod(0o755)
    good, missing, duplicate, blank = run_calls(
        tmp_path,
        proposal(
            {
                "type": "mcp_add_server",
                "name": " Mine ",
                "command": "my-server",
                "args": ["--stdio"],
                "env": {"PATH": str(program.parent)},
            }
        ),
        proposal(
            {"type": "mcp_add_server", "name": "No", "command": "no-such-program-xyz"}
        ),
        proposal(
            {"type": "mcp_add_server", "name": "zotero", "command": sys.executable}
        ),
        proposal({"type": "mcp_add_server", "name": "No", "command": " "}),
    )
    (item,) = items_of(good)
    assert item["snapshot"] == {
        "kind": "mcp_new_server",
        "executable": str(program),
        "executable_target": str(program.resolve()),
    }
    assert item["change"]["name"] == "Mine"
    assert item["preview"]["executable"] == str(program)
    assert item["preview"]["args"] == ["--stdio"]
    assert item["preview"]["env_set"] == {"PATH": str(program.parent)}
    refused(missing, "Executable not found")
    refused(duplicate, "already exists")
    refused(blank, "Enter an executable name or path.")


def test_mcp_edit_keeps_saved_values_out_of_the_proposal(tmp_path: Path):
    (result,) = run_calls(
        tmp_path,
        proposal(
            {
                "type": "mcp_edit_server",
                "server_id": "zotero",
                "args": ["--new"],
                "env": {"TOKEN": None, "EXTRA": "proposed-value"},
            }
        ),
    )
    (item,) = items_of(result)
    stored = json.dumps(result.details) + result.text
    assert SECRET not in stored and "SAVED-MODE-VALUE" not in stored
    assert item["preview"]["executable"] == sys.executable
    assert item["preview"]["args"] == ["--new"]
    assert item["preview"]["env_set"] == {"EXTRA": "proposed-value"}
    assert item["preview"]["env_kept"] == ["TOKEN"]
    assert item["preview"]["env_removed"] == ["MODE"]
    assert item["snapshot"] == {
        "kind": "mcp_server",
        "name": "Zotero",
        "command": sys.executable,
        "args": ["-m", "zotero"],
        "args_sha256": digest(json.dumps(["-m", "zotero"])),
        "env_names": ["MODE", "TOKEN"],
        "env_sha256": digest(
            json.dumps({"MODE": "SAVED-MODE-VALUE", "TOKEN": SECRET}, sort_keys=True)
        ),
        "selections": {"chat": ["search"]},
        "executable": sys.executable,
        "executable_target": str(Path(sys.executable).resolve()),
    }


def test_mcp_edit_without_env_keeps_the_whole_environment(tmp_path: Path):
    kept, unchanged, unknown, server = run_calls(
        tmp_path,
        proposal({"type": "mcp_edit_server", "server_id": "zotero", "args": []}),
        proposal(
            {
                "type": "mcp_edit_server",
                "server_id": "zotero",
                "args": ["-m", "zotero"],
            }
        ),
        proposal(
            {"type": "mcp_edit_server", "server_id": "zotero", "env": {"NOPE": None}}
        ),
        proposal({"type": "mcp_edit_server", "server_id": "nope", "args": []}),
    )
    (item,) = items_of(kept)
    assert item["preview"]["env_kept"] == ["MODE", "TOKEN"]
    assert item["preview"]["env_removed"] == []
    assert SECRET not in json.dumps(kept.details)
    refused(unchanged, "changes nothing")
    refused(unknown, "no such saved variable")
    refused(server, "Unknown MCP server id")


def test_mcp_tool_selection_is_limited_to_discovered_tools(tmp_path: Path):
    def select(agent: str, tools: list[str]) -> dict:
        return {
            "type": "mcp_tool_selection",
            "server_id": "zotero",
            "agent": agent,
            "tools": tools,
        }

    good, outside, same, with_edit = run_calls(
        tmp_path,
        proposal(
            select("chat", ["read", "search", "read"]), select("teacher", ["read"])
        ),
        proposal(select("chat", ["delete_everything"])),
        proposal(select("chat", ["search"])),
        proposal(
            {"type": "mcp_edit_server", "server_id": "zotero", "args": []},
            select("chat", []),
        ),
    )
    chat, teacher = items_of(good)
    assert chat["change"]["tools"] == ["read", "search"]
    assert chat["preview"]["current"] == ["search"]
    assert teacher["preview"]["current"] == []
    assert chat["snapshot"]["selections"] == {"chat": ["search"]}
    assert SECRET not in json.dumps(good.details)
    refused(outside, "no discovered tool named delete_everything")
    refused(same, "already has exactly these tools")
    refused(with_edit, "after the edit is applied")


def test_the_model_never_receives_saved_environment_values(tmp_path: Path):
    async def scenario():
        seen: list[list[ModelMessage]] = []
        replies = [
            calls(("read_mcp_servers", {}, "r")),
            calls(
                (
                    *proposal(
                        {
                            "type": "mcp_edit_server",
                            "server_id": "zotero",
                            "args": [],
                        }
                    ),
                    "p",
                )
            ),
            "Proposed.",
        ]

        async def stream(messages, info):
            seen.append(list(messages))
            yield replies[len(seen) - 1]

        async with proposal_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as service:
            session_id = await chat_session(service)
            await run_turn(service, session_id, TurnInput(type="text", text="MCP"))
        sent = "".join(
            str(part.content)
            for message in seen[-1]
            if isinstance(message, ModelRequest)
            for part in message.parts
            if hasattr(part, "content")
        )
        assert "env_names" in sent and "Proposal card shown" in sent
        assert SECRET not in sent and "SAVED-MODE-VALUE" not in sent

    asyncio.run(scenario())


def test_a_relative_command_is_shown_as_an_absolute_unnormalized_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    program = tmp_path / "bin" / "my-server"
    program.parent.mkdir()
    program.write_text("#!/bin/sh\n")
    program.chmod(0o755)
    monkeypatch.chdir(tmp_path)
    found = find_executable("bin/../bin/my-server", {})
    assert found.path == str(tmp_path / "bin" / ".." / "bin" / "my-server")
    assert found.target == str(program.resolve())


PALETTE = [f"#{n:02x}{n:02x}{n:02x}" for n in range(0, 256, 16)]
COLORS = {
    "background": "#1A1B26",
    "foreground": "#C0CAF5",
    "cursor": "#C0CAF5",
    "selection_background": "#33467C",
    "palette": PALETTE,
}


def terminal_change(**fields: object) -> dict:
    return {"type": "terminal_appearance"} | fields


def test_a_font_only_terminal_proposal_carries_no_palette(tmp_path: Path):
    (result,) = run_calls(tmp_path, proposal(terminal_change(font_size=15)))
    (item,) = items_of(result)
    assert item["snapshot"]["look"] == {"font_size": 13}
    assert item["preview"]["current"] == {"font_size": 13}
    assert item["preview"]["proposed"] == {"font_size": 15}
    assert "colors" not in result.text and "palette" not in str(result.details)


def test_terminal_appearance_snapshots_current_look_and_previews_the_merge(
    tmp_path: Path,
):
    (result,) = run_calls(
        tmp_path,
        proposal(
            terminal_change(font_family=" Fira Code ", font_size=15, colors=COLORS)
        ),
    )
    (item,) = items_of(result)
    current = {"font_family": None, "font_size": 13, "colors": None}
    proposed = {
        "font_family": "Fira Code",
        "font_size": 15,
        "colors": COLORS
        | {"background": "#1a1b26", "foreground": "#c0caf5"}
        | {"cursor": "#c0caf5", "selection_background": "#33467c"}
        | {"selection_foreground": None},
    }
    assert item["snapshot"] == {"kind": "terminal", "look": current}
    assert item["preview"] == {
        "kind": "terminal_appearance",
        "current": current,
        "proposed": proposed,
    }


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (terminal_change(), "Give at least one"),
        (terminal_change(font_family="  "), "font_family cannot be blank"),
        (terminal_change(font_size=13), "already look like this"),
        (terminal_change(ligatures=False), "already look like this"),
        (terminal_change(bold_weight=700, bright_bold=True), "already look like this"),
    ],
)
def test_terminal_appearance_refuses_empty_blank_and_no_op_changes(
    tmp_path: Path, change: dict, message: str
):
    (result,) = run_calls(tmp_path, proposal(change))
    refused(result, message)


@pytest.mark.parametrize(
    "change",
    [
        terminal_change(font_size=7),
        terminal_change(font_size=33),
        terminal_change(bold_weight=650),
        terminal_change(colors=COLORS | {"cursor": "#fff"}),
        terminal_change(colors=COLORS | {"background": "red"}),
        terminal_change(colors=COLORS | {"palette": PALETTE[:15]}),
        terminal_change(colors=COLORS | {"palette": [*PALETTE, "#000000"]}),
        terminal_change(colors=COLORS | {"extra": "#000000"}),
    ],
)
def test_terminal_appearance_refuses_values_the_settings_would_reject(
    tmp_path: Path, change: dict
):
    (result,) = run_calls(tmp_path, proposal(change))
    assert result.is_error


def test_terminal_appearance_is_refused_where_terminals_do_not_exist(tmp_path: Path):
    (result,) = run_calls(
        tmp_path, proposal(terminal_change(font_size=15)), terminal=False
    )
    refused(result, "Terminal settings aren't available here (desktop app only).")


def test_math_symbol_proposals_normalize_validate_and_reject_conflicts_and_no_ops(
    tmp_path: Path,
):
    add = {
        "type": "math_symbol_set",
        "name": "  entails  ",
        "latex": "  \\models  ",
        "aliases": [" semantic entailment ", "MODELS", "models", "  "],
    }
    result, missing_remove, duplicate_target, blank_name = run_calls(
        tmp_path,
        proposal(add),
        proposal({"type": "math_symbol_remove", "latex": "\\models"}),
        proposal(
            add,
            {"type": "math_symbol_set", "name": "models", "latex": "\\models"},
        ),
        proposal({"type": "math_symbol_set", "name": "  ", "latex": "\\models"}),
    )
    (item,) = items_of(result)
    expected = {
        "name": "entails",
        "latex": "\\models",
        "aliases": ["semantic entailment", "MODELS"],
    }
    assert item["snapshot"] == {"kind": "math_symbol", "symbol": None}
    assert item["preview"] == {
        "kind": "math_symbol",
        "current": None,
        "proposed": expected,
    }
    refused(missing_remove, "No custom math symbol")
    refused(duplicate_target, "another item already changes this")
    assert blank_name.is_error


def test_list_sessions_and_folders_includes_folder_instructions_when_set(
    tmp_path: Path,
):
    async def scenario() -> dict:
        model, _ = scripted_stream(
            calls(("list_sessions_and_folders", {}, "ls")), "Listed."
        )
        async with proposal_context(tmp_path, model) as service:
            async with service.graph_store.transaction() as ledger:
                ledger.organization.folders.extend(
                    [
                        SourceFolder(
                            id="f_phys",
                            name="Physics",
                            parent_id=None,
                            created_at="2026-01-01T00:00:00Z",
                            instructions="Use SI units.",
                        ),
                        SourceFolder(
                            id="f_plain",
                            name="Plain",
                            parent_id=None,
                            created_at="2026-01-01T00:00:00Z",
                        ),
                    ]
                )
            session_id = await chat_session(service)
            await run_turn(service, session_id, TurnInput(type="text", text="List"))
            entries = await service.entries_store.list(session_id)
            (result,) = [e for e in entries if isinstance(e, ToolResultEntry)]
            assert not result.is_error, result.text
            return json.loads(result.text)

    data = asyncio.run(scenario())
    by_id = {folder["id"]: folder for folder in data["folders"]}
    assert by_id["f_phys"]["instructions"] == "Use SI units."
    assert "instructions" not in by_id["f_plain"]


def test_folder_instructions_proposals_validate_normalize_and_reject_conflicts(
    tmp_path: Path,
):
    async def scenario() -> list[ToolResultEntry]:
        tool_calls = (
            proposal(
                {
                    "type": "folder_instructions",
                    "folder_id": " f_empty ",
                    "instructions": "Use SI units.",
                }
            ),
            proposal(
                {
                    "type": "folder_instructions",
                    "folder_id": "f_set",
                    "instructions": "Answer in German.",
                }
            ),
            proposal(
                {
                    "type": "folder_instructions",
                    "folder_id": "f_set",
                    "instructions": "   \n  ",
                }
            ),
            proposal(
                {
                    "type": "folder_instructions",
                    "folder_id": "f_missing",
                    "instructions": "Hello",
                }
            ),
            proposal(
                {
                    "type": "folder_instructions",
                    "folder_id": "f_set",
                    "instructions": "Be brief.",
                }
            ),
            proposal(
                {
                    "type": "folder_instructions",
                    "folder_id": "f_empty",
                    "instructions": "   ",
                }
            ),
            proposal(
                {
                    "type": "folder_instructions",
                    "folder_id": "f_empty",
                    "instructions": "x" * (MAX_FOLDER_INSTRUCTIONS + 1),
                }
            ),
            proposal(
                {
                    "type": "folder_instructions",
                    "folder_id": "f_empty",
                    "instructions": "First",
                },
                {
                    "type": "folder_instructions",
                    "folder_id": "f_empty",
                    "instructions": "Second",
                },
            ),
        )
        model, _ = scripted_stream(
            calls(
                *((name, args, f"c{i}") for i, (name, args) in enumerate(tool_calls))
            ),
            "Done.",
        )
        async with proposal_context(tmp_path, model) as service:
            async with service.graph_store.transaction() as ledger:
                ledger.organization.folders.extend(
                    [
                        SourceFolder(
                            id="f_empty",
                            name="Physics",
                            parent_id=None,
                            created_at="2026-01-01T00:00:00Z",
                        ),
                        SourceFolder(
                            id="f_set",
                            name="Mechanics",
                            parent_id="f_empty",
                            created_at="2026-01-01T00:00:00Z",
                            instructions="Be brief.",
                        ),
                    ]
                )
            session_id = await chat_session(service)
            await run_turn(service, session_id, TurnInput(type="text", text="Propose"))
            return [
                e
                for e in await service.entries_store.list(session_id)
                if isinstance(e, ToolResultEntry)
            ]

    (
        set_new,
        update_existing,
        clear_existing,
        unknown_folder,
        same_text,
        clear_empty,
        too_long,
        duplicate,
    ) = asyncio.run(scenario())

    (new_item,) = items_of(set_new)
    assert new_item["change"] == {
        "type": "folder_instructions",
        "folder_id": "f_empty",
        "instructions": "Use SI units.",
    }
    assert new_item["snapshot"] == {
        "kind": "folder_instructions",
        "instructions_sha256": None,
    }
    assert new_item["preview"] == {
        "kind": "folder_instructions",
        "folder_path": "Physics",
        "current": None,
        "proposed": "Use SI units.",
    }

    (upd_item,) = items_of(update_existing)
    assert upd_item["snapshot"] == {
        "kind": "folder_instructions",
        "instructions_sha256": sha256(b"Be brief.").hexdigest(),
    }
    assert upd_item["preview"] == {
        "kind": "folder_instructions",
        "folder_path": "Physics/Mechanics",
        "current": "Be brief.",
        "proposed": "Answer in German.",
    }

    (clr_item,) = items_of(clear_existing)
    assert clr_item["change"]["instructions"] == ""
    assert clr_item["preview"] == {
        "kind": "folder_instructions",
        "folder_path": "Physics/Mechanics",
        "current": "Be brief.",
        "proposed": None,
    }

    refused(unknown_folder, "Unknown folder_id")
    refused(same_text, "already has these instructions")
    refused(clear_empty, "already has no instructions")
    refused(too_long, f"at most {MAX_FOLDER_INSTRUCTIONS:,} characters")
    refused(duplicate, "another item already changes this")


def test_settings_tool_declares_every_change_field_within_budget(tmp_path: Path):
    async def scenario() -> tuple[str, dict]:
        model, _ = scripted_stream("Done.")
        async with proposal_context(tmp_path, model) as service:
            assert service.build_chat_tools is not None
            tools = await service.build_chat_tools()
            tool = next(t for t in tools if t.name == "propose_settings_change")
            return tool.tool_def.description or "", tool.tool_def.parameters_json_schema

    description, schema = asyncio.run(scenario())
    item = schema["properties"]["items"]["items"]
    fields = item["properties"]
    accepted = SETTINGS_CHANGES.json_schema()
    variants = accepted["items"]["discriminator"]["mapping"]
    instructions = source_text("chat/10-tools.md")
    assert item["required"] == ["type"]
    for kind, ref in variants.items():
        assert f"`{kind}`" in instructions
        change = accepted["$defs"][ref.split("/")[-1]]
        assert change["properties"].keys() <= fields.keys()
    examples = [
        {
            "type": "folder_instructions",
            "folder_id": "physics",
            "instructions": "Use SI.",
        },
        {
            "type": "model_slot",
            "slot": "cheap",
            "account": "fake",
            "model": "fake",
            "thinking_level": None,
        },
        {
            "type": "mcp_edit_server",
            "server_id": "zotero",
            "command": "server",
            "args": None,
            "env": None,
        },
        {"type": "terminal_appearance", "font_size": 14, "colors": None},
        {"type": "lesson_setting", "setting": "compaction_limit", "value": None},
    ]
    SETTINGS_CHANGES.validate_python(examples)
    jsonschema.validate({"summary": "Update settings", "items": examples}, schema)
    assert len(description) + len(json.dumps(schema)) < 1_500
