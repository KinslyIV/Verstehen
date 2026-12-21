import asyncio
import json
import logging
from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, ValidationError

from verstehen.graph.organization import (
    apply_organization_action,
    parse_organization_action,
)
from verstehen.plugins.mcp_servers import (
    discover_mcp_tools,
    read_mcp_access,
    save_mcp_server,
)
from verstehen.plugins.service import PluginService
from verstehen.providers.resolve import ResolutionError
from verstehen.providers.service import ProviderService
from verstehen.session.delivery import DeliveryService
from verstehen.session.events import Notification, Notifications
from verstehen.session.proposals import (
    OutcomeItem,
    ProposalOutcome,
    open_proposal,
    outcome_marker,
    selected_items,
)
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry, SessionRuntime
from verstehen.store.entries import EntriesStore
from verstehen.store.graph import GraphStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import ModelPick, Settings, SettingsStore
from verstehen.teaching.chat import (
    PROPOSE_SETTINGS_TOOL,
    LiveState,
    McpDraft,
    ProposalItem,
    SettingsProposal,
    StaleItem,
    find_stale,
)
from verstehen.teaching.chat.proposals import (
    TERMINAL_UNAVAILABLE,
    FolderInstructionsChange,
    FolderInstructionsPreview,
    FolderInstructionsSnapshot,
    LessonSettingChange,
    MathSymbolRemoveChange,
    MathSymbolSetChange,
    McpAddServerChange,
    McpEditServerChange,
    McpToolSelectionChange,
    ModelSlotChange,
    PromptSwitchChange,
    PromptTextChange,
    TerminalAppearanceChange,
    ToolSettingChange,
    edited_args,
    edited_env,
    require_mcp,
    text_hash,
    updated_math_symbols,
    updated_terminal,
)

OUTCOME_MARKER = "settings-proposal-outcome"
TERMINAL_CLIENT_REFUSAL = Refused(
    409,
    {
        "error": "This proposal changes the terminals. Apply or dismiss it on your laptop."
    },
)
logger = logging.getLogger(__name__)


class PromptWriter(Protocol):
    """The prompt override writes of `PromptOverridesService`, in a layer above this one."""

    async def save(self, path: str, text: str) -> None: ...

    async def set_enabled(self, path: str, enabled: bool) -> bool: ...


