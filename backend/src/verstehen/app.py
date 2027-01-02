import asyncio
import importlib.metadata
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from functools import partial

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import Scope

from verstehen.api.access import (
    CODE_UNAVAILABLE,
    authenticate_server_request,
    code_request_refusal,
    external_client_allowed,
    files_request_refusal,
    is_agent_path,
    is_code_path,
    is_files_path,
    request_refusal,
)
from verstehen.api.auth import PairingCodeManager
from verstehen.api.auth import router as auth_router
from verstehen.api.background import router as background_router
from verstehen.api.chatgpt import router as chatgpt_router
from verstehen.api.claude_code import router as claude_code_router
from verstehen.api.code import router as code_router
from verstehen.api.code_agent import router as code_agent_router
from verstehen.api.code_demos import router as code_demos_router
from verstehen.api.codex import router as codex_router
from verstehen.api.custom_endpoints import router as custom_endpoints_router
from verstehen.api.demo_browser import router as demo_browser_router
from verstehen.api.external_agents import ExternalAgents
from verstehen.api.external_agents import router as external_agents_router
from verstehen.api.external_mcp import (
    EXTERNAL_MCP_PATH,
    ExternalMcpEndpoint,
    external_mcp_app,
)
from verstehen.api.file_mappings import router as file_mappings_router
from verstehen.api.graph import router as graph_router
from verstehen.api.health import router
from verstehen.api.images import router as images_router
from verstehen.api.integrations import router as integrations_router
from verstehen.api.jobs import router as jobs_router
from verstehen.api.lh_transfer import router as lh_transfer_router
from verstehen.api.live import router as live_router
from verstehen.api.mcp import LazyMcpApp, StatelessMcpEndpoint
from verstehen.api.plugins import router as plugins_router
from verstehen.api.prompts import router as prompts_router
from verstehen.api.proposals import router as proposals_router
from verstehen.api.providers import router as providers_router
from verstehen.api.server_setup import router as server_setup_router
from verstehen.api.session_files import router as session_files_router
from verstehen.api.session_notes import router as session_notes_router
from verstehen.api.sessions import ApiRefusal
from verstehen.api.sessions import router as sessions_router
from verstehen.api.side_chats import router as side_chats_router
from verstehen.api.stations import router as stations_router
from verstehen.api.syllabi import router as syllabi_router
from verstehen.api.sync import router as sync_router
from verstehen.api.sync import status_router as sync_status_router
from verstehen.api.terminal_ws import router as terminal_ws_router
from verstehen.api.tools import router as tools_router
from verstehen.config import Settings, code_token
from verstehen.graph.code_transcripts import (
    read_code_session_messages,
    read_searchable_code_messages,
)
from verstehen.graph.context import MAX_GRAPH_CONTEXT_PICKS
from verstehen.graph.deletion import DeleteMode
from verstehen.graph.errors import GraphRefused
from verstehen.graph.extraction_service import ExtractionService
from verstehen.graph.model import nodes_and_chains
from verstehen.graph.service import GraphService
from verstehen.jobs.runner import JobRunner
from verstehen.jobs.workers.admission import WorkerAdmission
from verstehen.jobs.workers.browser import (
    BrowserDownloadService,
    playwright_runner_provider,
)
from verstehen.jobs.workers.headless import DemoRunner, DemoRunResult
from verstehen.lh_transfer.service import TransferService
from verstehen.memory import release_memory, trim_memory
from verstehen.pdf.client import pdf_worker
from verstehen.plugins.context import CodeCall
from verstehen.plugins.core import CORE_PLUGINS
from verstehen.plugins.mcp_servers import read_mcp_access
from verstehen.plugins.service import PluginService
from verstehen.providers.accounts import AccountAdapter, AccountsService
from verstehen.providers.antigravity.adapter import AntigravityAccountAdapter
from verstehen.providers.catalog_store import ModelCatalogStore
from verstehen.providers.chatgpt.adapter import ChatGPTAccountAdapter
from verstehen.providers.chatgpt.callback_port import CallbackPort
from verstehen.providers.chatgpt.sign_in import ChatGPTSignInService
from verstehen.providers.claude_code.adapter import ClaudeCodeAccountAdapter
from verstehen.providers.codex.adapter import CodexAccountAdapter
from verstehen.providers.codex.sign_in import CodexSignInService
from verstehen.providers.credentials import CredentialsStore
from verstehen.providers.custom.adapter import CustomEndpointAdapter
from verstehen.providers.fake import FakeAccountAdapter
from verstehen.providers.policy import ProviderPolicy
from verstehen.providers.resolve import ResolverService
from verstehen.providers.search_keys import SearchKeysService
from verstehen.providers.service import ProviderService
from verstehen.session.antigravity import AntigravityService
from verstehen.session.antigravity_mcp import ANTIGRAVITY_MCP_PATH, antigravity_mcp_app
from verstehen.session.code_calls import CodeCallResolver
from verstehen.session.code_demos import CodeDemoService
from verstehen.session.events import Notification, Notifications
from verstehen.session.external_conversations import ExternalConversationService
from verstehen.session.files import SessionFilesService
from verstehen.session.folder_files import FolderFilesService
from verstehen.session.graph_proposals import GraphProposalService
from verstehen.session.jobs import JobService
from verstehen.session.note_edit import NoteEditService
from verstehen.session.notes import SessionNotesService
from verstehen.session.notes_collection import NotesCollection
from verstehen.session.rewind import RewindService
from verstehen.session.runtime import RuntimeRegistry
from verstehen.session.sessions import SessionService, prune_stale_unreferenced_images
from verstehen.session.settings_proposals import SettingsProposalService
from verstehen.session.side_jobs import side_job_tools
from verstehen.session.stations import StationService
from verstehen.session.stats import StatsService
from verstehen.session.syllabi import SyllabusService
from verstehen.session.syllabus_proposals import SyllabusProposalService
from verstehen.session.titles import TitleService
from verstehen.session.turns import TurnService
from verstehen.session.upload_pins import UploadPins
from verstehen.sidechat.lesson import (
    ASSESSMENT_BOUNDARY,
    open_assessment_violation,
    open_assessments_markdown,
)
from verstehen.sidechat.service import SideChatService
from verstehen.store.artifact_views import ArtifactViewsStore
from verstehen.store.code_demos import CodeDemosStore
from verstehen.store.code_projects import find_project_session
from verstehen.store.code_sessions import (
    CodeAgentConversationsStore,
    CodeSessionsStore,
)
from verstehen.store.database import DATABASE_FILE, open_database
from verstehen.store.devices import DevicesStore
from verstehen.store.entries import EntriesStore
from verstehen.store.external_conversations import ExternalConversationsStore
from verstehen.store.folder_files import FolderFilesStore
from verstehen.store.graph import GraphStore
from verstehen.store.jobs import JobsStore
from verstehen.store.migrate import migrate
from verstehen.store.plugins import PluginsStore
from verstehen.store.session_evidence import SessionEvidenceStore
from verstehen.store.session_files import SessionFilesStore
from verstehen.store.session_notes import SessionNotesStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import SettingsStore
from verstehen.store.side_chats import SideChatsStore
from verstehen.store.syllabi import SyllabiStore
from verstehen.store.sync import SyncStore
from verstehen.store.usage import UsageStore
from verstehen.sync.prompt_overrides import PromptOverridesService
from verstehen.sync.provision import (
    ServerInstallService,
    ServerOAuthService,
    ServerProxy,
    ServerSetupError,
)
from verstehen.sync.service import SyncService
from verstehen.teaching.chat import (
    ChatAccountCatalog,
    ChatAccountStatus,
    ChatCatalogModel,
    ChatSearchKeysStatus,
    chat_tools,
)
from verstehen.teaching.chat.demo_tool import demo_tools
from verstehen.teaching.chat.knowledge_tools import (
    current_mcp_context,
    knowledge_mcp_server,
)
from verstehen.teaching.chat.session_search import SessionSearch
from verstehen.teaching.prompts import compose_instructions
from verstehen.teaching.session_evidence.tools import SessionEvidenceService
from verstehen.terminal.code_agent import CODE_MCP_PATH, CodeAgentLauncher
from verstehen.terminal.folder_picker import (
    FilePicker,
    FolderPicker,
    NotePicker,
    StaticFilePicker,
    StaticFolderPicker,
    StaticNotePicker,
)
from verstehen.terminal.service import TerminalService

