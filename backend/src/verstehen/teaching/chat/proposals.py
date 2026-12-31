import json
import shutil
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from hashlib import sha256
from os.path import expanduser
from pathlib import Path
from typing import Annotated, Literal, NamedTuple, Self, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    TypeAdapter,
    model_validator,
)

from verstehen.store.graph import MAX_FOLDER_INSTRUCTIONS, SourceOrganization
from verstehen.store.settings import (
    COMPACTION_LIMIT_FLOOR,
    MAX_CUSTOM_MATH_SYMBOLS,
    BoldWeight,
    MathSymbol,
    ModelPick,
    Quizzing,
    SearchEngine,
    Settings,
    SlotName,
    TerminalColors,
    TerminalSettings,
    ThinkingLevel,
)
from verstehen.teaching.chat.hidden_args import hide_args, restore_args
from verstehen.teaching.chat.knowledge_tools import folder_paths
from verstehen.teaching.chat.schemas import (
    ChatAccountCatalog,
    McpAccess,
    McpAgent,
    McpDraft,
    McpServer,
)
from verstehen.teaching.prompts import (
    PROMPT_KINDS,
    fragment_text,
    read_override,
    segment_keys,
    source_text,
)

LESSON_SETTINGS = (
    "quizzing",
    "graph.enabled",
    "graph.rendering",
    "graph.extraction_chunk_tokens",
    "agent.graph_tools",
    "compaction_limit",
)
TOOL_SETTINGS = (
    "tools.research",
    "tools.demo",
    "tools.visual",
    "tools.pdf",
    "search_engine",
    "worker_request_concurrency",
)
MIN_CHUNK_TOKENS = 500
MAX_CONCURRENCY = 2**53 - 1
NEVER_PROPOSABLE = (
    "Accounts, credentials, search API keys, File access, Sync, background consent, "
    "the demo browser, other plugins, removing MCP servers, and deleting prompt "
    "overrides stay manual."
)
MCP_UNAVAILABLE = "MCP Servers isn't enabled here (desktop app only)."
TERMINAL_UNAVAILABLE = "Terminal settings aren't available here (desktop app only)."
MIN_FONT_SIZE = 8
MAX_FONT_SIZE = 32

SettingValue = bool | int | str | None


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LessonSettingChange(Change):
    """Change one lesson behavior setting."""

    type: Literal["lesson_setting"]
    setting: str = Field(json_schema_extra={"enum": list(LESSON_SETTINGS)})
    value: SettingValue = Field(
        description=(
            "New value. quizzing: 'choice', 'free', or 'both'. graph.enabled, graph.rendering, "
            "agent.graph_tools: boolean. graph.extraction_chunk_tokens: integer >= 500. "
            "compaction_limit: integer >= 32000, or null for the default."
        )
    )


class ToolSettingChange(Change):
    """Change one setting from Settings → Tools."""

    type: Literal["tool_setting"]
    setting: str = Field(json_schema_extra={"enum": list(TOOL_SETTINGS)})
    value: SettingValue = Field(
        description=(
            "New value. tools.*: boolean. search_engine: 'native', 'tavily', or 'brave'. "
            "worker_request_concurrency: positive integer, or null for the default."
        )
    )


class ModelSlotChange(Change):
    """Set a global model slot to a model from the saved catalog."""

    type: Literal["model_slot"]
    slot: SlotName
    account: str = Field(description="Account id from read_settings.")
    model: str
    thinking_level: ThinkingLevel | None = Field(
        default=None, description="Omit to use the model's default level."
    )


class PromptTextChange(Change):
    """Save new override text for a prompt fragment and switch it on."""

    type: Literal["prompt_text"]
    path: str = Field(description="Fragment path from list_prompts.")
    text: str = Field(description="The complete new text of the fragment.")


class PromptSwitchChange(Change):
    """Switch a prompt fragment's saved override on or off."""

    type: Literal["prompt_switch"]
    path: str = Field(description="Fragment path from list_prompts.")
    enabled: bool


class McpAddServerChange(Change):
    """Add an MCP server. Choose its tools in a later proposal, after it is applied."""

    type: Literal["mcp_add_server"]
    name: str
    command: str = Field(description="Executable name or full path.")
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(
        default_factory=dict,
        description="Environment variables: names mapped to string values.",
    )


