import asyncio
from collections.abc import Awaitable, Callable
from contextlib import nullcontext

from pydantic import BaseModel

from verstehen.graph.code_transcripts import load_code_session_history
from verstehen.graph.conversation_sources import ConversationSource, conversation_source
from verstehen.graph.costs import GraphCostSummary, graph_cost_summary
from verstehen.graph.deletion import (
    DeleteMode,
    NodeDeletionStats,
    delete_node_traces,
    delete_sources_traces,
)
from verstehen.graph.errors import GraphRefused
from verstehen.graph.extraction_service import ExtractionService
from verstehen.graph.model import derive_view, get_graph
from verstehen.graph.organization import (
    FolderDeletionScope,
    FolderHoldsSources,
    SourceDirectory,
    apply_organization_action,
    folder_deletion_scope,
    folder_is_empty,
    known_source_ids,
    parse_organization_action,
    source_directory,
    validate_organization,
)
from verstehen.graph.positions import commit_positions
from verstehen.graph.render_settings import (
    GraphRenderSettings,
    sanitize_render_settings,
)
from verstehen.graph.snapshot import (
    GraphSnapshot,
    GraphTitles,
    graph_snapshot,
    graph_titles,
    notes_label,
    source_title,
)
from verstehen.store.graph import GraphStore, Position, SourcePlacement
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import SettingsStore
from verstehen.store.usage import UsageStore


class NodeDeleted(BaseModel):
    stats: NodeDeletionStats
    revision: int


class PositionsSaved(BaseModel):
    positions: dict[str, Position]
    revision: int | None


class FolderDeleted(SourceDirectory):
    deleted_chat_ids: list[str]


