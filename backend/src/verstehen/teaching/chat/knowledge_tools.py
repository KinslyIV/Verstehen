import asyncio
import inspect
import json
from collections.abc import Awaitable, Callable, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import Field
from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.messages import BinaryContent, ToolReturn

from verstehen.store.code_projects import CodeProject, resolve_code_project
from verstehen.store.code_sessions import CodeSession
from verstehen.store.entries import Entry
from verstehen.store.external_conversations import TranscriptMessage
from verstehen.store.graph import GraphChain, GraphLedger, GraphNode, SourceOrganization
from verstehen.store.session_files import AttachedFileItem
from verstehen.store.sessions import Session
from verstehen.store.syllabi import FolderSyllabus
from verstehen.teaching.chat.dynamic_mcp import OfferTools, offering_mcp_server
from verstehen.teaching.chat.session_search import SessionSearch, session_search_tool
from verstehen.teaching.chat.transcript import (
    DEFAULT_TRANSCRIPT_LIMIT,
    MAX_TRANSCRIPT_LIMIT,
    code_item,
    format_session_transcript,
    format_transcript_items,
)
from verstehen.teaching.files.tools import LIST_ANY_ATTACHED_FILES_DESCRIPTION
from verstehen.teaching.practice.healing import resolve_target_id
from verstehen.teaching.tool_schema import TeachingToolSchema

if TYPE_CHECKING:
    from mcp.server.mcpserver import MCPServer

LIST_SESSIONS_AND_FOLDERS_DESCRIPTION = (
    "List the folder hierarchy (including each folder's saved instructions when set) and sessions, "
    "optionally filtered by session kind ('teach', 'practice', 'chat', 'code') or folder_id "
    "(includes sessions in that folder subtree)."
)
LIST_GRAPH_NODES_DESCRIPTION = (
    "Search and list propositions in the learner's knowledge graph, optionally filtered by "
    "case-insensitive substring query (across name, statement, and aliases), provenance "
    "session_id, or folder_id subtree, with limit (default 50, max 100) and offset pagination."
)
READ_GRAPH_NODE_DESCRIPTION = (
    "Read one knowledge-graph proposition by node_id (or exact name): full statement, aliases, "
    "created_at, resolved provenance sources (sessions or imported notes files), and connected "
    "reasoning chains (premises and conclusions)."
)
READ_SESSION_DESCRIPTION = (
    "Read a paginated, human-readable transcript of a session by session_id (user messages, "
    "assistant prose, questions and answers, practice problems/thinking/conclusions, plans, "
    "and compaction markers; Code sessions hold only user and assistant prose), with offset "
    "(default 0) and limit (default 30, max 50)."
)
READ_FOLDER_SYLLABUS_TOOL = "read_folder_syllabus"
READ_FOLDER_SYLLABUS_DESCRIPTION = (
    "Read a sidebar folder's syllabus (blocks, objectives, prerequisites, status, "
    "linked sessions/concepts, and coverage). Omit folder_id to list all folders "
    "and whether each has a syllabus."
)
GET_CURRENT_SESSION_DESCRIPTION = (
    "Find the Verstehen Code session of this project: its session_id, title, project folder, "
    "sidebar folder and that folder's instructions, whether it has a syllabus, and attached "
    "files. Returns linked: false when no Code session matches. Read-only; creates nothing."
)


@dataclass(frozen=True)
class McpRequestContext:
    """Who is calling the MCP server: an embedded pane's session, or a local client's folder."""

    session_id: str | None = None
    cwd: str | None = None


current_mcp_context: ContextVar[McpRequestContext] = ContextVar(
    "current_mcp_context", default=McpRequestContext()
)


def folder_paths(org: SourceOrganization) -> dict[str, str]:
    by_id = {f.id: f for f in org.folders}
    paths: dict[str, str] = {}
    for folder in org.folders:
        parts = [folder.name]
        seen = {folder.id}
        parent = folder.parent_id
        while parent and parent in by_id and parent not in seen:
            seen.add(parent)
            parts.append(by_id[parent].name)
            parent = by_id[parent].parent_id
        paths[folder.id] = "/".join(reversed(parts))
    return paths