class McpEditServerChange(Change):
    """Change a saved MCP server's command, arguments, or environment; omit what stays."""

    type: Literal["mcp_edit_server"]
    server_id: str
    command: str | None = None
    args: list[str] | None = Field(
        default=None,
        description=(
            "The complete arguments after the edit. Keep every <hidden> value as "
            "read_mcp_servers shows it."
        ),
    )
    env: dict[str, str | None] | None = Field(
        default=None,
        description=(
            "The complete environment after the edit. null keeps the saved value of "
            "that variable, a string sets it, and a saved variable left out is removed."
        ),
    )


class McpToolSelectionChange(Change):
    """Replace the tools one agent may use from a saved MCP server."""

    type: Literal["mcp_tool_selection"]
    server_id: str
    agent: McpAgent
    tools: list[str] = Field(
        description="All tools this agent gets from the server; empty means none."
    )


class TerminalAppearanceChange(Change):
    """Change the Code terminals' font, size, bold style, ligatures, or colors (desktop app only).
    Give only what changes; `colors` is the complete scheme.
    """

    type: Literal["terminal_appearance"]
    font_family: str | None = Field(
        default=None, description="An installed monospace font family name."
    )
    font_size: int | None = Field(
        default=None, ge=MIN_FONT_SIZE, le=MAX_FONT_SIZE, description="Size in px."
    )
    bold_weight: BoldWeight | None = Field(
        default=None, description="Weight of bold text: 500, 600, or 700."
    )
    bright_bold: bool | None = Field(
        default=None,
        description="Whether bold text in ANSI colors 0 to 7 uses the bright colors 8 to 15.",
    )
    ligatures: bool | None = None
    colors: TerminalColors | None = Field(
        default=None,
        description=(
            "The complete color scheme: background, foreground, cursor, "
            "selection_background, optional selection_foreground, and the 16 ANSI palette entries (0 to 15), "
            "each as #rrggbb."
        ),
    )

    def given(self) -> dict[str, object]:
        """The fields the change sets, as settings values."""
        return self.model_dump(exclude={"type"}, exclude_none=True)


class MathSymbolSetChange(Change):
    """Add a custom math symbol to the Notes picker, or update an existing custom entry."""

    type: Literal["math_symbol_set"]
    name: str = Field(
        min_length=1, max_length=80, description="Display name shown in the picker."
    )
    latex: str = Field(
        min_length=1,
        max_length=120,
        description="LaTeX command inserted into the note (e.g. '\\models').",
    )
    aliases: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="Extra search terms or meanings for finding this symbol.",
    )


class MathSymbolRemoveChange(Change):
    """Remove a custom math symbol previously saved in the Notes picker."""

    type: Literal["math_symbol_remove"]
    latex: str = Field(
        min_length=1,
        max_length=120,
        description="Exact LaTeX command of the custom symbol to remove.",
    )


class FolderInstructionsChange(Change):
    """Set, update, or clear a sidebar folder's instructions."""

    type: Literal["folder_instructions"]
    folder_id: str = Field(
        min_length=1, description="Folder id from list_sessions_and_folders."
    )
    instructions: str = Field(
        description=(
            f"Complete new Markdown instructions (at most {MAX_FOLDER_INSTRUCTIONS:,} characters); "
            "empty or whitespace clears them."
        )
    )


SettingsChange = Annotated[
    LessonSettingChange
    | ToolSettingChange
    | ModelSlotChange
    | PromptTextChange
    | PromptSwitchChange
    | FolderInstructionsChange
    | McpAddServerChange
    | McpEditServerChange
    | McpToolSelectionChange
    | TerminalAppearanceChange
    | MathSymbolSetChange
    | MathSymbolRemoveChange,
    Field(discriminator="type"),
]
SETTINGS_CHANGES: TypeAdapter[list[SettingsChange]] = TypeAdapter(list[SettingsChange])


class SettingSnapshot(BaseModel):
    kind: Literal["setting"] = "setting"
    value: SettingValue


class ModelSlotSnapshot(BaseModel):
    kind: Literal["model_slot"] = "model_slot"
    pick: ModelPick | None


class PromptSnapshot(BaseModel):
    """Hashes of the text in use and of the saved override, and the switch."""

    kind: Literal["prompt"] = "prompt"
    text_sha256: str
    override_sha256: str | None
    enabled: bool


