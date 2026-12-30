import json
from collections.abc import Awaitable, Callable, Sequence
from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import Field
from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed

from verstehen.store.entries import Entry
from verstehen.store.graph import GraphChain, GraphLedger, GraphNode, SourceOrganization
from verstehen.store.sessions import Session
from verstehen.teaching.chat.transcript import (
    DEFAULT_TRANSCRIPT_LIMIT,
    MAX_TRANSCRIPT_LIMIT,
    format_session_transcript,
)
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
    "and compaction markers), with offset (default 0) and limit (default 30, max 50)."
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


def knowledge_tools(
    *,
    read_sessions: Callable[[], Awaitable[list[Session]]],
    read_session_by_id: Callable[[str], Awaitable[Session | None]],
    read_entries: Callable[[str], Awaitable[list[Entry]]],
    read_ledger: Callable[[], Awaitable[GraphLedger]],
    derive_graph: Callable[[GraphLedger], tuple[list[GraphNode], list[GraphChain]]],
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
    ) -> str:
        cleaned = session_id.strip()
        session = await read_session_by_id(cleaned)
        if session is None:
            raise ToolFailed(
                f"Unknown session_id: {cleaned!r}. Call list_sessions_and_folders for valid session IDs."
            )
        entries = await read_entries(cleaned)
        return format_session_transcript(
            entries,
            offset=offset,
            limit=limit,
            session_id=session.id,
            title=session.title,
            kind=session.kind,
        )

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
    )


def knowledge_mcp_server(
    *,
    read_sessions: Callable[[], Awaitable[list[Session]]],
    read_session_by_id: Callable[[str], Awaitable[Session | None]],
    read_entries: Callable[[str], Awaitable[list[Entry]]],
    read_ledger: Callable[[], Awaitable[GraphLedger]],
    derive_graph: Callable[[GraphLedger], tuple[list[GraphNode], list[GraphChain]]],
    code_tools: Sequence[Tool[None]] = (),
) -> MCPServer:
    """The Code agents' MCP server: the knowledge tools, then the tools only Code agents get."""
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("verstehen")
    tools = knowledge_tools(
        read_sessions=read_sessions,
        read_session_by_id=read_session_by_id,
        read_entries=read_entries,
        read_ledger=read_ledger,
        derive_graph=derive_graph,
    )
    for tool in (*tools, *code_tools):
        server.add_tool(tool.function, name=tool.name, description=tool.description)
    return server