def folder_subtree(org: SourceOrganization, root_id: str) -> set[str]:
    found = {root_id}
    pending = [root_id]
    while pending:
        current = pending.pop()
        for folder in org.folders:
            if folder.parent_id == current and folder.id not in found:
                found.add(folder.id)
                pending.append(folder.id)
    return found


def nearest_instructions(org: SourceOrganization, folder_id: str) -> str | None:
    """The instructions of the folder, or else of its closest parent that has any."""
    by_id = {f.id: f for f in org.folders}
    seen: set[str] = set()
    current: str | None = folder_id
    while current in by_id and current not in seen:
        seen.add(current)
        folder = by_id[current]
        if folder.instructions and folder.instructions.strip():
            return folder.instructions
        current = folder.parent_id
    return None


def folder_syllabus_tool(
    *,
    read_ledger: Callable[[], Awaitable[GraphLedger]],
    read_syllabus: Callable[[str], Awaitable[FolderSyllabus | None]],
    list_syllabus_folder_ids: Callable[[], Awaitable[list[str]]],
) -> Tool[None]:
    """The read-only syllabus tool of the Chat agent and of the Code agents' MCP server."""

    async def read_folder_syllabus(
        folder_id: Annotated[
            str | None,
            Field(
                description="Sidebar folder ID to inspect. Omit to list all folders and which ones have a syllabus."
            ),
        ] = None,
    ) -> str:
        ledger = await read_ledger()
        paths = folder_paths(ledger.organization)
        if folder_id is None or not folder_id.strip():
            with_syllabus = set(await list_syllabus_folder_ids())
            return json.dumps(
                {
                    "folders": [
                        {
                            "id": folder.id,
                            "name": folder.name,
                            "path": paths.get(folder.id, folder.name),
                            "has_syllabus": folder.id in with_syllabus,
                        }
                        for folder in ledger.organization.folders
                    ]
                },
                ensure_ascii=False,
                indent=2,
            )
        clean_id = folder_id.strip()
        if clean_id not in paths:
            raise ToolFailed(
                f"Unknown folder_id: {clean_id!r}. Call read_folder_syllabus without folder_id to list valid folders."
            )
        syllabus = await read_syllabus(clean_id)
        return json.dumps(
            {
                "folder_id": clean_id,
                "folder_name": paths[clean_id],
                "syllabus": syllabus.model_dump(mode="json") if syllabus else None,
            },
            ensure_ascii=False,
            indent=2,
        )

    return Tool(
        read_folder_syllabus,
        name=READ_FOLDER_SYLLABUS_TOOL,
        description=READ_FOLDER_SYLLABUS_DESCRIPTION,
        schema_generator=TeachingToolSchema,
    )