class McpServerSnapshot(BaseModel):
    """`args` hides secrets; the hashes detect changed values. Only command edits record
    the `executable` they would run and the `executable_target` its links lead to.
    """

    kind: Literal["mcp_server"] = "mcp_server"
    name: str
    command: str
    args: list[str]
    args_sha256: str
    env_names: list[str]
    env_sha256: str
    selections: dict[McpAgent, list[str]]
    executable: str | None = None
    executable_target: str | None = None


class McpNewServerSnapshot(BaseModel):
    """No server had the proposed name."""

    kind: Literal["mcp_new_server"] = "mcp_new_server"
    executable: str
    executable_target: str


TerminalLook = dict[str, JsonValue]
"""Terminal settings as JSON, only the fields a change sets (None is a real value for some)."""


class TerminalSnapshot(BaseModel):
    kind: Literal["terminal"] = "terminal"
    look: TerminalLook


class MathSymbolSnapshot(BaseModel):
    kind: Literal["math_symbol"] = "math_symbol"
    symbol: MathSymbol | None


class FolderInstructionsSnapshot(BaseModel):
    """Hash of the folder's saved instructions, or None when unset."""

    kind: Literal["folder_instructions"] = "folder_instructions"
    instructions_sha256: str | None


Snapshot = Annotated[
    SettingSnapshot
    | ModelSlotSnapshot
    | PromptSnapshot
    | FolderInstructionsSnapshot
    | McpServerSnapshot
    | McpNewServerSnapshot
    | TerminalSnapshot
    | MathSymbolSnapshot,
    Field(discriminator="kind"),
]


class SettingPreview(BaseModel):
    kind: Literal["setting"] = "setting"
    current: SettingValue
    proposed: SettingValue


class ModelLabel(BaseModel):
    """A model pick with the saved catalog's names, or its ids when it is not listed."""

    account_label: str
    model_name: str
    thinking_level: ThinkingLevel | None


class ModelSlotPreview(BaseModel):
    kind: Literal["model_slot"] = "model_slot"
    current: ModelLabel | None
    proposed: ModelLabel


class PromptPreview(BaseModel):
    """The text in use now and the text in use once applied."""

    kind: Literal["prompt"] = "prompt"
    current_text: str
    proposed_text: str
    current_enabled: bool
    proposed_enabled: bool


class McpCommandLine(BaseModel):
    command: str
    args: list[str]
    env_names: list[str]


class McpCommandPreview(BaseModel):
    """What applying runs: `env_set` and visible secrets hold only values the model proposed."""

    kind: Literal["mcp_command"] = "mcp_command"
    server_name: str
    current: McpCommandLine | None
    executable: str
    args: list[str]
    env_set: dict[str, str]
    env_kept: list[str]
    env_removed: list[str]


class McpSelectionPreview(BaseModel):
    kind: Literal["mcp_selection"] = "mcp_selection"
    server_name: str
    agent: McpAgent
    current: list[str]
    proposed: list[str]


class TerminalPreview(BaseModel):
    kind: Literal["terminal_appearance"] = "terminal_appearance"
    current: TerminalLook
    proposed: TerminalLook


class MathSymbolPreview(BaseModel):
    kind: Literal["math_symbol"] = "math_symbol"
    current: MathSymbol | None
    proposed: MathSymbol | None


class FolderInstructionsPreview(BaseModel):
    kind: Literal["folder_instructions"] = "folder_instructions"
    folder_path: str
    current: str | None
    proposed: str | None


Preview = Annotated[
    SettingPreview
    | ModelSlotPreview
    | PromptPreview
    | FolderInstructionsPreview
    | McpCommandPreview
    | McpSelectionPreview
    | TerminalPreview
    | MathSymbolPreview,
    Field(discriminator="kind"),
]


class ProposalItem(BaseModel):
    id: str
    change: SettingsChange
    snapshot: Snapshot
    preview: Preview

    @model_validator(mode="after")
    def require_edit_executable(self) -> Self:
        if isinstance(self.change, McpEditServerChange) and not (
            isinstance(self.snapshot, McpServerSnapshot)
            and self.snapshot.executable
            and self.snapshot.executable_target
        ):
            raise ValueError("A command edit must record the executable it would run.")
        return self


class SettingsProposal(BaseModel):
    summary: str
    items: list[ProposalItem]


