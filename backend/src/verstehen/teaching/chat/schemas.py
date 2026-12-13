from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai.settings import ThinkingEffort

from verstehen.store.sessions import SessionKind

PREPARE_SESSION_TOOL = "prepare_session"
PROPOSE_SETTINGS_TOOL = "propose_settings_change"
McpAgent = Literal["prober", "teacher", "practice", "chat"]


class ChatAccountStatus(BaseModel):
    id: str
    label: str
    kind: str
    usable: bool


class ChatSearchKeysStatus(BaseModel):
    tavily: bool
    brave: bool
    effective_engine: Literal["native", "tavily", "brave"] | None = None


class ChatCatalogModel(BaseModel):
    id: str
    name: str
    thinking_levels: list[ThinkingEffort] = Field(default_factory=list)
    default_thinking_level: ThinkingEffort | None = None
    accepts_images: bool = False


class ChatAccountCatalog(BaseModel):
    """One account's models as last saved by a catalog refresh."""

    account_id: str
    label: str
    usable: bool
    models: list[ChatCatalogModel]
    session_kinds: list[SessionKind] | None = None


class McpTool(BaseModel):
    name: str
    description: str = ""


class McpDraft(BaseModel):
    name: str
    command: str
    args: list[str]
    env: dict[str, str] = Field(repr=False)
    tools: list[McpTool] = Field(default_factory=list)
    selections: dict[McpAgent, list[str]] = Field(default_factory=dict)


class McpServer(McpDraft):
    """A saved MCP server. `env` values must never reach the model."""

    id: str


@dataclass(frozen=True)
class McpAccess:
    """The enabled MCP Servers plugin's saved servers and its own validation of a draft.
    `check_draft` raises `ValueError` with a message that never echoes the input.
    """

    servers: dict[str, McpServer]
    check_draft: Callable[[McpDraft], None]


class PreparedProposition(BaseModel):
    id: str
    name: str
    statement: str


class PrepareSessionPayload(BaseModel):
    kind: Literal["teach", "practice"] = "teach"
    title: str | None = None
    opening_prompt: str
    folder_id: str | None = None
    folder_name: str | None = None
    propositions: list[PreparedProposition] = Field(default_factory=list)