class GraphService:
    """Coordinate graph reads and writes with the app-wide extraction service.
    Session deletion remains session-owned through injected callbacks.
    """

    def __init__(
        self,
        graph_store: GraphStore,
        sessions_store: SessionsStore,
        settings_store: SettingsStore,
        usage_store: UsageStore,
        extraction_service: ExtractionService,
        delete_session: Callable[[str, DeleteMode], Awaitable[None]],
        check_session: Callable[[str], Awaitable[None]],
    ):
        self.graph_store = graph_store
        self.sessions_store = sessions_store
        self.settings_store = settings_store
        self.usage_store = usage_store
        self.delete_session = delete_session
        self.check_session = check_session
        self.extraction_service = extraction_service

    async def snapshot(self) -> GraphSnapshot:
        return graph_snapshot(
            await self.graph_store.read(), await self.sessions_store.list()
        )

    async def titles(self) -> GraphTitles:
        return graph_titles(await self.sessions_store.list())

    async def conversation_source(
        self, node_id: str, session_id: str
    ) -> ConversationSource:
        session = await self.sessions_store.get(session_id)
        if session is None or session.kind != "code":
            raise GraphRefused("No such Code source", 404, "not_found")
        view = derive_view(get_graph(await self.graph_store.read()))
        node = next((node for node in view.nodes if node.id == node_id), None)
        points = [
            point
            for point in (node.provenance if node else [])
            if point.session_id == session_id
        ]
        if not points:
            raise GraphRefused("No such Code source", 404, "not_found")
        message_ids = {point.message_id for point in points if point.message_id}
        if not message_ids:
            return ConversationSource(excerpts=[], missing_count=0)
        history = await load_code_session_history(
            session_id,
            self.extraction_service.conversations_store,
            self.extraction_service.external_conversations_store,
            embedded_fallback=True,
        )
        return await asyncio.to_thread(
            conversation_source,
            message_ids,
            history.conversations,
            history.retained,
            history.paused,
        )

    async def session_folder_id(self, session_id: str) -> str | None:
        ledger = await self.graph_store.read()
        placement = ledger.organization.placements.get(session_id)
        if placement is None or placement.folder_id is None:
            return None
        if any(f.id == placement.folder_id for f in ledger.organization.folders):
            return placement.folder_id
        return None

    async def directory(self) -> SourceDirectory:
        ledger = await self.graph_store.read()
        validate_organization(ledger.organization)
        return source_directory(ledger, await self.sessions_store.list())

    async def delete_node(self, id: str) -> NodeDeleted:
        with self.extraction_service.deleting_graph(
            "An extraction is running — try again when it finishes"
        ):
            async with self.graph_store.transaction() as ledger:
                stats = delete_node_traces(ledger, id)
                if stats is None:
                    raise GraphRefused("No such node", 404, "not_found")
        return NodeDeleted(stats=stats, revision=ledger.revision)

    async def positions(self, raw: object) -> PositionsSaved:
        async with self.graph_store.transaction() as ledger:
            previous_revision = ledger.revision
            positions = commit_positions(ledger, raw)
        revision = ledger.revision if ledger.revision != previous_revision else None
        return PositionsSaved(positions=positions, revision=revision)

    async def render_settings(self) -> GraphRenderSettings | None:
        raw = await self.settings_store.get("graph_render_settings")
        return None if raw is None else sanitize_render_settings(raw)

    async def save_render_settings(self, raw: object) -> GraphRenderSettings:
        settings = sanitize_render_settings(raw)
        await self.settings_store.set(
            "graph_render_settings", settings.model_dump(mode="json")
        )
        return settings

    async def organize(self, raw: object) -> SourceDirectory:
        try:
            action = parse_organization_action(raw)
        except ValueError as error:
            raise GraphRefused(str(error)) from error
        created_id = None
        rename_chat = False
        async with self.graph_store.transaction_with_session_ids() as (
            ledger,
            session_ids,
        ):
            validate_organization(ledger.organization)
            if action.action == "rename-source":
                if any(source.id == action.id for source in ledger.sources):
                    ledger.organization.placements.setdefault(
                        action.id, SourcePlacement()
                    ).name = action.name
                elif action.id in session_ids:
                    rename_chat = True
                else:
                    raise GraphRefused("Source no longer exists.")
            else:
                try:
                    created_id = apply_organization_action(
                        ledger.organization,
                        action,
                        known_source_ids(ledger, session_ids),
                    )
                except FolderHoldsSources as error:
                    raise GraphRefused(str(error), 409, "folder_not_empty") from error
                except ValueError as error:
                    raise GraphRefused(str(error)) from error
        if rename_chat:
            await self.sessions_store.rename(action.id, action.name)
            async with self.graph_store.transaction() as ledger:
                ledger.revision += 1
        result = source_directory(ledger, await self.sessions_store.list())
        result.created_folder_id = created_id
        return result

    async def delete_sources(self, raw: object) -> SourceDirectory:
        request = parse_source_deletion(raw)
        directory = await self.directory()
        targets = [
            entry for entry in directory.sources if entry.id in request.source_ids
        ]
        chats = [entry for entry in targets if entry.kind == "chat"]
        with (
            self.extraction_service.deleting_graph(
                "An extraction is running — try again when the activity dock drains."
            )
            if targets
            else nullcontext()
        ):
            if request.delete_sessions:
                for entry in chats:
                    await self.check_session(entry.id)
                for entry in chats:
                    await self.delete_session(entry.id, "delete-nodes")
            async with self.graph_store.transaction_with_session_ids() as (
                ledger,
                session_ids,
            ):
                validate_organization(ledger.organization)
                delete_sources_traces(
                    ledger, {entry.id for entry in targets}, "delete-nodes"
                )
                notes = {entry.id for entry in targets if entry.kind == "notes"}
                ledger.sources = [
                    source for source in ledger.sources if source.id not in notes
                ]
                removed = set(request.source_ids) - {
                    entry.id
                    for entry in targets
                    if entry.kind == "chat" and not request.delete_sessions
                }
                ledger.organization.placements = {
                    id: p
                    for id, p in ledger.organization.placements.items()
                    if id not in removed
                }
                remaining = known_source_ids(ledger, session_ids)
                changed = True
                while changed:
                    changed = False
                    for id in request.folder_ids:
                        folder = next(
                            (f for f in ledger.organization.folders if f.id == id), None
                        )
                        if folder and folder_is_empty(
                            ledger.organization, id, remaining
                        ):
                            ledger.organization.folders.remove(folder)
                            ledger.organization.placements = {
                                key: p
                                for key, p in ledger.organization.placements.items()
                                if p.folder_id != id
                            }
                            changed = True
        return source_directory(ledger, await self.sessions_store.list())

    async def delete_folder(
        self, folder_id: str, mode: DeleteMode, raw_scope: object
    ) -> FolderDeleted:
        """Delete a folder subtree and its sessions; move imported notes up to the parent."""
        expected = parse_folder_deletion_scope(raw_scope)
        directory = await self.directory()
        targets = require_folder_deletion_scope(directory, folder_id, expected)
        for chat_id in targets.chat_ids:
            await self.check_session(chat_id)
        for chat_id in targets.chat_ids:
            await self.delete_session(chat_id, mode)
        folder_ids = set(targets.folder_ids)
        chat_ids = set(targets.chat_ids)
        async with self.graph_store.transaction() as ledger:
            validate_organization(ledger.organization)
            ledger.organization.folders = [
                f for f in ledger.organization.folders if f.id not in folder_ids
            ]
            next_placements: dict[str, SourcePlacement] = {}
            for key, placement in ledger.organization.placements.items():
                if key in chat_ids:
                    continue
                if placement.folder_id in folder_ids:
                    next_placements[key] = SourcePlacement(
                        folder_id=targets.parent_id, name=placement.name
                    )
                else:
                    next_placements[key] = placement
            ledger.organization.placements = next_placements
        result = source_directory(ledger, await self.sessions_store.list())
        return FolderDeleted(
            **result.model_dump(), deleted_chat_ids=list(targets.chat_ids)
        )

    async def costs(self) -> GraphCostSummary:
        sessions = await self.sessions_store.list()
        sources, placements = await self.graph_store.read_notes_sources()
        titles = {session.id: source_title(session) for session in sessions}
        titles |= {
            source.id: notes_label(source, placements.get(source.id))
            for source in sources
        }
        return graph_cost_summary(
            await self.usage_store.list_graph(),
            {id: title for id, title in titles.items() if title},
        )