class ProposalRefused(ValueError):
    """A change is outside the allowlist or does not fit the live settings."""


@dataclass(frozen=True)
class LiveState:
    """What proposals are checked against; `mcp` is None where MCP Servers is not enabled
    and `terminal_available` is False where Code terminals do not exist.
    """

    settings: Settings
    prompt_switches: Mapping[str, object]
    data_dir: Path
    catalog: Sequence[ChatAccountCatalog]
    mcp: McpAccess | None
    terminal_available: bool = False
    organization: SourceOrganization = field(default_factory=SourceOrganization)


Checked = tuple[SettingsChange, Snapshot, Preview]


def build_proposal(
    changes: Sequence[SettingsChange], summary: str, live: LiveState
) -> SettingsProposal:
    """Validate every change and record what it replaces; one refusal refuses them all."""
    items: list[ProposalItem] = []
    refusals: list[str] = []
    for number, change in enumerate(changes, start=1):
        try:
            checked, snapshot, preview = check_change(change, live)
        except ValueError as error:
            refusals.append(f"Item {number} ({change.type}): {error}")
        else:
            items.append(
                ProposalItem(
                    id=f"item-{number}",
                    change=checked,
                    snapshot=snapshot,
                    preview=preview,
                )
            )
    refusals.extend(conflicts(changes))
    if refusals:
        raise ProposalRefused(
            "Nothing was proposed. Fix these items and call again:\n"
            + "\n".join(refusals)
        )
    return SettingsProposal(summary=summary, items=items)


def conflicts(changes: Sequence[SettingsChange]) -> list[str]:
    """Reject changes that would overwrite or invalidate each other within one proposal."""
    targets: set[tuple[str, ...]] = set()
    refusals: list[str] = []
    edited = {c.server_id for c in changes if isinstance(c, McpEditServerChange)}
    for number, change in enumerate(changes, start=1):
        target = target_of(change)
        if target in targets:
            refusals.append(
                f"Item {number} ({change.type}): another item already changes this."
            )
        targets.add(target)
        if isinstance(change, McpToolSelectionChange) and change.server_id in edited:
            refusals.append(
                f"Item {number} ({change.type}): this server's command is edited in the "
                "same proposal. Propose its tools after the edit is applied."
            )
    return refusals


def target_of(change: SettingsChange) -> tuple[str, ...]:
    match change:
        case LessonSettingChange() | ToolSettingChange():
            return ("setting", change.setting)
        case ModelSlotChange():
            return ("model_slot", change.slot)
        case PromptTextChange() | PromptSwitchChange():
            return ("prompt", change.path)
        case FolderInstructionsChange():
            return ("folder_instructions", change.folder_id.strip())
        case McpAddServerChange():
            return ("mcp_new_server", change.name.strip().casefold())
        case McpEditServerChange():
            return ("mcp_command", change.server_id)
        case McpToolSelectionChange():
            return ("mcp_selection", change.server_id, change.agent)
        case TerminalAppearanceChange():
            return ("terminal_appearance",)
        case MathSymbolSetChange() | MathSymbolRemoveChange():
            return ("math_symbol", change.latex.strip())


def check_change(change: SettingsChange, live: LiveState) -> Checked:
    match change:
        case LessonSettingChange():
            return check_setting(change, LESSON_SETTINGS, live.settings)
        case ToolSettingChange():
            return check_setting(change, TOOL_SETTINGS, live.settings)
        case ModelSlotChange():
            return check_model_slot(change, live)
        case PromptTextChange():
            return check_prompt_text(change, live)
        case PromptSwitchChange():
            return check_prompt_switch(change, live)
        case FolderInstructionsChange():
            return check_folder_instructions(change, live)
        case McpAddServerChange():
            return check_mcp_add(change, require_mcp(live))
        case McpEditServerChange():
            return check_mcp_edit(change, require_mcp(live))
        case McpToolSelectionChange():
            return check_mcp_selection(change, require_mcp(live))
        case TerminalAppearanceChange():
            return check_terminal_appearance(change, live)
        case MathSymbolSetChange():
            return check_math_symbol_set(change, live)
        case MathSymbolRemoveChange():
            return check_math_symbol_remove(change, live)


def setting_value(settings: Settings, name: str) -> SettingValue:
    value: object = settings
    for part in name.split("."):
        value = getattr(value, part)
    assert value is None or isinstance(value, (bool, int, str))
    return value