DESKTOP_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https: 'wasm-unsafe-eval'; "
    "style-src 'self' 'unsafe-inline' https:; "
    "img-src 'self' data: blob: 'unsafe-inline' https:; "
    "font-src 'self' data: 'unsafe-inline' https:; "
    "media-src 'self' data: blob: https:; "
    "frame-src 'self' http://127.0.0.2:*; "
    "connect-src 'self' http://127.0.0.1:* ws://127.0.0.1:* 'unsafe-inline' https:"
)


class SinglePageFiles(StaticFiles):
    """Serves the built app, answering unknown client routes with index.html."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        immutable = path.startswith("_app/immutable/")
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or path.startswith("api/"):
                raise
            immutable = False
            response = await super().get_response("index.html", scope)
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if immutable else "no-cache"
        )
        return response


async def cancel_task(task: asyncio.Task[None]) -> None:
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


def create_app(
    settings: Settings,
    demo_runner: DemoRunner | None = None,
    folder_picker: FolderPicker | None = None,
    file_picker: FilePicker | None = None,
    note_picker: NotePicker | None = None,
) -> FastAPI:
    """Build the API with database lifecycle and access checks; desktop mode also serves the app.
    The desktop shell injects its `demo_runner`; without one, demos run in Playwright's Chromium.
    """

    code_available = code_token(settings) is not None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Keep a migrated database available to routes for the application lifetime."""
        async with (
            open_database(settings.data_dir / DATABASE_FILE) as database,
            AsyncExitStack() as shutdown,
        ):
            await migrate(database)
            state = app.state
            state.database = database
            state.data_dir = settings.data_dir
            shutdown.callback(pdf_worker.interrupt)
            state.devices_store = DevicesStore(database)
            state.runtimes = runtimes = RuntimeRegistry()
            sessions_store = SessionsStore(database)
            state.code_sessions_store = code_sessions_store = CodeSessionsStore(
                database
            )
            state.session_files_store = session_files_store = SessionFilesStore(
                database
            )
            state.settings_store = settings_store = SettingsStore(
                database, default_restricted=settings.server
            )
            session_notes_store = SessionNotesStore(database)
            state.notes_collection = notes_collection = NotesCollection(
                settings_store, session_notes_store, settings.data_dir
            )
            state.session_files_service = SessionFilesService(
                sessions_store,
                session_files_store,
                settings.data_dir,
                code_sessions_store=code_sessions_store,
                notes_collection=notes_collection,
            )
            state.session_notes_service = SessionNotesService(
                sessions_store, session_notes_store, settings.data_dir
            )
            folder_files_store = FolderFilesStore(database)
            state.folder_files_service = FolderFilesService(
                folder_files_store,
                settings.data_dir,
                notes_collection=notes_collection,
            )
            state.code_agent_conversations_store = code_agent_conversations_store = (
                CodeAgentConversationsStore(database)
            )
            entries_store = EntriesStore(database)
            state.notifications = notifications = Notifications()
            state.sync_store = sync_store = SyncStore(database)
            state.prompt_lock = prompt_lock = asyncio.Lock()
            state.prompt_edit_lock = prompt_edit_lock = asyncio.Lock()
            claude_code_adapter = ClaudeCodeAccountAdapter(settings.provider_events)
            credentials_store = CredentialsStore(settings.data_dir)
            catalog_store = ModelCatalogStore(settings.data_dir)
            chatgpt_adapter = ChatGPTAccountAdapter(
                credentials_store, on_invalidated=catalog_store.forget
            )
            state.browser_download_service = browser_download_service = (
                None
                if settings.desktop
                else BrowserDownloadService(
                    settings.data_dir,
                    lambda: state.code_demo_service.start_pending_checks(),
                )
            )
            callback_port = CallbackPort()
            chatgpt_sign_in_service = ChatGPTSignInService(
                chatgpt_adapter, callback_port
            )
            state.claude_code_adapter = claude_code_adapter
            state.chatgpt_sign_in_service = chatgpt_sign_in_service
            state.antigravity_service = antigravity_service = AntigravityService()
            antigravity_adapter = AntigravityAccountAdapter(
                settings.agy_command, mcp_host=antigravity_service
            )
            codex_adapter = CodexAccountAdapter(
                settings.data_dir,
                settings.codex_command,
                on_invalidated=catalog_store.forget,
            )
            custom_adapter = CustomEndpointAdapter(
                credentials_store, on_invalidated=catalog_store.forget
            )
            state.custom_adapter = custom_adapter
            custom_adapters = [] if settings.server else [custom_adapter]
            state.live_call_lock = asyncio.Lock()
            state.codex_sign_in_service = codex_sign_in_service = CodexSignInService(
                codex_adapter
            )
            adapters: list[AccountAdapter] = (
                [
                    FakeAccountAdapter(settings.fake_model_script),
                    *([antigravity_adapter] if settings.agy_command else []),
                    *([codex_adapter] if settings.codex_command else []),
                    *custom_adapters,
                ]
                if settings.fake_model_script
                else [
                    chatgpt_adapter,
                    claude_code_adapter,
                    antigravity_adapter,
                    codex_adapter,
                    *custom_adapters,
                ]
            )
            accounts_service = AccountsService(adapters)
            resolver_service = ResolverService(settings_store, accounts_service)
            state.search_keys_service = search_keys_service = SearchKeysService(
                credentials_store, settings_store, accounts_service
            )
            provider_policy = ProviderPolicy(settings_store)
            usage_store = UsageStore(database)
            title_service = TitleService(
                resolver_service,
                provider_policy,
                usage_store,
                sessions_store,
                notifications,
                settings.provider_events,
            )
            state.provider_service = provider_service = ProviderService(
                settings_store, accounts_service, resolver_service, catalog_store
            )
            jobs_store = JobsStore(database)

            async def side_tutoring(session_id: str) -> tuple[str, bool]:
                assessments = open_assessments_markdown(
                    await entries_store.list(session_id)
                )
                instructions = "\n\n".join(
                    filter(None, (ASSESSMENT_BOUNDARY, assessments))
                )
                return instructions, bool(assessments)

            async def side_output_violation(session_id: str, output: str) -> str | None:
                return open_assessment_violation(
                    output, await entries_store.list(session_id)
                )

            job_runner = JobRunner(
                jobs_store,
                settings_store,
                resolver_service,
                provider_policy,
                usage_store,
                credentials_store,
                WorkerAdmission(settings_store),
                settings.data_dir,
                (
                    (lambda configured: demo_runner)
                    if demo_runner
                    else playwright_runner_provider(settings.data_dir)
                ),
                lambda session_id: turn_service.pump_deliveries(session_id),
                lambda session_id: notifications.publish(
                    Notification(type="jobs-changed", session_id=session_id)
                ),
                settings.provider_events,
                session_files_store=session_files_store,
                side_tutoring=side_tutoring,
                side_output_violation=side_output_violation,
            )

            await job_runner.clean_sources()
            state.images_lock = images_lock = job_runner.images_lock

            async def wait_for_compaction(session_id: str) -> None:
                if task := runtimes.get(session_id).compaction:
                    await asyncio.shield(task)

            side_chats_store = SideChatsStore(database)
            state.side_chat_service = side_chat_service = SideChatService(
                sessions_store,
                entries_store,
                side_chats_store,
                settings_store,
                resolver_service,
                provider_policy,
                settings.data_dir,
                wait_for_compaction,
                lambda session_id: notifications.publish(
                    Notification(type="side-chats-changed", session_id=session_id)
                ),
                lambda session_id: runtimes.get(session_id).lock,
                settings.provider_events,
                prompt_edit_lock,
                images_lock,
                partial(
                    side_job_tools,
                    job_runner,
                    side_chats_store,
                    inspect_lesson=getattr(state, "inspect_lesson", None),
                ),
                job_runner.jobs_store,
            )

            state.note_edit_service = note_edit_service = NoteEditService(
                sessions_store,
                entries_store,
                resolver_service,
                provider_policy,
                usage_store,
                wait_for_compaction,
                settings.provider_events,
                folder_files_store=folder_files_store,
            )

            graph_store = GraphStore(
                database,
                lambda revision: notifications.publish(
                    Notification(type="graph-changed", revision=revision)
                ),
            )

            def imported():
                notifications.publish(Notification(type="chats-changed"))
                notifications.publish(Notification(type="graph-changed"))

            state.lh_transfer_service = TransferService(
                database,
                settings.data_dir,
                runtimes,
                imported,
                (prompt_lock, prompt_edit_lock),
            )

            state.extraction_service = extraction_service = ExtractionService(
                graph_store,
                sessions_store,
                entries_store,
                code_agent_conversations_store,
                settings_store,
                resolver_service,
                provider_policy,
                usage_store,
                job_runner.admission.request,
                lambda: notifications.publish(Notification(type="extractions-changed")),
                settings.provider_events,
                data_dir=settings.data_dir,
                prompt_edit_lock=prompt_edit_lock,
            )

            async def code_instructions() -> str:
                return (
                    await compose_instructions(
                        settings_store, settings.data_dir, "code", prompt_edit_lock
                    )
                    + plugin_service.code_instructions()
                )

            state.terminal_service = terminal_service = TerminalService(
                code_agents=CodeAgentLauncher(
                    code_instructions,
                    code_agent_conversations_store,
                )
            )
            terminal_service.set_scrollback_lines(
                (await settings_store.read()).terminal.scrollback_lines
            )
            state.upload_pins = upload_pins = UploadPins()
            async with images_lock:
                await asyncio.to_thread(
                    prune_stale_unreferenced_images,
                    settings.data_dir,
                    await sessions_store.list_referenced_image_hashes(),
                )
            syllabi_store = SyllabiStore(database)
            state.session_service = session_service = SessionService(
                sessions_store,
                entries_store,
                runtimes,
                notifications,
                resolver_service,
                jobs_store,
                ArtifactViewsStore(database),
                settings.data_dir,
                extraction_service,
                graph_store,
                images_lock,
                side_chat_service,
                terminal_service=terminal_service,
                session_files_store=session_files_store,
                files_available=code_available,
                restore_handoff=lambda session_id: delivery_service.restore_handoff(
                    session_id
                ),
                antigravity_service=antigravity_service,
                syllabi_store=syllabi_store,
                pinned_image_hashes=lambda: (
                    upload_pins.live_hashes() | sync_service.live_image_hashes()
                ),
            )

            state.rewind_service = rewind_service = RewindService(
                sessions_store,
                entries_store,
                runtimes,
                notifications,
                side_chat_service,
                job_runner,
                extraction_service,
                settings.data_dir,
                images_lock,
                antigravity_service,
            )

            state.station_service = StationService(
                sessions_store, entries_store, graph_store
            )
            state.syllabus_service = syllabus_service = SyllabusService(
                syllabi_store,
                graph_store,
                sessions_store,
                session_service,
                resolver_service,
                provider_policy,
                usage_store,
                notifications,
                extraction_service,
                settings.provider_events,
            )
            state.stats_service = StatsService(
                sessions_store,
                entries_store,
                usage_store,
                claude_code_adapter.seen_limits,
            )

            async def check_graph_session(session_id: str) -> None:
                runtime = runtimes.get(session_id)
                if runtime.applying_proposal:
                    raise GraphRefused(
                        "Settings changes are being applied in this session — try again when they finish",
                        409,
                        "turn_in_flight",
                    )
                if (
                    runtime.run is not None
                    or runtime.turn_in_flight
                    or runtime.rewinding
                ):
                    raise GraphRefused(
                        "A turn is running in this session — try again when it finishes",
                        409,
                        "turn_in_flight",
                    )

            async def delete_graph_session(
                session_id: str, mode: DeleteMode = "delete-nodes"
            ) -> None:
                result = await session_service.delete(session_id, mode)
                if result is not None:
                    code = result.reason.get("code")
                    raise GraphRefused(
                        str(result.reason.get("error", "Could not delete session")),
                        result.status,
                        code if isinstance(code, str) else None,
                    )

            state.graph_service = GraphService(
                graph_store,
                sessions_store,
                settings_store,
                usage_store,
                extraction_service,
                delete_graph_session,
                check_graph_session,
            )

            external_conversations = ExternalConversationService(database)
            code_calls = CodeCallResolver(
                external_conversations.project_session,
                code_sessions_store.get,
                notifications,
            )

            async def resolve_plugin_code_call(cwd: str | None) -> CodeCall:
                caller = current_mcp_context.get()
                return await code_calls.resolve(caller.session_id, cwd or caller.cwd)

            state.plugin_service = plugin_service = PluginService(
                PluginsStore(settings.data_dir),
                settings.data_dir / "plugins",
                importlib.metadata.version("verstehen"),
                settings.plugins,
                lambda: notifications.publish(Notification(type="plugins-changed")),
                lambda plugin_id, topic, data: notifications.publish(
                    Notification(
                        type="plugin-message",
                        plugin_id=plugin_id,
                        topic=topic,
                        data=data,
                    )
                ),
                core_plugins=CORE_PLUGINS,
                resolve_code_call=resolve_plugin_code_call,
                existing_sessions=sessions_store.existing_ids,
                touch_activity=lambda: getattr(
                    app.state, "touch_activity", lambda: None
                )(),
                window_count=lambda: getattr(app.state, "window_count", lambda: 0)(),
            )

            async def read_accounts_status() -> list[ChatAccountStatus]:
                return [
                    ChatAccountStatus.model_validate(account, from_attributes=True)
                    for account in await accounts_service.list()
                ]

            async def read_search_keys_status() -> ChatSearchKeysStatus:
                status = await search_keys_service.status()
                return ChatSearchKeysStatus(
                    tavily=status.tavily.present,
                    brave=status.brave.present,
                    effective_engine=status.effective_engine,
                )

            async def read_saved_catalog() -> list[ChatAccountCatalog]:
                return [
                    ChatAccountCatalog(
                        account_id=entry.account.id,
                        label=entry.account.label,
                        usable=entry.account.usable,
                        session_kinds=entry.account.session_kinds,
                        models=[
                            ChatCatalogModel.model_validate(model, from_attributes=True)
                            for model in entry.models
                        ],
                    )
                    for entry in await asyncio.to_thread(catalog_store.read)
                ]

            external_conversations_store = ExternalConversationsStore(database)
            read_code_messages = partial(
                read_code_session_messages,
                conversations_store=code_agent_conversations_store,
                external_store=external_conversations_store,
            )
            session_evidence_store = SessionEvidenceStore(database)
            session_search = SessionSearch(
                session_evidence_store,
                sessions_store.list,
                entries_store.list,
                partial(
                    read_searchable_code_messages,
                    conversations_store=code_agent_conversations_store,
                    external_store=external_conversations_store,
                ),
            )

            state.turn_service = turn_service = TurnService(
                sessions_store,
                entries_store,
                settings_store,
                settings.data_dir,
                resolver_service,
                provider_policy,
                usage_store,
                title_service,
                runtimes,
                notifications,
                job_runner,
                side_chat_service.snapshot,
                extraction_service,
                graph_store,
                prompt_edit_lock,
                settings.provider_events,
                plugin_service,
                build_chat_tools=partial(
                    chat_tools,
                    settings_store=settings_store,
                    data_dir=settings.data_dir,
                    prompt_edit_lock=prompt_edit_lock,
                    read_sessions=sessions_store.list,
                    read_session_by_id=sessions_store.get,
                    read_entries=entries_store.list,
                    read_ledger=graph_store.read,
                    derive_graph=nodes_and_chains,
                    read_accounts_status=read_accounts_status,
                    read_search_keys_status=read_search_keys_status,
                    read_catalog=read_saved_catalog,
                    read_mcp_access=partial(read_mcp_access, plugin_service),
                    read_syllabus=syllabi_store.get,
                    list_syllabus_folder_ids=syllabi_store.list_folder_ids,
                    max_proposition_picks=MAX_GRAPH_CONTEXT_PICKS,
                    terminal_available=code_available,
                    read_code_messages=read_code_messages,
                    session_search=session_search,
                ),
                session_files_store=session_files_store,
                session_evidence_service=SessionEvidenceService(session_evidence_store),
                images_lock=images_lock,
                antigravity_service=antigravity_service,
                syllabus_service=syllabus_service,
            )

            delivery_service = turn_service.delivery_service
            state.job_service = JobService(
                sessions_store,
                jobs_store,
                job_runner,
                runtimes,
                delivery_service,
            )
            turn_service.job_service = state.job_service

            state.prompt_overrides_service = prompt_overrides_service = (
                PromptOverridesService(
                    settings_store,
                    settings.data_dir,
                    prompt_lock,
                    sync_store,
                    prompt_edit_lock,
                )
            )
            state.graph_proposal_service = GraphProposalService(
                sessions_store,
                entries_store,
                graph_store,
                runtimes,
                notifications,
                extraction_service,
            )
            state.syllabus_proposal_service = SyllabusProposalService(
                sessions_store,
                entries_store,
                syllabus_service,
                runtimes,
                notifications,
            )
            state.settings_proposal_service = SettingsProposalService(
                sessions_store,
                entries_store,
                settings_store,
                graph_store,
                runtimes,
                notifications,
                provider_service,
                prompt_overrides_service,
                plugin_service,
                delivery_service,
                settings.data_dir,
                prompt_edit_lock,
                terminal_available=code_available,
            )
            state.sync_service = sync_service = SyncService(
                sync_store,
                credentials_store,
                runtimes,
                notifications,
                settings.data_dir,
                prompt_lock=prompt_lock,
                prompt_edit_lock=prompt_edit_lock,
                images_lock=images_lock,
                release_code_sessions=session_service.release_deleted_code_sessions,
                forget_rewound=rewind_service.forget,
                receive_rewinds=rewind_service.receiving,
            )
            state.job_service.peer_connection = sync_service.owner_connection
            server_proxy = ServerProxy(sync_service)
            server_install_service = ServerInstallService(sync_store, sync_service)
            server_oauth_service = ServerOAuthService(server_proxy, callback_port)
            state.server_proxy = server_proxy
            state.server_install_service = server_install_service
            state.server_oauth_service = server_oauth_service
            shutdown.push_async_callback(custom_adapter.close)
            shutdown.push_async_callback(chatgpt_adapter.close)
            shutdown.push_async_callback(chatgpt_sign_in_service.close)
            shutdown.push_async_callback(codex_adapter.close)
            shutdown.push_async_callback(codex_sign_in_service.close)
            shutdown.callback(claude_code_adapter.close)
            shutdown.push_async_callback(title_service.close)
            if browser_download_service is not None:
                shutdown.push_async_callback(browser_download_service.close)
            shutdown.push_async_callback(job_runner.close)
            shutdown.push_async_callback(side_chat_service.close)
            shutdown.push_async_callback(note_edit_service.close)
            shutdown.push_async_callback(extraction_service.close)
            shutdown.push_async_callback(syllabus_service.close)
            shutdown.push_async_callback(delivery_service.close)
            shutdown.push_async_callback(sync_service.close)
            shutdown.push_async_callback(server_install_service.close)
            shutdown.push_async_callback(server_oauth_service.close)
            shutdown.push_async_callback(plugin_service.close)
            shutdown.push_async_callback(antigravity_service.close)
            shutdown.push_async_callback(runtimes.close)
            shutdown.push_async_callback(terminal_service.close_all)

            if settings.server:
                database.on_sync_write = lambda: notifications.publish(
                    Notification(type="sync-changed")
                )
            else:
                database.on_sync_write = sync_service.notify_local_change
                delivery_service.pull_before_wake = sync_service.sync_now
                sync_service.start()

            async def watch_settled_turns() -> None:
                async for event in notifications.subscribe():
                    if not event or not event.session_id:
                        continue
                    if event.type == "turn-settled" and event.kind != "chat":
                        await plugin_service.turn_settled(event.session_id)
                    elif event.type == "session-deleted":
                        await plugin_service.session_deleted(event.session_id)

            delivery_service.start_watching(job_runner.reconcile)
            settled_watcher = asyncio.create_task(watch_settled_turns())
            shutdown.push_async_callback(cancel_task, settled_watcher)

            async def check_demo(
                document: str, probe: str | None = None, screenshot: bool = False
            ) -> DemoRunResult | None:
                settings_now = await settings_store.read()
                runner = job_runner.demo_runner_provider(settings_now.demo_browser)
                if runner is None:
                    return None
                return await runner(document, probe, True, screenshot)

            state.code_demo_service = code_demo_service = CodeDemoService(
                CodeDemosStore(database),
                notifications,
                check_demo,
                lambda: terminal_service.api_url,
                code_calls,
                external_conversations.find_project,
            )
            shutdown.push_async_callback(code_demo_service.close)
            code_demo_service.start_pending_checks()
            knowledge_server = partial(
                knowledge_mcp_server,
                read_sessions=sessions_store.list,
                read_session_by_id=sessions_store.get,
                read_entries=entries_store.list,
                read_ledger=graph_store.read,
                derive_graph=nodes_and_chains,
                find_project_session=partial(
                    find_project_session, code_sessions_store=code_sessions_store
                ),
                read_code_session=code_sessions_store.get,
                read_attached_files=session_files_store.attached_items,
                read_syllabus=syllabi_store.get,
                list_syllabus_folder_ids=syllabi_store.list_folder_ids,
                read_code_messages=read_code_messages,
                session_search=session_search,
                code_tools=demo_tools(
                    code_demo_service.show_for_agent, code_demo_service.test_for_agent
                ),
                offer_tools=plugin_service.code_tools,
            )
            state.code_mcp = code_mcp = LazyMcpApp(
                lambda: knowledge_server().streamable_http_app(
                    streamable_http_path=CODE_MCP_PATH, stateless_http=True
                )
            )
            if settings.desktop:
                from verstehen.terminal.integrations import IntegrationManager

                await asyncio.to_thread(
                    IntegrationManager(settings.data_dir).update_enabled
                )
            if code_available:
                state.external_agents = external_agents = ExternalAgents(
                    external_conversations,
                    code_instructions,
                    notifications,
                    extraction_service,
                )
                state.external_mcp = external_mcp = LazyMcpApp(
                    lambda: external_mcp_app(
                        knowledge_server(), code_instructions, external_agents.submit
                    )
                )
                shutdown.push_async_callback(external_mcp.close)
            state.antigravity_mcp = antigravity_mcp = LazyMcpApp(antigravity_mcp_app)
            memory_trimmer = asyncio.create_task(trim_memory(database))
            shutdown.push_async_callback(cancel_task, memory_trimmer)
            shutdown.push_async_callback(code_mcp.close)
            shutdown.push_async_callback(antigravity_mcp.close)
            await plugin_service.discover()
            # Work that must finish before an idle backend may stop, as the learner is told it.
            work = (
                ("a reply", runtimes),
                ("a background job", job_runner),
                ("graph extraction", extraction_service),
                ("a side chat answer", side_chat_service),
                ("a note edit", note_edit_service),
                ("a syllabus update", syllabus_service),
                ("a session title", title_service),
                ("a server install", server_install_service),
            )
            state.unfinished = lambda: [label for label, owner in work if owner.busy]
            state.busy = lambda: bool(state.unfinished())

            async def release_idle_memory() -> None:
                """Close what reopens by itself; only for when nothing is using the app."""
                await codex_adapter.release_idle()
                await antigravity_service.release_idle()
                await release_memory(database)

            state.release_idle_memory = release_idle_memory
            yield

    app = FastAPI(lifespan=lifespan)
    app.state.settings = settings
    app.state.pairing_code_manager = PairingCodeManager()
    if not settings.desktop and not settings.server:
        if folder_picker is None and settings.fake_folder_picker is not None:
            folder_picker = StaticFolderPicker(settings.fake_folder_picker)
        if file_picker is None and settings.fake_file_picker is not None:
            file_picker = StaticFilePicker(settings.fake_file_picker)
        if note_picker is None and settings.fake_note_picker is not None:
            note_picker = StaticNotePicker(settings.fake_note_picker)
    app.state.folder_picker = folder_picker
    app.state.file_picker = file_picker
    app.state.note_picker = note_picker
    # The desktop's shared backend sets this; no other mode can outlive its windows.
    app.state.background = None

    @app.exception_handler(ApiRefusal)
    async def api_refusal(_request: Request, error: ApiRefusal) -> JSONResponse:
        return JSONResponse(error.result.reason, status_code=error.result.status)

    @app.exception_handler(GraphRefused)
    async def graph_refusal(_request: Request, error: GraphRefused) -> JSONResponse:
        body = {"error": str(error)}
        if error.code is not None:
            body["code"] = error.code
        return JSONResponse(body, status_code=error.status)

    @app.exception_handler(ServerSetupError)
    async def server_setup_error(request: Request, error: ServerSetupError):
        body = {"error": error.message}
        if error.code is not None:
            body["code"] = error.code
        return JSONResponse(body, status_code=error.status_code)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError):
        message = next(
            (
                issue["msg"]
                for issue in error.errors()
                if issue["type"] == "file_access_policy"
            ),
            "Invalid request body",
        )
        return JSONResponse({"error": message}, status_code=400)

    @app.middleware("http")
    async def access(request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Reject API requests that fail the launch mode’s access policy."""
        path = request.url.path
        if path == "/api" or path.startswith("/api/"):
            if path == ANTIGRAVITY_MCP_PATH or external_client_allowed(
                request, settings
            ):
                return await call_next(request)
            if is_agent_path(path):
                if not code_available:
                    return JSONResponse({"error": CODE_UNAVAILABLE}, status_code=404)
                return await call_next(request)
            code_refusal = (
                code_request_refusal(request, settings)
                if is_code_path(path)
                else files_request_refusal(request, settings)
                if is_files_path(path)
                else None
            )
            if code_refusal is not None:
                return JSONResponse(
                    {"error": code_refusal[1]},
                    status_code=code_refusal[0],
                    headers={"Cache-Control": "no-store"},
                )
            if settings.server:
                denied = await authenticate_server_request(
                    request, request.app.state.devices_store
                )
                if denied is not None:
                    return denied
                if (
                    path == "/api/sync/now"
                    or path == "/api/server"
                    or path.startswith("/api/server/")
                ):
                    return JSONResponse(
                        {"error": "Sync client is not enabled in server mode."},
                        status_code=404,
                    )
            else:
                refusal = request_refusal(request, settings)
                if refusal:
                    return JSONResponse(
                        {"error": refusal},
                        status_code=403,
                        headers={"Cache-Control": "no-store"},
                    )
                if (
                    path == "/api/auth"
                    or path.startswith("/api/auth/")
                    or path in ("/api/sync/push", "/api/sync/pull")
                    or path.startswith("/api/sync/images/")
                ):
                    return JSONResponse(
                        {"error": "Server mode is not enabled."},
                        status_code=404,
                    )
        return await call_next(request)

    if settings.server:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["http://localhost"],
            allow_methods=["*"],
            allow_headers=["authorization", "x-verstehen-token", "content-type"],
            expose_headers=["X-Verstehen-Focus-Client"],
        )

    app.include_router(auth_router)
    app.include_router(background_router)
    app.include_router(sync_router)
    app.include_router(file_mappings_router)
    app.include_router(sync_status_router)
    app.include_router(server_setup_router)
    app.include_router(graph_router)
    app.include_router(tools_router)
    if not settings.desktop:
        app.include_router(demo_browser_router)
    app.include_router(router)
    app.include_router(sessions_router)
    app.include_router(stations_router)
    app.include_router(syllabi_router)
    app.include_router(session_files_router)
    app.include_router(session_notes_router)
    app.include_router(lh_transfer_router)
    app.include_router(code_router)
    app.include_router(code_demos_router)
    app.include_router(integrations_router)
    app.include_router(code_agent_router)
    app.include_router(external_agents_router)
    app.router.routes.append(
        Route(EXTERNAL_MCP_PATH, endpoint=ExternalMcpEndpoint(), methods=["POST"])
    )
    app.router.routes.append(
        Route(CODE_MCP_PATH, endpoint=StatelessMcpEndpoint("code_mcp"))
    )
    app.router.routes.append(
        Route(ANTIGRAVITY_MCP_PATH, endpoint=StatelessMcpEndpoint("antigravity_mcp"))
    )
    app.include_router(terminal_ws_router)
    app.include_router(proposals_router)
    app.include_router(images_router)
    app.include_router(jobs_router)
    app.include_router(live_router)
    app.include_router(side_chats_router)
    app.include_router(prompts_router)
    app.include_router(plugins_router)
    app.include_router(providers_router)
    app.include_router(claude_code_router)
    app.include_router(chatgpt_router)
    app.include_router(codex_router)
    app.include_router(custom_endpoints_router)
    if settings.desktop and settings.spa_dir is not None:

        @app.middleware("http")
        async def content_security_policy(
            request: Request, call_next: RequestResponseEndpoint
        ) -> Response:
            response = await call_next(request)
            response.headers.setdefault("Content-Security-Policy", DESKTOP_CSP)
            return response

        app.mount("/", SinglePageFiles(directory=settings.spa_dir), name="spa")
    return app