class SettingsProposalService:
    """Apply or dismiss a saved settings proposal once, and record the outcome marker.
    An apply reserves its session, so writers run without the session lock sync also takes.
    """

    def __init__(
        self,
        sessions_store: SessionsStore,
        entries_store: EntriesStore,
        settings_store: SettingsStore,
        graph_store: GraphStore,
        runtimes: RuntimeRegistry,
        notifications: Notifications,
        provider_service: ProviderService,
        prompt_overrides_service: PromptWriter,
        plugin_service: PluginService,
        delivery_service: DeliveryService,
        data_dir: Path,
        prompt_edit_lock: asyncio.Lock,
        terminal_available: bool = False,
    ):
        self.terminal_available = terminal_available
        self.sessions_store = sessions_store
        self.entries_store = entries_store
        self.settings_store = settings_store
        self.graph_store = graph_store
        self.runtimes = runtimes
        self.notifications = notifications
        self.provider_service = provider_service
        self.prompt_overrides_service = prompt_overrides_service
        self.plugin_service = plugin_service
        self.delivery_service = delivery_service
        self.data_dir = data_dir
        self.prompt_edit_lock = prompt_edit_lock
        self.write_lock = asyncio.Lock()

    async def apply(
        self, session_id: str, tool_call_id: str, item_ids: Collection[str]
    ) -> ProposalOutcome | Refused:
        runtime = self.runtimes.get(session_id)
        async with runtime.lock:
            proposal = await self.open_proposal(session_id, tool_call_id, runtime)
            if isinstance(proposal, Refused):
                return proposal
            selected = selected_items(item_ids, (item.id for item in proposal.items))
            if isinstance(selected, Refused):
                return selected
            runtime.applying_proposal = True
        try:
            async with self.write_lock:
                results = [
                    await self.apply_item(item)
                    if item.id in selected
                    else OutcomeItem(id=item.id, status="dismissed")
                    for item in proposal.items
                ]
            async with runtime.lock:
                if runtime.deleted or await self.sessions_store.get(session_id) is None:
                    return Refused(404, {"error": "Not found"})
                outcome = await self.record(session_id, tool_call_id, proposal, results)
        finally:
            runtime.applying_proposal = False
        self.notify_changed(session_id)
        if any(
            result.status == "applied"
            and isinstance(item.change, FolderInstructionsChange)
            for item, result in zip(proposal.items, results)
        ):
            self.notifications.publish(Notification(type="graph-changed"))
        if any(
            result.status == "applied"
            and isinstance(
                item.change,
                (LessonSettingChange, ToolSettingChange, ModelSlotChange),
            )
            for item, result in zip(proposal.items, results)
        ):
            await self.delivery_service.pump_all()
        return outcome

    async def dismiss(
        self, session_id: str, tool_call_id: str
    ) -> ProposalOutcome | Refused:
        runtime = self.runtimes.get(session_id)
        async with runtime.lock:
            proposal = await self.open_proposal(session_id, tool_call_id, runtime)
            if isinstance(proposal, Refused):
                return proposal
            results = [
                OutcomeItem(id=item.id, status="dismissed") for item in proposal.items
            ]
            outcome = await self.record(session_id, tool_call_id, proposal, results)
        self.notify_changed(session_id)
        return outcome

    async def open_proposal(
        self, session_id: str, tool_call_id: str, runtime: SessionRuntime
    ) -> SettingsProposal | Refused:
        proposal = open_proposal(
            await self.sessions_store.get(session_id),
            await self.entries_store.list(session_id),
            runtime,
            tool_call_id,
            PROPOSE_SETTINGS_TOOL,
            OUTCOME_MARKER,
            SettingsProposal,
        )
        if (
            isinstance(proposal, SettingsProposal)
            and not self.terminal_available
            and any(
                isinstance(item.change, TerminalAppearanceChange)
                for item in proposal.items
            )
        ):
            return TERMINAL_CLIENT_REFUSAL
        return proposal

    async def record(
        self,
        session_id: str,
        tool_call_id: str,
        proposal: SettingsProposal,
        results: list[OutcomeItem],
    ) -> ProposalOutcome:
        outcome = ProposalOutcome(tool_call_id=tool_call_id, items=results)
        marker = outcome_marker(
            session_id, outcome, OUTCOME_MARKER, outcome_text(proposal, results)
        )
        await self.entries_store.append(session_id, [marker])
        return outcome

    def notify_changed(self, session_id: str) -> None:
        self.notifications.publish(
            Notification(type="chats-changed", session_id=session_id)
        )

    async def apply_item(self, item: ProposalItem) -> OutcomeItem:
        """Write one item unless it is stale; any failure becomes its outcome."""
        try:
            stale = await self.write(item)
        except (ValueError, OSError, ResolutionError) as error:
            message = (
                "The change no longer passes validation."
                if isinstance(error, ValidationError)
                else str(error)
            )
            return OutcomeItem(id=item.id, status="failed", error=message)
        except Exception as error:
            logger.exception("Applying a %s change failed", item.change.type)
            return OutcomeItem(
                id=item.id,
                status="failed",
                error=f"Unexpected error ({type(error).__name__}).",
            )
        if stale is not None:
            return OutcomeItem(id=item.id, status="stale", current=stale.current)
        return OutcomeItem(id=item.id, status="applied")

    async def check(self, item: ProposalItem) -> tuple[LiveState, StaleItem | None]:
        settings = await self.settings_store.read()
        mcp = await read_mcp_access(self.plugin_service)
        ledger = await self.graph_store.read()
        async with self.prompt_edit_lock:
            switches = await self.settings_store.get("agent.prompts")
            live = LiveState(
                settings=settings,
                prompt_switches=switches if isinstance(switches, dict) else {},
                data_dir=self.data_dir,
                catalog=(),
                mcp=mcp,
                terminal_available=self.terminal_available,
                organization=ledger.organization,
            )
            return live, await asyncio.to_thread(find_stale, item, live)

    async def write(self, item: ProposalItem) -> StaleItem | None:
        live, stale = await self.check(item)
        if stale is not None:
            return stale
        change = item.change
        match change:
            case LessonSettingChange() | ToolSettingChange():
                await self.provider_service.save_settings(
                    merged_setting(live.settings, change.setting, change.value),
                    partial=True,
                )
            case ModelSlotChange():
                await self.write_model_slot(change)
            case PromptTextChange():
                await self.prompt_overrides_service.save(change.path, change.text)
                await self.prompt_overrides_service.set_enabled(change.path, True)
            case PromptSwitchChange():
                await self.prompt_overrides_service.set_enabled(
                    change.path, change.enabled
                )
            case FolderInstructionsChange():
                return await self.write_folder_instructions(item, change)
            case McpAddServerChange():
                draft = McpDraft(
                    name=change.name,
                    command=change.command,
                    args=change.args,
                    env=change.env,
                )
                return await self.write_command(item, draft, None)
            case McpEditServerChange():
                server = require_mcp(live).servers[change.server_id]
                draft = McpDraft(
                    name=server.name,
                    command=server.command
                    if change.command is None
                    else change.command,
                    args=edited_args(change, server),
                    env=edited_env(change, server),
                )
                return await self.write_command(item, draft, change.server_id)
            case TerminalAppearanceChange():
                if not live.terminal_available:
                    raise ValueError(TERMINAL_UNAVAILABLE)
                await self.provider_service.save_settings(
                    Settings.model_validate(
                        {"terminal": updated_terminal(live.settings.terminal, change)}
                    ),
                    partial=True,
                )
            case MathSymbolSetChange() | MathSymbolRemoveChange():
                await self.provider_service.save_settings(
                    Settings.model_validate(
                        {
                            "math_symbols": updated_math_symbols(
                                live.settings.math_symbols, change
                            )
                        }
                    ),
                    partial=True,
                )
            case McpToolSelectionChange():
                server = require_mcp(live).servers[change.server_id]
                selections = server.selections | {change.agent: change.tools}
                await save_mcp_server(
                    self.plugin_service,
                    McpDraft.model_validate(
                        server.model_dump(exclude={"id"}) | {"selections": selections}
                    ),
                    server.id,
                )
        return None

    async def write_folder_instructions(
        self, item: ProposalItem, change: FolderInstructionsChange
    ) -> StaleItem | None:
        """Re-check and save inside one graph transaction so concurrent edits cannot be clobbered."""
        action = parse_organization_action(
            {
                "action": "set-folder-instructions",
                "id": change.folder_id,
                "instructions": change.instructions,
            }
        )
        assert isinstance(item.snapshot, FolderInstructionsSnapshot)
        async with self.graph_store.transaction() as ledger:
            folder = next(
                (f for f in ledger.organization.folders if f.id == change.folder_id),
                None,
            )
            if folder is None:
                return StaleItem({"deleted": True})
            current_hash = (
                None if folder.instructions is None else text_hash(folder.instructions)
            )
            if current_hash != item.snapshot.instructions_sha256:
                return StaleItem(
                    {"deleted": False, "instructions": folder.instructions}
                )
            apply_organization_action(ledger.organization, action, set())
        return None

    async def write_model_slot(self, change: ModelSlotChange) -> None:
        """Refuse a level the account no longer offers instead of saving another one."""
        pick = ModelPick(
            account=change.account,
            model=change.model,
            thinking_level=change.thinking_level,
        )
        if await self.provider_service.normalize_slot(change.slot, pick) != pick:
            raise ValueError(
                f"{change.model} no longer offers thinking level {change.thinking_level!r}."
            )
        await self.provider_service.set_slot(change.slot, pick)

    async def write_command(
        self, item: ProposalItem, draft: McpDraft, server_id: str | None
    ) -> StaleItem | None:
        """Test the connection, then save with no tools selected. Nothing is saved on failure.
        Discovery takes a while, so the item is checked again before saving.
        """
        tools = await discover_mcp_tools(self.plugin_service, draft)
        _, stale = await self.check(item)
        if stale is None:
            await save_mcp_server(
                self.plugin_service,
                draft.model_copy(update={"tools": tools}),
                server_id,
            )
        return stale