def check_setting(
    change: LessonSettingChange | ToolSettingChange,
    allowed: tuple[str, ...],
    settings: Settings,
) -> Checked:
    if change.setting not in allowed:
        raise ProposalRefused(
            f"{change.setting!r} cannot be proposed as a {change.type}. "
            f"Allowed: {', '.join(allowed)}. {NEVER_PROPOSABLE}"
        )
    check_setting_value(change.setting, change.value)
    current = setting_value(settings, change.setting)
    if change.value == current:
        raise ProposalRefused(f"{change.setting} is already {current!r}.")
    return (
        change,
        SettingSnapshot(value=current),
        SettingPreview(current=current, proposed=change.value),
    )


def check_setting_value(name: str, value: SettingValue) -> None:
    """Refuse any value the settings model would reject or silently replace."""
    match name:
        case "quizzing":
            require(value in get_args(Quizzing), name, "'choice', 'free', or 'both'")
        case "search_engine":
            require(
                value in get_args(SearchEngine), name, "'native', 'tavily', or 'brave'"
            )
        case "graph.extraction_chunk_tokens":
            require(
                type(value) is int and value >= MIN_CHUNK_TOKENS,
                name,
                f"an integer >= {MIN_CHUNK_TOKENS}",
            )
        case "compaction_limit":
            require(
                value is None
                or (type(value) is int and value >= COMPACTION_LIMIT_FLOOR),
                name,
                f"an integer >= {COMPACTION_LIMIT_FLOOR}, or null",
            )
        case "worker_request_concurrency":
            require(
                value is None or (type(value) is int and 0 < value <= MAX_CONCURRENCY),
                name,
                "a positive integer, or null",
            )
        case _:
            require(type(value) is bool, name, "true or false")


def require(valid: bool, name: str, expected: str) -> None:
    if not valid:
        raise ProposalRefused(f"{name} must be {expected}.")


def check_model_slot(change: ModelSlotChange, live: LiveState) -> Checked:
    accounts = {entry.account_id: entry for entry in live.catalog}
    account = accounts.get(change.account)
    if account is None:
        raise ProposalRefused(
            f"Account {change.account!r} is not in the saved model catalog. Saved "
            f"accounts: {', '.join(accounts) or 'none (refresh Settings → Models)'}."
        )
    if account.session_kinds is not None and change.slot != "strong":
        raise ProposalRefused(
            f"{account.label} models support the Main slot only; Cheap and Vision require another account."
        )
    if not account.usable:
        raise ProposalRefused(f"Account {change.account!r} is not usable right now.")
    models = {model.id: model for model in account.models}
    model = models.get(change.model)
    if model is None:
        raise ProposalRefused(
            f"Model {change.model!r} is not in the saved catalog of {change.account!r}. "
            f"Its models: {', '.join(models) or 'none'}."
        )
    if change.slot == "vision" and not model.accepts_images:
        raise ProposalRefused("The vision slot requires a model that accepts images.")
    level = change.thinking_level
    if level is not None and level not in model.thinking_levels:
        raise ProposalRefused(
            f"{change.model} has no thinking level {level!r}. Its levels: "
            f"{', '.join(model.thinking_levels) or 'none'}."
        )
    level = level or model.default_thinking_level
    pick = ModelPick(account=change.account, model=change.model, thinking_level=level)
    current = getattr(live.settings.models, change.slot)
    if pick == current:
        raise ProposalRefused(f"The {change.slot} slot already uses this model.")
    return (
        change.model_copy(update={"thinking_level": level}),
        ModelSlotSnapshot(pick=current),
        ModelSlotPreview(
            current=None if current is None else model_label(current, live.catalog),
            proposed=model_label(pick, live.catalog),
        ),
    )


def model_label(pick: ModelPick, catalog: Sequence[ChatAccountCatalog]) -> ModelLabel:
    account = next((a for a in catalog if a.account_id == pick.account), None)
    models = account.models if account else []
    model = next((m for m in models if m.id == pick.model), None)
    return ModelLabel(
        account_label=account.label if account else pick.account,
        model_name=model.name if model else pick.model,
        thinking_level=pick.thinking_level,
    )