class SourceDeletionRequest(BaseModel):
    source_ids: list[str]
    folder_ids: list[str]
    delete_sessions: bool


def parse_source_deletion(raw: object) -> SourceDeletionRequest:
    if not isinstance(raw, dict):
        raise GraphRefused(
            "Invalid source deletion request.", code="invalid_source_deletion"
        )
    for key in ("source_ids", "folder_ids"):
        if not isinstance(raw.get(key), list) or any(
            not isinstance(id, str) or not id for id in raw[key]
        ):
            raise GraphRefused(
                "Source and folder IDs must be arrays of non-empty strings.",
                code="invalid_source_deletion",
            )
    if not isinstance(raw.get("delete_sessions"), bool):
        raise GraphRefused(
            "Session deletion must be explicitly selected or declined.",
            code="invalid_source_deletion",
        )
    if not raw["source_ids"] and not raw["folder_ids"]:
        raise GraphRefused(
            "Select at least one source or folder.", code="invalid_source_deletion"
        )
    return SourceDeletionRequest(
        source_ids=list(dict.fromkeys(raw["source_ids"])),
        folder_ids=list(dict.fromkeys(raw["folder_ids"])),
        delete_sessions=raw["delete_sessions"],
    )


def parse_folder_deletion_scope(raw: object) -> FolderDeletionScope:
    if not isinstance(raw, dict):
        raise GraphRefused(
            "A folder deletion must include the reviewed scope.",
            code="bad_folder_scope",
        )
    parent_id = raw.get("parent_id")
    if parent_id is not None and (not isinstance(parent_id, str) or not parent_id):
        raise GraphRefused(
            "A folder deletion must include the reviewed scope.",
            code="bad_folder_scope",
        )
    parsed: dict[str, list[str]] = {}
    for key in ("folder_ids", "chat_ids", "note_ids"):
        value = raw.get(key)
        if not isinstance(value, list) or any(
            not isinstance(item, str) or not item for item in value
        ):
            raise GraphRefused(
                "A folder deletion must include the reviewed scope.",
                code="bad_folder_scope",
            )
        parsed[key] = sorted(set(value))
    return FolderDeletionScope(
        parent_id=parent_id,
        folder_ids=parsed["folder_ids"],
        chat_ids=parsed["chat_ids"],
        note_ids=parsed["note_ids"],
    )


def require_folder_deletion_scope(
    directory: SourceDirectory, folder_id: str, expected: FolderDeletionScope
) -> FolderDeletionScope:
    actual = folder_deletion_scope(directory, folder_id)
    if actual is None:
        raise GraphRefused("This folder no longer exists.", 404, "not_found")
    if actual != expected:
        raise GraphRefused(
            "The folder changed. Nothing was deleted. Open Delete again to review its current contents.",
            409,
            "folder_scope_changed",
        )
    return actual
