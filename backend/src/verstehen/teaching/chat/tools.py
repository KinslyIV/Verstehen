import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, ValidationError
from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.tools import ToolReturn

from verstehen.store.entries import Entry
from verstehen.store.external_conversations import TranscriptMessage
from verstehen.store.graph import GraphChain, GraphLedger, GraphNode
from verstehen.store.sessions import Session
from verstehen.store.settings import SettingsStore
from verstehen.store.syllabi import FolderSyllabus
from verstehen.teaching.chat.hidden_args import HIDDEN, hide_args
from verstehen.teaching.chat.knowledge_tools import folder_paths, knowledge_tools
from verstehen.teaching.chat.proposals import (
    MCP_UNAVAILABLE,
    SETTINGS_CHANGES,
    LiveState,
    ProposalRefused,
    build_proposal,
)
from verstehen.teaching.chat.schemas import (
    PREPARE_SESSION_TOOL,
    PROPOSE_SETTINGS_TOOL,
    ChatAccountCatalog,
    ChatAccountStatus,
    ChatSearchKeysStatus,
    McpAccess,
    McpServer,
    PreparedProposition,
    PrepareSessionPayload,
)
from verstehen.teaching.chat.session_search import SessionSearch
from verstehen.teaching.chat.syllabus_tools import syllabus_chat_tools
from verstehen.teaching.prompts import (
    PROMPTS_DIR,
    all_segment_agents,
    is_shared_segment,
    read_override,
    source_text,
)
from verstehen.teaching.tool_schema import TeachingToolSchema

LIST_PROMPTS_DESCRIPTION = (
    "List every prompt segment across teacher, prober, practice, chat, code, extraction, shared, and side-chat, "
    "showing its path, which agent(s) compose it, whether an override file exists on disk, and "
    "whether the override switch is currently active."
)
READ_PROMPT_DESCRIPTION = (
    "Read one prompt segment by path (from list_prompts): returns the shipped default text, "
    "the saved override text (if any), and which version is currently active."
)
READ_SETTINGS_DESCRIPTION = (
    "Read Verstehen's current non-secret settings (models, quizzing, compaction_limit, tools, "
    "search_engine, graph, agent, background, file_access, worker_request_concurrency, "
    "demo_browser, math_symbols, file_access_error), plus safe account status (id, label, kind, usable), "
    "search-key configured booleans (tavily, brave), and model_catalog: each account's saved "
    "models with their thinking levels, for proposing model slots. Never exposes secrets or tokens."
)
READ_APP_GUIDE_DESCRIPTION = (
    "Read Verstehen's bundled feature and settings reference guide. Omit section to list all "
    "available sections, or pass section to read that section's markdown."
)
PREPARE_SESSION_DESCRIPTION = (
    "Prepare a 1-click Launch Card for a new Teaching ('teach') or Practice ('practice') "
    "session. Writes nothing and runs no turn now; the learner clicks Start on the rendered "
    "card to create the clean session and start the Prober or Practitioner with opening_prompt."
)
PROPOSE_SETTINGS_DESCRIPTION = (
    "Show an Apply/Dismiss card. Use each type's fields from the instructions."
)
STRING_LIST = {"type": "array", "items": {"type": "string"}}
CHANGE_FIELDS = {
    "type": {"type": "string"},
    "setting": {"type": "string"},
    "value": {"type": ["boolean", "integer", "string", "null"]},
    "slot": {"type": "string"},
    "account": {"type": "string"},
    "model": {"type": "string"},
    "thinking_level": {"type": ["string", "null"]},
    "path": {"type": "string"},
    "text": {"type": "string"},
    "enabled": {"type": "boolean"},
    "folder_id": {"type": "string"},
    "instructions": {"type": "string"},
    "name": {"type": "string"},
    "command": {"type": ["string", "null"]},
    "args": {**STRING_LIST, "type": ["array", "null"]},
    "env": {"type": ["object", "null"]},
    "server_id": {"type": "string"},
    "agent": {"type": "string"},
    "tools": STRING_LIST,
    "font_family": {"type": "string"},
    "font_size": {"type": "integer"},
    "bold_weight": {"type": "integer"},
    "bright_bold": {"type": "boolean"},
    "ligatures": {"type": "boolean"},
    "colors": {
        "type": ["object", "null"],
        "properties": {"palette": STRING_LIST},
        "additionalProperties": {"type": "string"},
    },
    "latex": {"type": "string"},
    "aliases": STRING_LIST,
}
READ_MCP_SERVERS_DESCRIPTION = (
    "Read the saved MCP servers (desktop app only): id, name, command, arguments "
    f"(secret values show as {HIDDEN}), environment variable names (never their values), "
    "discovered tools (with descriptions only for tools selected for some agent), and "
    "the tools selected for each agent."
)