@dataclass(frozen=True)
class PromptState:
    text: str
    override: str | None
    enabled: bool

    def snapshot(self) -> PromptSnapshot:
        return PromptSnapshot(
            text_sha256=text_hash(self.text),
            override_sha256=(
                None if self.override is None else text_hash(self.override)
            ),
            enabled=self.enabled,
        )


def text_hash(text: str) -> str:
    return sha256(text.encode()).hexdigest()


def prompt_state(path: str, live: LiveState) -> PromptState:
    """A listed fragment's text in use and saved override; unlisted paths are refused."""
    if path not in {key for kind in PROMPT_KINDS for key in segment_keys(kind)}:
        raise ProposalRefused(
            f"{path!r} is not a prompt fragment Chat can propose editing. "
            "Call list_prompts for paths. Edit side-chat/ fragments directly in Settings → Prompts."
        )
    override = read_override(live.data_dir, path)
    return PromptState(
        text=fragment_text(path, live.prompt_switches, live.data_dir),
        override=override,
        enabled=live.prompt_switches.get(path) is True and override is not None,
    )


def check_prompt_text(change: PromptTextChange, live: LiveState) -> Checked:
    state = prompt_state(change.path, live)
    if not change.text.strip() and not change.path.startswith("extraction/"):
        raise ProposalRefused("Prompt text cannot be blank.")
    if change.text == state.text:
        raise ProposalRefused(f"{change.path} already uses this text.")
    return (
        change,
        state.snapshot(),
        PromptPreview(
            current_text=state.text,
            proposed_text=source_text(change.path)
            if change.path.startswith("extraction/") and not change.text.strip()
            else change.text,
            current_enabled=state.enabled,
            proposed_enabled=True,
        ),
    )


def check_prompt_switch(change: PromptSwitchChange, live: LiveState) -> Checked:
    state = prompt_state(change.path, live)
    if change.enabled and state.override is None:
        raise ProposalRefused(f"{change.path} has no saved override to switch on.")
    if change.enabled == state.enabled:
        position = "on" if state.enabled else "off"
        raise ProposalRefused(f"The override of {change.path} is already {position}.")
    proposed = state.override if change.enabled else source_text(change.path)
    assert proposed is not None
    if change.path.startswith("extraction/") and not proposed.strip():
        proposed = source_text(change.path)
    return (
        change,
        state.snapshot(),
        PromptPreview(
            current_text=state.text,
            proposed_text=proposed,
            current_enabled=state.enabled,
            proposed_enabled=change.enabled,
        ),
    )


def check_folder_instructions(
    change: FolderInstructionsChange, live: LiveState
) -> Checked:
    folder_id = change.folder_id.strip()
    folder = next((f for f in live.organization.folders if f.id == folder_id), None)
    if folder is None:
        raise ProposalRefused(
            f"Unknown folder_id: {folder_id!r}. Call list_sessions_and_folders."
        )
    if len(change.instructions) > MAX_FOLDER_INSTRUCTIONS:
        raise ProposalRefused(
            f"Instructions can be at most {MAX_FOLDER_INSTRUCTIONS:,} characters."
        )
    path = folder_paths(live.organization).get(folder.id, folder.name)
    proposed = change.instructions if change.instructions.strip() else None
    current = folder.instructions
    if proposed == current:
        if current is None:
            raise ProposalRefused(f"Folder {path!r} already has no instructions.")
        raise ProposalRefused(f"Folder {path!r} already has these instructions.")
    return (
        change.model_copy(
            update={"folder_id": folder_id, "instructions": proposed or ""}
        ),
        FolderInstructionsSnapshot(
            instructions_sha256=None if current is None else text_hash(current)
        ),
        FolderInstructionsPreview(folder_path=path, current=current, proposed=proposed),
    )


def require_mcp(live: LiveState) -> McpAccess:
    if live.mcp is None:
        raise ProposalRefused(MCP_UNAVAILABLE)
    return live.mcp


def require_server(server_id: str, mcp: McpAccess) -> McpServer:
    server = mcp.servers.get(server_id)
    if server is None:
        raise ProposalRefused(
            f"Unknown MCP server id: {server_id!r}. Call read_mcp_servers."
        )
    return server


def server_snapshot(server: McpServer) -> McpServerSnapshot:
    return McpServerSnapshot(
        name=server.name,
        command=server.command,
        args=hide_args(server.args),
        args_sha256=args_digest(server.args),
        env_names=sorted(server.env),
        env_sha256=env_digest(server.env),
        selections=server.selections,
    )