def merged_setting(settings: Settings, name: str, value: object) -> Settings:
    """A partial save of one setting that keeps the other fields of its group."""
    field, _, nested = name.partition(".")
    if nested:
        group: BaseModel = getattr(settings, field)
        value = group.model_copy(update={nested: value})
    return Settings.model_validate({field: value})


def outcome_text(proposal: SettingsProposal, results: Sequence[OutcomeItem]) -> str:
    """What the agent reads on its next turn."""
    dismissed = all(result.status == "dismissed" for result in results)
    decision = (
        "dismissed your proposal; nothing changed"
        if dismissed
        else "decided on your proposal"
    )
    lines = [f"[Settings proposal outcome] The learner {decision}: {proposal.summary}"]
    lines.extend(
        f"- {item.id}, {describe(item)}: {describe_result(item, result)}"
        for item, result in zip(proposal.items, results)
    )
    return "\n".join(lines)


def describe(item: ProposalItem) -> str:
    change = item.change
    match change:
        case LessonSettingChange() | ToolSettingChange():
            return f"set {change.setting} to {json.dumps(change.value)}"
        case ModelSlotChange():
            level = change.thinking_level or "no thinking level"
            return f"set the {change.slot} model slot to {change.model} of account {change.account} ({level})"
        case PromptTextChange():
            return f"new override text for {change.path}"
        case PromptSwitchChange():
            position = "on" if change.enabled else "off"
            return f"switch the override of {change.path} {position}"
        case FolderInstructionsChange():
            assert isinstance(item.preview, FolderInstructionsPreview)
            action = "clear" if not change.instructions.strip() else "set"
            return f"{action} folder instructions for {item.preview.folder_path!r}"
        case McpAddServerChange():
            return f"add the MCP server {change.name!r}"
        case McpEditServerChange():
            return f"edit the MCP server {change.server_id}"
        case McpToolSelectionChange():
            tools = ", ".join(change.tools) or "none"
            return f"set the {change.agent} tools of MCP server {change.server_id} to {tools}"
        case TerminalAppearanceChange():
            return f"change the terminal appearance ({', '.join(change.given())})"
        case MathSymbolSetChange():
            return f"set custom math symbol {change.name!r} ({change.latex})"
        case MathSymbolRemoveChange():
            return f"remove custom math symbol {change.latex}"


def describe_result(item: ProposalItem, result: OutcomeItem) -> str:
    match result.status:
        case "applied":
            if isinstance(item.change, (McpAddServerChange, McpEditServerChange)):
                return "applied. The server has no tools selected; propose them separately."
            return "applied"
        case "stale":
            current = result.current
            if item.snapshot.kind == "prompt" and isinstance(current, dict):
                current = {key: v for key, v in current.items() if key != "text"}
            elif item.snapshot.kind == "folder_instructions" and isinstance(
                current, dict
            ):
                current = (
                    {"deleted": True}
                    if current.get("deleted")
                    else {
                        "deleted": False,
                        "has_instructions": current.get("instructions") is not None,
                    }
                )
            return (
                "not applied, because its target changed since you proposed it. "
                f"Now: {json.dumps(current, ensure_ascii=False)}"
            )
        case "failed":
            return f"failed: {result.error}"
        case "dismissed":
            return "dismissed by the learner"