def _parse_guide_sections(markdown: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    matches = list(re.finditer(r"^##\s+(.+?)\s*$", markdown, flags=re.MULTILINE))
    for i, match in enumerate(matches):
        heading = match.group(1).strip()
        start = match.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(markdown)
        sections[heading] = markdown[start:end].strip()
    return sections


def _mcp_tool_listing(server: McpServer) -> list[dict[str, str]]:
    selected = {name for names in server.selections.values() for name in names}
    return [
        tool.model_dump() if tool.name in selected else {"name": tool.name}
        for tool in server.tools
    ]


async def no_mcp_access() -> None:
    return None


async def no_syllabus(_folder_id: str) -> FolderSyllabus | None:
    return None


async def no_syllabus_ids() -> list[str]:
    return []


async def chat_tools(
    *,
    settings_store: SettingsStore,
    data_dir: Path,
    prompt_edit_lock: asyncio.Lock,
    read_sessions: Callable[[], Awaitable[list[Session]]],
    read_session_by_id: Callable[[str], Awaitable[Session | None]],
    read_entries: Callable[[str], Awaitable[list[Entry]]],
    read_ledger: Callable[[], Awaitable[GraphLedger]],
    derive_graph: Callable[[GraphLedger], tuple[list[GraphNode], list[GraphChain]]],
    read_accounts_status: Callable[[], Awaitable[Sequence[ChatAccountStatus]]],
    read_search_keys_status: Callable[[], Awaitable[ChatSearchKeysStatus]],
    read_catalog: Callable[[], Awaitable[Sequence[ChatAccountCatalog]]],
    max_proposition_picks: int,
    read_mcp_access: Callable[[], Awaitable[McpAccess | None]] = no_mcp_access,
    read_syllabus: Callable[[str], Awaitable[FolderSyllabus | None]] = no_syllabus,
    list_syllabus_folder_ids: Callable[[], Awaitable[list[str]]] = no_syllabus_ids,
    terminal_available: bool = False,
    read_code_messages: Callable[[str], Awaitable[list[TranscriptMessage]]]
    | None = None,
    session_search: SessionSearch | None = None,
) -> tuple[Tool[None], ...]:
    """Build the Chat agent's inspection, session-preparation, and proposal tools; none writes."""
    mcp_running = await read_mcp_access() is not None

    async def list_prompts() -> str:
        async with prompt_edit_lock:
            switches = await settings_store.get("agent.prompts")
            switch_map = switches if isinstance(switches, dict) else {}
            segment_agents = all_segment_agents()

            def build() -> dict[str, object]:
                rows = []
                for path, agents in segment_agents.items():
                    override = read_override(data_dir, path)
                    has_override = override is not None
                    enabled = bool(
                        switch_map.get(path) is True
                        and has_override
                        and (
                            not path.startswith("extraction/")
                            or (override is not None and override.strip())
                        )
                    )
                    rows.append(
                        {
                            "path": path,
                            "agents": agents,
                            "shared": is_shared_segment(path),
                            "has_override": has_override,
                            "override_active": enabled,
                            "active_version": "override" if enabled else "default",
                        }
                    )
                return {
                    "note": (
                        "Settings → Prompts in the UI edits Teacher, Prober, Practice, Chat, Side Chat, Code "
                        "(desktop app only), Extraction, and Shared segments."
                    ),
                    "segments": rows,
                }

            result = await asyncio.to_thread(build)
        return json.dumps(result, ensure_ascii=False, indent=2)

    async def read_prompt(
        path: Annotated[
            str,
            Field(
                min_length=1,
                description="Prompt segment path from list_prompts (e.g. 'teacher/20-teaching.md' or 'system-prompt.md').",
            ),
        ],
    ) -> str:
        known = all_segment_agents()
        cleaned = path.strip()
        if cleaned not in known:
            raise ToolFailed(
                f"Unknown prompt segment path: {cleaned!r}. Call list_prompts for valid segment paths."
            )
        async with prompt_edit_lock:
            switches = await settings_store.get("agent.prompts")
            switch_map = switches if isinstance(switches, dict) else {}

            def load() -> dict[str, object]:
                default_text = source_text(cleaned)
                override_text = read_override(data_dir, cleaned)
                enabled = bool(
                    switch_map.get(cleaned) is True
                    and override_text is not None
                    and (not cleaned.startswith("extraction/") or override_text.strip())
                )
                return {
                    "path": cleaned,
                    "agents": known[cleaned],
                    "shared": is_shared_segment(cleaned),
                    "active_version": "override" if enabled else "default",
                    "override_active": enabled,
                    "source_text": default_text,
                    "override_text": override_text,
                }

            payload = await asyncio.to_thread(load)
        return json.dumps(payload, ensure_ascii=False, indent=2)

    async def read_settings() -> str:
        (
            settings,
            file_access_error,
        ) = await settings_store.read_with_file_access_status()
        accounts = await read_accounts_status()
        search_keys = await read_search_keys_status()
        dumped: dict[str, object] = settings.model_dump(mode="json")
        dumped["file_access_error"] = file_access_error
        dumped["accounts"] = [acc.model_dump(mode="json") for acc in accounts]
        dumped["search_keys"] = search_keys.model_dump(mode="json")
        dumped["model_catalog"] = [
            entry.model_dump(mode="json") for entry in await read_catalog()
        ]
        return json.dumps(dumped, ensure_ascii=False, indent=2)

    async def read_app_guide(
        section: Annotated[
            str | None,
            Field(
                description="Optional section slug (e.g. 'overview', 'settings-lesson', 'knowledge-graph'). Omit to list all sections."
            ),
        ] = None,
    ) -> str:
        guide_path = PROMPTS_DIR / "chat" / "guide.md"
        try:
            markdown = await asyncio.to_thread(guide_path.read_text, encoding="utf-8")
        except OSError as error:
            raise ToolFailed(f"App guide could not be read: {error}") from error
        sections = _parse_guide_sections(markdown)
        if section is None or not section.strip():
            return json.dumps(
                {
                    "sections": list(sections.keys()),
                    "hint": "Call read_app_guide(section='<name>') to read a section, or section='all' for the full guide.",
                },
                ensure_ascii=False,
                indent=2,
            )
        query = section.strip().lower()
        if query == "all":
            return markdown
        for key, content in sections.items():
            if key.lower() == query:
                return content
        for key, content in sections.items():
            if query in key.lower():
                return content
        raise ToolFailed(
            f"Unknown guide section {section!r}. Available sections: {', '.join(sections.keys())}"
        )

    async def prepare_session(
        opening_prompt: Annotated[
            str,
            Field(
                min_length=1,
                description="The opening learner message that will start the new Teaching (Prober) or Practice (Practitioner) session when the user clicks Start.",
            ),
        ],
        kind: Annotated[
            Literal["teach", "practice"],
            Field(
                description="Target session kind: 'teach' (Prober → Teacher) or 'practice' (Practitioner). Defaults to 'teach'."
            ),
        ] = "teach",
        title: Annotated[
            str | None,
            Field(description="Optional concise title for the new session."),
        ] = None,
        folder_id: Annotated[
            str | None,
            Field(
                description="Optional folder ID (from list_sessions_and_folders) to place the new session into."
            ),
        ] = None,
        proposition_ids: Annotated[
            list[str] | None,
            Field(
                description="Optional list of knowledge-graph proposition IDs (from list_graph_nodes) to seed the session's Graph context."
            ),
        ] = None,
    ) -> ToolReturn[str]:
        prompt_text = opening_prompt.strip()
        if not prompt_text:
            raise ToolFailed("opening_prompt must be a non-empty string.")
        clean_title = (
            title.strip() if isinstance(title, str) and title.strip() else None
        )

        ledger: GraphLedger | None = None
        clean_folder_id: str | None = None
        folder_name: str | None = None
        if folder_id is not None and folder_id.strip():
            clean_folder_id = folder_id.strip()
            ledger = await read_ledger()
            paths = folder_paths(ledger.organization)
            if clean_folder_id not in paths:
                raise ToolFailed(
                    f"Unknown folder_id: {clean_folder_id!r}. Call list_sessions_and_folders for valid folder IDs."
                )
            folder_name = paths[clean_folder_id]

        resolved_props: list[PreparedProposition] = []
        if proposition_ids:
            if ledger is None:
                ledger = await read_ledger()
            nodes, _ = derive_graph(ledger)
            nodes_by_id = {n.id: n for n in nodes}
            seen_ids: set[str] = set()
            unknown: list[str] = []
            for raw_id in proposition_ids:
                clean_id = raw_id.strip()
                n = nodes_by_id.get(clean_id)
                if n is None:
                    unknown.append(raw_id)
                elif n.id not in seen_ids:
                    seen_ids.add(n.id)
                    resolved_props.append(
                        PreparedProposition(id=n.id, name=n.name, statement=n.statement)
                    )
            if unknown:
                raise ToolFailed(
                    f"Unknown proposition_ids: {unknown}. Call list_graph_nodes to find valid proposition IDs."
                )
            if len(resolved_props) > max_proposition_picks:
                raise ToolFailed(
                    f"Too many proposition_ids ({len(resolved_props)}); at most {max_proposition_picks} unique propositions can seed a session's Graph context."
                )

        payload = PrepareSessionPayload(
            kind=kind,
            title=clean_title,
            opening_prompt=prompt_text,
            folder_id=clean_folder_id,
            folder_name=folder_name,
            propositions=resolved_props,
        )
        label = "Teaching" if kind == "teach" else "Practice"
        ack = (
            f"Launch card prepared for a new {label} session. The learner can click "
            f"'Start {kind} →' on the card to create the session and begin."
        )
        return ToolReturn(ack, metadata=payload.model_dump(mode="json"))

    async def read_mcp_servers() -> str:
        mcp = await read_mcp_access()
        if mcp is None:
            raise ToolFailed(MCP_UNAVAILABLE)
        servers = [
            {
                "id": server.id,
                "name": server.name,
                "command": server.command,
                "args": hide_args(server.args),
                "env_names": sorted(server.env),
                "tools": _mcp_tool_listing(server),
                "selections": server.selections,
            }
            for server in mcp.servers.values()
        ]
        return json.dumps({"servers": servers}, ensure_ascii=False, indent=2)

    async def propose_settings_change(
        items: Annotated[
            list[dict[str, Any]],
            Field(
                min_length=1,
                json_schema_extra={
                    "items": {
                        "type": "object",
                        "properties": CHANGE_FIELDS,
                        "required": ["type"],
                    }
                },
            ),
        ],
        summary: Annotated[str, Field(min_length=1)],
    ) -> ToolReturn[str]:
        if not summary.strip():
            raise ToolFailed("summary must be a non-empty string.")
        try:
            parsed_items = SETTINGS_CHANGES.validate_python(items)
        except ValidationError as error:
            raise ToolFailed(f"Invalid proposal items: {error}") from error
        settings = await settings_store.read()
        catalog = await read_catalog()
        mcp = await read_mcp_access()
        ledger = await read_ledger()
        async with prompt_edit_lock:
            switches = await settings_store.get("agent.prompts")
            live = LiveState(
                settings=settings,
                prompt_switches=switches if isinstance(switches, dict) else {},
                data_dir=data_dir,
                catalog=catalog,
                mcp=mcp,
                terminal_available=terminal_available,
                organization=ledger.organization,
            )
            try:
                proposal = await asyncio.to_thread(
                    build_proposal, parsed_items, summary.strip(), live
                )
            except ProposalRefused as error:
                raise ToolFailed(str(error)) from error
        ack = (
            "Proposal card shown to the learner. Nothing has changed: a change happens only "
            "if the learner applies it, and a later message tells you the outcome."
        )
        return ToolReturn(ack, metadata=proposal.model_dump(mode="json"))

    mcp_tools = (
        Tool(
            read_mcp_servers,
            description=READ_MCP_SERVERS_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
    )
    return (
        Tool(
            list_prompts,
            description=LIST_PROMPTS_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        Tool(
            read_prompt,
            description=READ_PROMPT_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        Tool(
            read_settings,
            description=READ_SETTINGS_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        *knowledge_tools(
            read_sessions=read_sessions,
            read_session_by_id=read_session_by_id,
            read_entries=read_entries,
            read_ledger=read_ledger,
            derive_graph=derive_graph,
            read_code_messages=read_code_messages,
            session_search=session_search,
        ),
        *syllabus_chat_tools(
            read_ledger=read_ledger,
            read_syllabus=read_syllabus,
            list_syllabus_folder_ids=list_syllabus_folder_ids,
        ),
        Tool(
            read_app_guide,
            description=READ_APP_GUIDE_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        Tool(
            prepare_session,
            name=PREPARE_SESSION_TOOL,
            description=PREPARE_SESSION_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        *(mcp_tools if mcp_running else ()),
        Tool(
            propose_settings_change,
            name=PROPOSE_SETTINGS_TOOL,
            description=PROPOSE_SETTINGS_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
    )