def args_digest(args: list[str]) -> str:
    return sha256(json.dumps(args).encode()).hexdigest()


def env_digest(env: dict[str, str]) -> str:
    return sha256(json.dumps(env, sort_keys=True).encode()).hexdigest()


class Executable(NamedTuple):
    path: str
    target: str


def find_executable(command: str, env: dict[str, str]) -> Executable:
    """The path the plugin would start, found the way it finds it, and where it leads.
    The path is made absolute but not normalized: collapsing `..` would skip a linked parent.
    """
    path = shutil.which(expanduser(command.strip()), path=env.get("PATH"))
    if path is None:
        raise ProposalRefused(
            "Executable not found. Check the command or give its full path."
        )
    return Executable(str(Path(path).absolute()), str(Path(path).resolve()))


def check_mcp_add(change: McpAddServerChange, mcp: McpAccess) -> Checked:
    change = change.model_copy(
        update={"name": change.name.strip(), "command": change.command.strip()}
    )
    mcp.check_draft(
        McpDraft(
            name=change.name,
            command=change.command,
            args=change.args,
            env=change.env,
        )
    )
    if any(
        server.name.casefold() == change.name.casefold()
        for server in mcp.servers.values()
    ):
        raise ProposalRefused(
            f"A server named {change.name!r} already exists. Edit it or pick another name."
        )
    restore_args(change.args, [])
    executable, target = find_executable(change.command, change.env)
    return (
        change,
        McpNewServerSnapshot(executable=executable, executable_target=target),
        McpCommandPreview(
            server_name=change.name,
            current=None,
            executable=executable,
            args=change.args,
            env_set=change.env,
            env_kept=[],
            env_removed=[],
        ),
    )


def check_mcp_edit(change: McpEditServerChange, mcp: McpAccess) -> Checked:
    server = require_server(change.server_id, mcp)
    command = server.command if change.command is None else change.command.strip()
    args = edited_args(change, server)
    requested: dict[str, str | None] = (
        dict.fromkeys(server.env) if change.env is None else change.env
    )
    kept = sorted(name for name, value in requested.items() if value is None)
    unknown = [name for name in kept if name not in server.env]
    if unknown:
        raise ProposalRefused(
            f"Cannot keep {', '.join(unknown)}: the server has no such saved variable."
        )
    set_values = {name: value for name, value in requested.items() if value is not None}
    removed = sorted(set(server.env) - set(requested))
    env = edited_env(change, server)
    mcp.check_draft(McpDraft(name=server.name, command=command, args=args, env=env))
    if (command, args) == (server.command, server.args) and not (set_values or removed):
        raise ProposalRefused("This edit changes nothing.")
    executable, target = find_executable(command, env)
    return (
        change.model_copy(
            update={"command": None if change.command is None else command}
        ),
        server_snapshot(server).model_copy(
            update={"executable": executable, "executable_target": target}
        ),
        McpCommandPreview(
            server_name=server.name,
            current=McpCommandLine(
                command=server.command,
                args=hide_args(server.args),
                env_names=sorted(server.env),
            ),
            executable=executable,
            args=hide_args(server.args) if change.args is None else change.args,
            env_set=set_values,
            env_kept=kept,
            env_removed=removed,
        ),
    )


def edited_args(change: McpEditServerChange, server: McpServer) -> list[str]:
    """The complete arguments once edited; hidden values take their saved values."""
    if change.args is None:
        return list(server.args)
    return restore_args(change.args, server.args)


def edited_env(change: McpEditServerChange, server: McpServer) -> dict[str, str]:
    """The complete environment once edited; kept variables take their saved values."""
    if change.env is None:
        return dict(server.env)
    return {
        name: server.env[name] if value is None else value
        for name, value in change.env.items()
    }


def check_mcp_selection(change: McpToolSelectionChange, mcp: McpAccess) -> Checked:
    server = require_server(change.server_id, mcp)
    discovered = [tool.name for tool in server.tools]
    unknown = [name for name in change.tools if name not in discovered]
    if unknown:
        raise ProposalRefused(
            f"{server.name} has no discovered tool named {', '.join(unknown)}. "
            f"Its tools: {', '.join(discovered) or 'none'}."
        )
    tools = list(dict.fromkeys(change.tools))
    current = server.selections.get(change.agent, [])
    if set(tools) == set(current):
        raise ProposalRefused(f"{change.agent} already has exactly these tools.")
    return (
        change.model_copy(update={"tools": tools}),
        server_snapshot(server),
        McpSelectionPreview(
            server_name=server.name,
            agent=change.agent,
            current=current,
            proposed=tools,
        ),
    )


