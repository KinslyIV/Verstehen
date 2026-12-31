from collections.abc import Callable
from dataclasses import dataclass

from pydantic import JsonValue

from verstehen.store.settings import TerminalSettings
from verstehen.teaching.chat.hidden_args import hide_args
from verstehen.teaching.chat.proposals import (
    Executable,
    FolderInstructionsChange,
    FolderInstructionsSnapshot,
    LiveState,
    MathSymbolRemoveChange,
    MathSymbolSetChange,
    MathSymbolSnapshot,
    McpAddServerChange,
    McpEditServerChange,
    McpServerSnapshot,
    McpToolSelectionChange,
    ModelSlotSnapshot,
    PromptSnapshot,
    ProposalItem,
    ProposalRefused,
    SettingSnapshot,
    TerminalAppearanceChange,
    TerminalSnapshot,
    args_digest,
    edited_env,
    env_digest,
    find_executable,
    find_math_symbol,
    prompt_state,
    require_mcp,
    setting_value,
    terminal_look,
    text_hash,
)
from verstehen.teaching.chat.schemas import McpServer


@dataclass(frozen=True)
class StaleItem:
    """What the item's target holds now; never environment values, hidden args, or hashes."""

    current: JsonValue


def find_stale(item: ProposalItem, live: LiveState) -> StaleItem | None:
    """Compare the item's target with what the proposal recorded; None when unchanged."""
    change, snapshot = item.change, item.snapshot
    match change:
        case McpAddServerChange():
            return stale_add(item, change, live)
        case McpEditServerChange():
            return stale_edit(item, change, live)
        case McpToolSelectionChange():
            return stale_selection(item, change, live)
        case TerminalAppearanceChange():
            return stale_terminal(item, change, live)
        case MathSymbolSetChange() | MathSymbolRemoveChange():
            return stale_math_symbol(item, change, live)
        case FolderInstructionsChange():
            return stale_folder_instructions(item, change, live)
    match snapshot:
        case SettingSnapshot():
            assert change.type in ("lesson_setting", "tool_setting")
            value = setting_value(live.settings, change.setting)
            return None if value == snapshot.value else StaleItem(value)
        case ModelSlotSnapshot():
            assert change.type == "model_slot"
            pick = getattr(live.settings.models, change.slot)
            if pick == snapshot.pick:
                return None
            return StaleItem(None if pick is None else pick.model_dump(mode="json"))
        case PromptSnapshot():
            assert change.type in ("prompt_text", "prompt_switch")
            state = prompt_state(change.path, live)
            if state.snapshot() == snapshot:
                return None
            return StaleItem(
                {
                    "enabled": state.enabled,
                    "has_override": state.override is not None,
                    "text": state.text,
                }
            )
        case _:
            raise ProposalRefused("This item does not match its recorded snapshot.")


def stale_terminal(
    item: ProposalItem, change: TerminalAppearanceChange, live: LiveState
) -> StaleItem | None:
    """Only the fields this change sets count; fields newer than the snapshot get their defaults."""
    snapshot = item.snapshot
    assert isinstance(snapshot, TerminalSnapshot)
    touched = terminal_look(live.settings.terminal, change.given())
    recorded = TerminalSettings.model_validate(snapshot.look)
    if touched == terminal_look(recorded, change.given()):
        return None
    return StaleItem(touched)


def stale_math_symbol(
    item: ProposalItem,
    change: MathSymbolSetChange | MathSymbolRemoveChange,
    live: LiveState,
) -> StaleItem | None:
    """Only this symbol's entry counts, so one card can add or edit several symbols."""
    snapshot = item.snapshot
    assert isinstance(snapshot, MathSymbolSnapshot)
    current = find_math_symbol(live.settings.math_symbols, change.latex)
    if current == snapshot.symbol:
        return None
    return StaleItem(None if current is None else current.model_dump(mode="json"))


def stale_folder_instructions(
    item: ProposalItem, change: FolderInstructionsChange, live: LiveState
) -> StaleItem | None:
    """Compare the folder's current instructions hash with the snapshot."""
    snapshot = item.snapshot
    assert isinstance(snapshot, FolderInstructionsSnapshot)
    folder = next(
        (f for f in live.organization.folders if f.id == change.folder_id), None
    )
    if folder is None:
        return StaleItem({"deleted": True})
    current_hash = (
        None if folder.instructions is None else text_hash(folder.instructions)
    )
    if current_hash == snapshot.instructions_sha256:
        return None
    return StaleItem({"deleted": False, "instructions": folder.instructions})


def stale_add(
    item: ProposalItem, change: McpAddServerChange, live: LiveState
) -> StaleItem | None:
    assert item.snapshot.kind == "mcp_new_server"
    for server in require_mcp(live).servers.values():
        if server.name.casefold() == change.name.casefold():
            return stale_server(server, ["a server with this name now exists"])
    return stale_executable(
        lambda: find_executable(change.command, change.env),
        item.snapshot.executable,
        item.snapshot.executable_target,
    )


def stale_edit(
    item: ProposalItem, change: McpEditServerChange, live: LiveState
) -> StaleItem | None:
    snapshot = item.snapshot
    assert isinstance(snapshot, McpServerSnapshot)
    server = require_mcp(live).servers.get(change.server_id)
    if server is None:
        return StaleItem(None)
    changed = changed_command(server, snapshot)
    if selected(server.selections) != selected(snapshot.selections):
        changed.append("selections")
    if changed:
        return stale_server(server, changed)
    command = server.command if change.command is None else change.command
    return stale_executable(
        lambda: find_executable(command, edited_env(change, server)),
        snapshot.executable,
        snapshot.executable_target,
    )


def stale_selection(
    item: ProposalItem, change: McpToolSelectionChange, live: LiveState
) -> StaleItem | None:
    """Only this agent's selection counts, so one card can set several agents."""
    snapshot = item.snapshot
    assert isinstance(snapshot, McpServerSnapshot)
    server = require_mcp(live).servers.get(change.server_id)
    if server is None:
        return StaleItem(None)
    changed = changed_command(server, snapshot)
    now = set(server.selections.get(change.agent, []))
    if now != set(snapshot.selections.get(change.agent, [])):
        changed.append("selections")
    return stale_server(server, changed) if changed else None


def changed_command(server: McpServer, snapshot: McpServerSnapshot) -> list[str]:
    differences = {
        "command": server.command != snapshot.command,
        "args": args_digest(server.args) != snapshot.args_sha256,
        "environment": env_digest(server.env) != snapshot.env_sha256,
    }
    return [name for name, differs in differences.items() if differs]


def selected(selections: dict) -> dict:
    return {agent: set(tools) for agent, tools in selections.items() if tools}


def stale_server(server: McpServer, changed: list[str]) -> StaleItem:
    return StaleItem(
        {
            "changed": [*changed],
            "name": server.name,
            "command": server.command,
            "args": [*hide_args(server.args)],
            "env_names": [*sorted(server.env)],
            "selections": {
                agent: [*tools] for agent, tools in server.selections.items()
            },
        }
    )


def stale_executable(
    find: Callable[[], Executable], path: str | None, target: str | None
) -> StaleItem | None:
    """A retargeted link runs another program, so the new target is what gets reported."""
    try:
        found = find()
    except ProposalRefused:
        return StaleItem({"executable": None})
    if found.path != path:
        return StaleItem({"executable": found.path})
    return None if found.target == target else StaleItem({"executable": found.target})