def knowledge_tools(
    *,
    read_sessions: Callable[[], Awaitable[list[Session]]],
    read_session_by_id: Callable[[str], Awaitable[Session | None]],
    read_entries: Callable[[str], Awaitable[list[Entry]]],
    read_ledger: Callable[[], Awaitable[GraphLedger]],
    derive_graph: Callable[[GraphLedger], tuple[list[GraphNode], list[GraphChain]]],
    read_code_messages: Callable[[str], Awaitable[list[TranscriptMessage]]]
    | None = None,
    session_search: SessionSearch | None = None,
) -> tuple[Tool[None], ...]:
    """The read-only knowledge-base tools of the Chat agent and of the Code agents' MCP server."""

    async def list_sessions_and_folders(
        kind: Annotated[
            Literal["teach", "practice", "chat", "code"] | None,
            Field(
                description="Optional filter by session kind ('teach', 'practice', 'chat', or 'code')."
            ),
        ] = None,
        folder_id: Annotated[
            str | None,
            Field(
                description="Optional folder ID to filter sessions within that folder and its subfolders."
            ),
        ] = None,
    ) -> str:
        sessions = await read_sessions()
        ledger = await read_ledger()
        org = ledger.organization
        paths = folder_paths(org)
        subtree: set[str] | None = None
        if folder_id is not None and folder_id.strip():
            target_folder = folder_id.strip()
            if target_folder not in paths:
                raise ToolFailed(
                    f"Unknown folder_id: {target_folder!r}. Call list_sessions_and_folders without folder_id to see valid folders."
                )
            subtree = folder_subtree(org, target_folder)

        folders_out = [
            {
                "id": f.id,
                "name": f.name,
                "parent_id": f.parent_id,
                "path": paths.get(f.id, f.name),
                **(
                    {"instructions": f.instructions}
                    if f.instructions is not None
                    else {}
                ),
            }
            for f in org.folders
            if subtree is None or f.id in subtree
        ]
        sessions_out = []
        for s in sessions:
            if kind is not None and s.kind != kind:
                continue
            placement = org.placements.get(s.id)
            s_folder = placement.folder_id if placement else None
            if s_folder is not None and s_folder not in paths:
                s_folder = None
            if subtree is not None and s_folder not in subtree:
                continue
            sessions_out.append(
                {
                    "id": s.id,
                    "title": s.title,
                    "kind": s.kind,
                    "folder_id": s_folder,
                    "folder_path": paths.get(s_folder) if s_folder else None,
                    "created_at": s.created_at.isoformat(),
                    "updated_at": s.updated_at.isoformat(),
                    "model": (
                        s.model_pick.model_dump(mode="json")
                        if s.model_pick is not None
                        else None
                    ),
                }
            )
        return json.dumps(
            {
                "folders": folders_out,
                "sessions": sessions_out,
                "total_sessions": len(sessions_out),
            },
            ensure_ascii=False,
            indent=2,
        )

    async def list_graph_nodes(
        query: Annotated[
            str | None,
            Field(
                description="Optional case-insensitive substring filter across node name, statement, and aliases."
            ),
        ] = None,
        session_id: Annotated[
            str | None,
            Field(
                description="Optional source/session ID filter (matches nodes whose provenance includes this session or notes source)."
            ),
        ] = None,
        folder_id: Annotated[
            str | None,
            Field(
                description="Optional folder ID filter (matches nodes whose provenance source is placed inside this folder subtree)."
            ),
        ] = None,
        limit: Annotated[
            int,
            Field(
                ge=1,
                le=100,
                description="Maximum number of nodes to return (default 50, max 100).",
            ),
        ] = 50,
        offset: Annotated[
            int,
            Field(ge=0, description="Pagination offset (default 0)."),
        ] = 0,
    ) -> str:
        ledger = await read_ledger()
        sessions = await read_sessions()
        org = ledger.organization
        paths = folder_paths(org)
        subtree: set[str] | None = None
        if folder_id is not None and folder_id.strip():
            target_folder = folder_id.strip()
            if target_folder not in paths:
                raise ToolFailed(
                    f"Unknown folder_id: {target_folder!r}. Call list_sessions_and_folders to see valid folders."
                )
            subtree = folder_subtree(org, target_folder)

        sessions_by_id = {s.id: s for s in sessions}
        sources_by_id = {src.id: src for src in ledger.sources}
        nodes, _ = derive_graph(ledger)
        q = query.strip().lower() if query and query.strip() else None
        sid_filter = session_id.strip() if session_id and session_id.strip() else None

        matched: list[dict[str, object]] = []
        for node in nodes:
            prov_ids = [p.session_id for p in node.provenance]
            if sid_filter is not None and sid_filter not in prov_ids:
                continue
            if subtree is not None:
                in_subtree = any(
                    (pl := org.placements.get(pid)) is not None
                    and pl.folder_id in subtree
                    for pid in prov_ids
                )
                if not in_subtree:
                    continue
            if q is not None:
                haystack = [node.name.lower(), node.statement.lower()] + [
                    a.lower() for a in node.aliases
                ]
                if not any(q in text for text in haystack):
                    continue
            birth_id = prov_ids[0] if prov_ids else None
            birth_title: str | None = None
            birth_folder_path: str | None = None
            if birth_id:
                if birth_id in sessions_by_id:
                    birth_title = sessions_by_id[birth_id].title
                elif birth_id in sources_by_id:
                    birth_title = sources_by_id[birth_id].file_path
                pl = org.placements.get(birth_id)
                if pl and pl.folder_id in paths:
                    birth_folder_path = paths[pl.folder_id]
            preview = (
                node.statement[:160] + "…"
                if len(node.statement) > 160
                else node.statement
            )
            matched.append(
                {
                    "id": node.id,
                    "name": node.name,
                    "statement_preview": preview,
                    "birth_source_id": birth_id,
                    "birth_source_title": birth_title,
                    "birth_folder_path": birth_folder_path,
                }
            )

        total = len(matched)
        clamped_limit = max(1, min(limit, 100))
        start = max(0, offset)
        page = matched[start : start + clamped_limit]
        next_offset = start + len(page) if start + len(page) < total else None
        return json.dumps(
            {
                "total": total,
                "offset": start,
                "limit": clamped_limit,
                "returned": len(page),
                "next_offset": next_offset,
                "nodes": page,
            },
            ensure_ascii=False,
            indent=2,
        )

    async def read_graph_node(
        node_id: Annotated[
            str,
            Field(
                min_length=1,
                description="Proposition ID (or exact proposition name) from list_graph_nodes.",
            ),
        ],
    ) -> str:
        ledger = await read_ledger()
        sessions = await read_sessions()
        nodes, chains = derive_graph(ledger)
        target_id = resolve_target_id(node_id, nodes)
        if target_id is None:
            raise ToolFailed(
                f"Unknown graph node: {node_id!r}. Call list_graph_nodes to search valid proposition IDs."
            )
        nodes_by_id = {n.id: n for n in nodes}
        node = nodes_by_id[target_id]
        sessions_by_id = {s.id: s for s in sessions}
        sources_by_id = {src.id: src for src in ledger.sources}
        paths = folder_paths(ledger.organization)

        provenance_list: list[dict[str, object]] = []
        seen_sources: set[str] = set()
        for point in node.provenance:
            sid = point.session_id
            if sid in seen_sources:
                continue
            seen_sources.add(sid)
            pl = ledger.organization.placements.get(sid)
            folder_path = (
                paths.get(pl.folder_id) if pl and pl.folder_id in paths else None
            )
            if sid in sessions_by_id:
                s = sessions_by_id[sid]
                provenance_list.append(
                    {
                        "source_id": sid,
                        "source_type": "session",
                        "title": s.title,
                        "session_kind": s.kind,
                        "folder_path": folder_path,
                    }
                )
            elif sid in sources_by_id:
                src = sources_by_id[sid]
                provenance_list.append(
                    {
                        "source_id": sid,
                        "source_type": "notes",
                        "file_path": src.file_path,
                        "folder_path": folder_path,
                    }
                )
            else:
                provenance_list.append(
                    {
                        "source_id": sid,
                        "source_type": "missing",
                        "folder_path": folder_path,
                    }
                )

        connected_chains: list[dict[str, object]] = []
        for chain in chains:
            if node.id == chain.conclusion or node.id in chain.premises:
                connected_chains.append(
                    {
                        "id": chain.id,
                        "role": (
                            "conclusion" if node.id == chain.conclusion else "premise"
                        ),
                        "premises": [
                            {
                                "id": pid,
                                "name": (
                                    nodes_by_id[pid].name if pid in nodes_by_id else pid
                                ),
                            }
                            for pid in chain.premises
                        ],
                        "conclusion": {
                            "id": chain.conclusion,
                            "name": (
                                nodes_by_id[chain.conclusion].name
                                if chain.conclusion in nodes_by_id
                                else chain.conclusion
                            ),
                        },
                    }
                )

        return json.dumps(
            {
                "id": node.id,
                "name": node.name,
                "statement": node.statement,
                "aliases": node.aliases,
                "created_at": node.created_at,
                "provenance": provenance_list,
                "chains": connected_chains,
            },
            ensure_ascii=False,
            indent=2,
        )

    async def read_session(
        session_id: Annotated[
            str,
            Field(
                min_length=1,
                description="The session ID to read (from list_sessions_and_folders).",
            ),
        ],
        offset: Annotated[
            int,
            Field(ge=0, description="Item offset for pagination (default 0)."),
        ] = 0,
        limit: Annotated[
            int,
            Field(
                ge=1,
                le=MAX_TRANSCRIPT_LIMIT,
                description="Maximum conversation items to return (default 30, max 50).",
            ),
        ] = DEFAULT_TRANSCRIPT_LIMIT,
    ) -> ToolReturn[str]:
        cleaned = session_id.strip()
        session = await read_session_by_id(cleaned)
        if session is None:
            raise ToolFailed(
                f"Unknown session_id: {cleaned!r}. Call list_sessions_and_folders for valid session IDs."
            )
        if session.kind == "code" and read_code_messages is not None:
            text = format_transcript_items(
                [code_item(m) for m in await read_code_messages(cleaned)],
                offset=offset,
                limit=limit,
                session_id=session.id,
                title=session.title,
                kind=session.kind,
            )
        else:
            text = format_session_transcript(
                await read_entries(cleaned),
                offset=offset,
                limit=limit,
                session_id=session.id,
                title=session.title,
                kind=session.kind,
            )
        local_only = session.kind == "code"
        return ToolReturn(text, metadata={"local_only": True} if local_only else None)

    return (
        Tool(
            list_sessions_and_folders,
            description=LIST_SESSIONS_AND_FOLDERS_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        Tool(
            list_graph_nodes,
            description=LIST_GRAPH_NODES_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        Tool(
            read_graph_node,
            description=READ_GRAPH_NODE_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        Tool(
            read_session,
            description=READ_SESSION_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        *((session_search_tool(session_search),) if session_search else ()),
    )


def code_session_tools(
    *,
    read_session_by_id: Callable[[str], Awaitable[Session | None]],
    read_ledger: Callable[[], Awaitable[GraphLedger]],
    find_project_session: Callable[[CodeProject], Awaitable[str | None]],
    read_code_session: Callable[[str], Awaitable[CodeSession | None]],
    read_attached_files: Callable[[str], Awaitable[list[AttachedFileItem]]],
    list_syllabus_folder_ids: Callable[[], Awaitable[list[str]]],
) -> tuple[Tool[None], ...]:
    """The tools about the calling Code agent's own session; only the MCP server has them."""

    async def current_session(cwd: str | None) -> Session | dict[str, object]:
        """The caller's Code session, or the answer that says why none is linked."""
        context = current_mcp_context.get()
        if cwd is None and context.session_id is not None:
            session = await read_session_by_id(context.session_id)
            return session or {
                "linked": False,
                "reason": "The embedded pane's session no longer exists.",
            }
        folder = context.cwd if cwd is None else cwd
        if folder is None:
            return {
                "linked": False,
                "reason": "No current project directory or embedded session context is available.",
            }
        path = Path(folder)
        if not path.is_absolute() or not await asyncio.to_thread(path.is_dir):
            reason = (
                f"cwd must be an absolute path to an existing directory: {folder!r}"
            )
            if cwd is not None:
                raise ToolFailed(reason)
            return {"linked": False, "reason": reason}
        project = await asyncio.to_thread(resolve_code_project, path)
        session_id = await find_project_session(project)
        session = await read_session_by_id(session_id) if session_id else None
        return session or {
            "linked": False,
            "cwd": str(await asyncio.to_thread(path.resolve)),
            "project_kind": project.kind,
            "project_path": str(project.path),
        }

    async def attached_files(session_id: str) -> list[dict[str, object]]:
        return [
            item.model_dump(mode="json", exclude_none=True)
            for item in await read_attached_files(session_id)
        ]

    async def get_current_session(
        cwd: Annotated[
            str | None,
            Field(
                description="Absolute project directory. Default: the project or pane this agent runs in."
            ),
        ] = None,
    ) -> str:
        session = await current_session(cwd)
        if isinstance(session, dict):
            return json.dumps(session, ensure_ascii=False, indent=2)
        code_session = await read_code_session(session.id)
        org = (await read_ledger()).organization
        paths = folder_paths(org)
        placement = org.placements.get(session.id)
        folder_id = placement.folder_id if placement else None
        if folder_id not in paths:
            folder_id = None
        return json.dumps(
            {
                "linked": True,
                "session_id": session.id,
                "title": session.title,
                "project_folder": code_session.folder if code_session else None,
                "folder_id": folder_id,
                "folder_path": paths[folder_id] if folder_id else None,
                "folder_instructions": nearest_instructions(org, folder_id)
                if folder_id
                else None,
                "has_syllabus": folder_id in await list_syllabus_folder_ids(),
                "attached_files": await attached_files(session.id),
            },
            ensure_ascii=False,
            indent=2,
        )

    async def list_attached_files(
        session_id: Annotated[
            str | None,
            Field(description="Session to inspect. Default: the current session."),
        ] = None,
    ) -> str:
        target = (session_id or "").strip()
        if not target:
            session = await current_session(None)
            if isinstance(session, dict):
                return json.dumps(
                    {
                        "session_id": None,
                        "files": [],
                        "note": "No Verstehen Code session is linked to this directory yet.",
                    }
                )
            target = session.id
        elif await read_session_by_id(target) is None:
            raise ToolFailed(
                f"Unknown session_id: {target!r}. Call list_sessions_and_folders for valid session IDs."
            )
        return json.dumps(
            {"session_id": target, "files": await attached_files(target)},
            ensure_ascii=False,
        )

    return (
        Tool(
            get_current_session,
            description=GET_CURRENT_SESSION_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        Tool(
            list_attached_files,
            description=LIST_ANY_ATTACHED_FILES_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
    )


def mcp_tool_function(
    function: Callable[
        ..., Awaitable[str | ToolReturn[str] | list[str | BinaryContent]]
    ],
) -> Callable[..., Awaitable[object]]:
    """The tool as MCP clients call it: plain text, or text and images for a tool that returns
    both. A `ToolFailed` message reaches them; the SDK hides other exceptions' text.
    """
    from mcp.server.mcpserver import Image
    from mcp.server.mcpserver.exceptions import ToolError

    signature = inspect.signature(function, eval_str=True)
    images = signature.return_annotation == list[str | BinaryContent]

    @wraps(function)
    async def call(*args: object, **kwargs: object) -> object:
        try:
            result = await function(*args, **kwargs)
        except ToolFailed as error:
            raise ToolError(error.message) from error
        if isinstance(result, ToolReturn):
            result = result.return_value
        if isinstance(result, list):
            return [
                Image(data=item.data, format=item.format)
                if isinstance(item, BinaryContent)
                else item
                for item in result
            ]
        assert isinstance(result, str)
        return result

    call.__dict__["__signature__"] = signature.replace(
        return_annotation=list[str | Image] if images else str
    )
    return call


def knowledge_mcp_server(
    *,
    read_sessions: Callable[[], Awaitable[list[Session]]],
    read_session_by_id: Callable[[str], Awaitable[Session | None]],
    read_entries: Callable[[str], Awaitable[list[Entry]]],
    read_ledger: Callable[[], Awaitable[GraphLedger]],
    derive_graph: Callable[[GraphLedger], tuple[list[GraphNode], list[GraphChain]]],
    find_project_session: Callable[[CodeProject], Awaitable[str | None]],
    read_code_session: Callable[[str], Awaitable[CodeSession | None]],
    read_attached_files: Callable[[str], Awaitable[list[AttachedFileItem]]],
    read_syllabus: Callable[[str], Awaitable[FolderSyllabus | None]],
    list_syllabus_folder_ids: Callable[[], Awaitable[list[str]]],
    read_code_messages: Callable[[str], Awaitable[list[TranscriptMessage]]]
    | None = None,
    session_search: SessionSearch | None = None,
    code_tools: Sequence[Tool[None]] = (),
    offer_tools: OfferTools | None = None,
) -> MCPServer:
    """The Code agents' MCP server: the knowledge tools, the tools only Code agents get, and
    whatever `offer_tools` lists on each request (the plugins' tools, which come and go).
    """
    from mcp.server.mcpserver import MCPServer

    server = (
        MCPServer("verstehen")
        if offer_tools is None
        else offering_mcp_server("verstehen", offer_tools)
    )
    tools = (
        *knowledge_tools(
            read_sessions=read_sessions,
            read_session_by_id=read_session_by_id,
            read_entries=read_entries,
            read_ledger=read_ledger,
            derive_graph=derive_graph,
            read_code_messages=read_code_messages,
            session_search=session_search,
        ),
        folder_syllabus_tool(
            read_ledger=read_ledger,
            read_syllabus=read_syllabus,
            list_syllabus_folder_ids=list_syllabus_folder_ids,
        ),
        *code_session_tools(
            read_session_by_id=read_session_by_id,
            read_ledger=read_ledger,
            find_project_session=find_project_session,
            read_code_session=read_code_session,
            read_attached_files=read_attached_files,
            list_syllabus_folder_ids=list_syllabus_folder_ids,
        ),
    )
    for tool in (*tools, *code_tools):
        server.add_tool(
            mcp_tool_function(tool.function),
            name=tool.name,
            description=tool.description,
        )
    return server