def terminal_look(terminal: TerminalSettings, fields: Iterable[str]) -> TerminalLook:
    dumped = terminal.model_dump(mode="json")
    return {name: dumped[name] for name in fields}


def updated_terminal(
    terminal: TerminalSettings, change: TerminalAppearanceChange
) -> TerminalSettings:
    return TerminalSettings.model_validate(terminal.model_dump() | change.given())


def check_terminal_appearance(
    change: TerminalAppearanceChange, live: LiveState
) -> Checked:
    if not live.terminal_available:
        raise ProposalRefused(TERMINAL_UNAVAILABLE)
    if change.font_family is not None:
        family = change.font_family.strip()
        if not family:
            raise ProposalRefused("font_family cannot be blank.")
        change = change.model_copy(update={"font_family": family})
    if not change.given():
        raise ProposalRefused(
            "Give at least one of font_family, font_size, bold_weight, bright_bold, "
            "ligatures, colors."
        )
    fields = change.given()
    current = terminal_look(live.settings.terminal, fields)
    proposed = terminal_look(updated_terminal(live.settings.terminal, change), fields)
    if proposed == current:
        raise ProposalRefused("The terminals already look like this.")
    return (
        change,
        TerminalSnapshot(look=current),
        TerminalPreview(current=current, proposed=proposed),
    )


def find_math_symbol(symbols: Sequence[MathSymbol], latex: str) -> MathSymbol | None:
    return next((symbol for symbol in symbols if symbol.latex == latex), None)


def updated_math_symbols(
    symbols: Sequence[MathSymbol],
    change: MathSymbolSetChange | MathSymbolRemoveChange,
) -> list[MathSymbol]:
    match change:
        case MathSymbolSetChange():
            entry = MathSymbol(
                name=change.name, latex=change.latex, aliases=change.aliases
            )
            if any(symbol.latex == entry.latex for symbol in symbols):
                return [
                    entry if symbol.latex == entry.latex else symbol
                    for symbol in symbols
                ]
            if len(symbols) >= MAX_CUSTOM_MATH_SYMBOLS:
                raise ProposalRefused(
                    f"At most {MAX_CUSTOM_MATH_SYMBOLS} custom math symbols can be saved."
                )
            return [*symbols, entry]
        case MathSymbolRemoveChange():
            return [symbol for symbol in symbols if symbol.latex != change.latex]


def check_math_symbol_set(change: MathSymbolSetChange, live: LiveState) -> Checked:
    entry = MathSymbol(name=change.name, latex=change.latex, aliases=change.aliases)
    current = find_math_symbol(live.settings.math_symbols, entry.latex)
    if current == entry:
        raise ProposalRefused(
            f"The custom math symbol {entry.latex!r} already has that name and aliases."
        )
    if current is None and len(live.settings.math_symbols) >= MAX_CUSTOM_MATH_SYMBOLS:
        raise ProposalRefused(
            f"At most {MAX_CUSTOM_MATH_SYMBOLS} custom math symbols can be saved."
        )
    normalized = MathSymbolSetChange(
        type="math_symbol_set",
        name=entry.name,
        latex=entry.latex,
        aliases=entry.aliases,
    )
    return (
        normalized,
        MathSymbolSnapshot(symbol=current),
        MathSymbolPreview(current=current, proposed=entry),
    )


def check_math_symbol_remove(
    change: MathSymbolRemoveChange, live: LiveState
) -> Checked:
    latex = change.latex.strip()
    if not latex:
        raise ProposalRefused("latex cannot be blank.")
    current = find_math_symbol(live.settings.math_symbols, latex)
    if current is None:
        raise ProposalRefused(f"No custom math symbol with LaTeX {latex!r} is saved.")
    normalized = MathSymbolRemoveChange(type="math_symbol_remove", latex=latex)
    return (
        normalized,
        MathSymbolSnapshot(symbol=current),
        MathSymbolPreview(current=current, proposed=None),
    )
