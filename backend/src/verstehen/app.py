import asyncio
import importlib.metadata
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from pydantic import JsonValue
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
    files_request_refusal,
    is_agent_path,
    is_code_path,
    is_files_path,
    request_refusal,
)
from verstehen.api.antigravity_mcp import AntigravityMcpEndpoint
from verstehen.api.auth import PairingCodeManager
from verstehen.api.auth import router as auth_router
from verstehen.api.chatgpt import router as chatgpt_router
from verstehen.api.claude_code import router as claude_code_router
from verstehen.api.code import router as code_router
from verstehen.api.code_agent import router as code_agent_router
from verstehen.api.code_mcp import CodeMcpEndpoint
from verstehen.api.demo_browser import router as demo_browser_router
from verstehen.api.graph import router as graph_router
from verstehen.api.graph_proposals import router as graph_proposals_router
from verstehen.api.health import router
from verstehen.api.images import router as images_router
from verstehen.api.jobs import router as jobs_router
from verstehen.api.plugins import router as plugins_router
from verstehen.api.prompts import router as prompts_router
from verstehen.api.providers import router as providers_router
from verstehen.api.server_setup import router as server_setup_router
from verstehen.api.session_files import router as session_files_router
from verstehen.api.sessions import router as sessions_router
from verstehen.api.settings_proposals import router as settings_proposals_router
from verstehen.api.side_chats import router as side_chats_router
from verstehen.api.stations import router as stations_router
from verstehen.api.sync import router as sync_router
from verstehen.api.sync import status_router as sync_status_router
from verstehen.api.terminal_ws import router as terminal_ws_router
from verstehen.api.tools import router as tools_router
from verstehen.config import Settings, code_token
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
from verstehen.jobs.workers.headless import DemoRunner
from verstehen.memory import trim_memory
from verstehen.plugins.core import CORE_PLUGINS
from verstehen.plugins.service import PluginService
from verstehen.providers.accounts import AccountAdapter, AccountsService
from verstehen.providers.antigravity.adapter import AntigravityAccountAdapter
from verstehen.providers.catalog_store import ModelCatalogStore
from verstehen.providers.chatgpt.adapter import ChatGPTAccountAdapter
from verstehen.providers.chatgpt.callback_port import CallbackPort
from verstehen.providers.chatgpt.sign_in import ChatGPTSignInService
from verstehen.providers.claude_code.adapter import ClaudeCodeAccountAdapter
from verstehen.providers.credentials import CredentialsStore
from verstehen.providers.fake import FakeAccountAdapter
from verstehen.providers.policy import ProviderPolicy
from verstehen.providers.resolve import ResolverService
from verstehen.providers.search_keys import SearchKeysService
from verstehen.providers.service import ProviderService
from verstehen.session.antigravity import AntigravityService
from verstehen.session.antigravity_mcp import ANTIGRAVITY_MCP_PATH, antigravity_mcp_app
from verstehen.session.events import Notification, Notifications
from verstehen.session.files import SessionFilesService
from verstehen.session.folder_files import FolderFilesService
from verstehen.session.graph_proposals import GraphProposalService
from verstehen.session.jobs import JobService
from verstehen.session.runtime import RuntimeRegistry
from verstehen.session.sessions import SessionService, prune_stale_unreferenced_images
from verstehen.session.settings_proposals import SettingsProposalService
from verstehen.session.stations import StationService
from verstehen.session.stats import StatsService
from verstehen.session.titles import TitleService
from verstehen.session.turns import TurnService
from verstehen.session.upload_pins import UploadPins
from verstehen.sidechat.service import SideChatService
from verstehen.store.artifact_views import ArtifactViewsStore
from verstehen.store.code_sessions import (
    CodeAgentConversationsStore,
    CodeSessionsStore,
)
from verstehen.store.database import DATABASE_FILE, open_database
from verstehen.store.devices import DevicesStore
from verstehen.store.entries import EntriesStore
from verstehen.store.folder_files import FolderFilesStore
from verstehen.store.graph import GraphStore
from verstehen.store.jobs import JobsStore
from verstehen.store.migrate import migrate
from verstehen.store.plugins import PluginsStore
from verstehen.store.session_files import SessionFilesStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import SettingsStore
from verstehen.store.side_chats import SideChatsStore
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
)
from verstehen.teaching.chat.knowledge_tools import knowledge_mcp_app
from verstehen.teaching.prompts import compose_instructions
from verstehen.terminal.code_agent import CODE_MCP_PATH, CodeAgentLauncher
from verstehen.terminal.folder_picker import (
    FilePicker,
    FolderPicker,
    StaticFilePicker,
    StaticFolderPicker,
)
from verstehen.terminal.service import TerminalService

DESKTOP_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https:; "
    "style-src 'self' 'unsafe-inline' https:; "
    "img-src 'self' data: blob: 'unsafe-inline' https:; "
    "font-src 'self' data: 'unsafe-inline' https:; "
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


def create_app(
    settings: Settings,
    demo_runner: DemoRunner | None = None,
    folder_picker: FolderPicker | None = None,
    file_picker: FilePicker | None = None,
) -> FastAPI:
    """Build the API with database lifecycle and access checks; desktop mode also serves the app.
    The desktop shell injects its `demo_runner`; without one, demos run in Playwright's Chromium.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Keep a migrated database available to routes for the application lifetime."""
        async with open_database(settings.data_dir / DATABASE_FILE) as database:
            await migrate(database)
            app.state.database = database
            app.state.data_dir = settings.data_dir
            app.state.devices_store = DevicesStore(database)
            runtimes = RuntimeRegistry()
            app.state.runtimes = runtimes
            sessions_store = SessionsStore(database)
            app.state.code_sessions_store = CodeSessionsStore(database)
            app.state.session_files_store = SessionFilesStore(database)
            app.state.session_files_service = SessionFilesService(
                sessions_store,
                app.state.session_files_store,
                settings.data_dir,
                code_sessions_store=app.state.code_sessions_store,
            )
            app.state.folder_files_service = FolderFilesService(
                FolderFilesStore(database), settings.data_dir
            )
            app.state.code_agent_conversations_store = CodeAgentConversationsStore(
                database
            )
            entries_store = EntriesStore(database)
            settings_store = SettingsStore(database)
            notifications = Notifications()
            app.state.notifications = notifications
            sync_store = SyncStore(database)
            app.state.sync_store = sync_store
            prompt_lock = asyncio.Lock()
            app.state.prompt_lock = prompt_lock
            prompt_edit_lock = asyncio.Lock()
            app.state.prompt_edit_lock = prompt_edit_lock
            claude_code_adapter = ClaudeCodeAccountAdapter(settings.provider_events)
            credentials_store = CredentialsStore(settings.data_dir)
            catalog_store = ModelCatalogStore(settings.data_dir)
            chatgpt_adapter = ChatGPTAccountAdapter(
                credentials_store, on_invalidated=catalog_store.forget
            )
            browser_download_service = (
                None if settings.desktop else BrowserDownloadService(settings.data_dir)
            )
            app.state.browser_download_service = browser_download_service
            callback_port = CallbackPort()
            chatgpt_sign_in_service = ChatGPTSignInService(
                chatgpt_adapter, callback_port
            )
            app.state.claude_code_adapter = claude_code_adapter
            app.state.chatgpt_sign_in_service = chatgpt_sign_in_service
            antigravity_adapter = AntigravityAccountAdapter(settings.agy_command)
            antigravity_service = AntigravityService()
            app.state.antigravity_service = antigravity_service
            adapters: list[AccountAdapter] = (
                [
                    FakeAccountAdapter(settings.fake_model_script),
                    *([antigravity_adapter] if settings.agy_command else []),
                ]
                if settings.fake_model_script
                else [chatgpt_adapter, claude_code_adapter, antigravity_adapter]
            )
            accounts_service = AccountsService(adapters)
            resolver_service = ResolverService(settings_store, accounts_service)
            app.state.search_keys_service = SearchKeysService(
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
            app.state.provider_service = ProviderService(
                settings_store, accounts_service, resolver_service, catalog_store
            )
            jobs_store = JobsStore(database)

            async def wake_session(session_id: str) -> None:
                await turn_service.pump_deliveries(session_id)

            async def restore_handoff(session_id: str) -> None:
                await turn_service.delivery_service.restore_handoff(session_id)

            def jobs_changed(session_id: str) -> None:
                notifications.publish(
                    Notification(type="jobs-changed", session_id=session_id)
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
                wake_session,
                jobs_changed,
                settings.provider_events,
                session_files_store=app.state.session_files_store,
            )

            async def before_side_ask(session_id: str) -> None:
                if task := runtimes.get(session_id).compaction:
                    await asyncio.shield(task)

            def side_chats_changed(session_id: str) -> None:
                notifications.publish(
                    Notification(type="side-chats-changed", session_id=session_id)
                )

            side_chat_service = SideChatService(
                sessions_store,
                entries_store,
                SideChatsStore(database),
                settings_store,
                resolver_service,
                provider_policy,
                settings.data_dir,
                before_side_ask,
                side_chats_changed,
                lambda session_id: runtimes.get(session_id).lock,
                settings.provider_events,
                prompt_edit_lock,
                job_runner.images_lock,
            )

            def graph_changed(revision: int) -> None:
                notifications.publish(
                    Notification(type="graph-changed", revision=revision)
                )

            graph_store = GraphStore(database, graph_changed)

            def extractions_changed() -> None:
                notifications.publish(Notification(type="extractions-changed"))

            extraction_service = ExtractionService(
                graph_store,
                sessions_store,
                entries_store,
                app.state.code_agent_conversations_store,
                settings_store,
                resolver_service,
                provider_policy,
                usage_store,
                job_runner.admission.request,
                extractions_changed,
                settings.provider_events,
                data_dir=settings.data_dir,
                prompt_edit_lock=prompt_edit_lock,
            )
            app.state.extraction_service = extraction_service
            app.state.side_chat_service = side_chat_service
            terminal_service = TerminalService(
                code_agents=CodeAgentLauncher(
                    lambda: compose_instructions(
                        settings_store, settings.data_dir, "code", prompt_edit_lock
                    ),
                    app.state.code_agent_conversations_store,
                )
            )
            app.state.terminal_service = terminal_service
            app.state.images_lock = job_runner.images_lock
            app.state.upload_pins = UploadPins()
            async with job_runner.images_lock:
                await asyncio.to_thread(
                    prune_stale_unreferenced_images,
                    settings.data_dir,
                    await sessions_store.list_referenced_image_hashes(),
                )
            sync_service: SyncService | None = None
            app.state.session_service = SessionService(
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
                job_runner.images_lock,
                side_chat_service,
                terminal_service=terminal_service,
                session_files_store=app.state.session_files_store,
                files_available=code_token(settings) is not None,
                restore_handoff=restore_handoff,
                antigravity_service=antigravity_service,
                pinned_image_hashes=lambda: (
                    app.state.upload_pins.live_hashes()
                    | (
                        sync_service.live_image_hashes()
                        if sync_service is not None
                        else set()
                    )
                ),
            )

            app.state.station_service = StationService(
                sessions_store, entries_store, graph_store
            )
            app.state.stats_service = StatsService(
                sessions_store,
                entries_store,
                usage_store,
                claude_code_adapter.seen_limits,
            )

            async def check_graph_session(session_id: str) -> None:
                if runtimes.get(session_id).run is not None:
                    raise GraphRefused(
                        "A turn is running in this session — try again when it finishes",
                        409,
                        "turn_in_flight",
                    )
                if await jobs_store.running(session_id):
                    raise GraphRefused(
                        "Background jobs are still running in this session — try again when they finish",
                        409,
                        "jobs_running",
                    )

            async def delete_graph_session(session_id: str) -> None:
                result = await app.state.session_service.delete(
                    session_id, "delete-nodes"
                )
                if result is not None:
                    raise GraphRefused(
                        result.reason.get("error", "Could not delete session"),
                        result.status,
                        result.reason.get("code"),
                    )

            app.state.graph_service = GraphService(
                graph_store,
                sessions_store,
                settings_store,
                usage_store,
                extraction_service,
                delete_graph_session,
                check_graph_session,
            )

            def plugins_changed() -> None:
                notifications.publish(Notification(type="plugins-changed"))

            def plugin_message(plugin_id: str, topic: str, data: JsonValue) -> None:
                notifications.publish(
                    Notification(
                        type="plugin-message",
                        plugin_id=plugin_id,
                        topic=topic,
                        data=data,
                    )
                )

            plugin_service = PluginService(
                PluginsStore(settings.data_dir),
                settings.data_dir / "plugins",
                importlib.metadata.version("verstehen"),
                settings.plugins,
                plugins_changed,
                plugin_message,
                core_plugins=CORE_PLUGINS,
            )
            app.state.plugin_service = plugin_service

            async def read_accounts_status() -> list[ChatAccountStatus]:
                return [
                    ChatAccountStatus(
                        id=account.id,
                        label=account.label,
                        kind=account.kind,
                        usable=account.usable,
                    )
                    for account in await accounts_service.list()
                ]

            async def read_search_keys_status() -> ChatSearchKeysStatus:
                status = await app.state.search_keys_service.status()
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

            app.state.turn_service = turn_service = TurnService(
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
                jobs_store,
                job_runner,
                side_chat_service.snapshot,
                extraction_service,
                graph_store,
                prompt_edit_lock,
                settings.provider_events,
                plugin_service,
                accounts_status=read_accounts_status,
                search_keys_status=read_search_keys_status,
                saved_catalog=read_saved_catalog,
                terminal_available=code_token(settings) is not None,
                session_files_store=app.state.session_files_store,
                images_lock=job_runner.images_lock,
                antigravity_service=antigravity_service,
            )

            app.state.job_service = JobService(
                sessions_store,
                jobs_store,
                job_runner,
                runtimes,
                turn_service.delivery_service,
            )

            app.state.prompt_overrides_service = PromptOverridesService(
                settings_store,
                settings.data_dir,
                prompt_lock,
                sync_store,
                prompt_edit_lock,
            )
            app.state.graph_proposal_service = GraphProposalService(
                sessions_store,
                entries_store,
                graph_store,
                runtimes,
                notifications,
                extraction_service,
            )
            app.state.settings_proposal_service = SettingsProposalService(
                sessions_store,
                entries_store,
                settings_store,
                runtimes,
                notifications,
                app.state.provider_service,
                app.state.prompt_overrides_service,
                plugin_service,
                turn_service.delivery_service,
                settings.data_dir,
                prompt_edit_lock,
                terminal_available=code_token(settings) is not None,
            )
            sync_service = SyncService(
                sync_store,
                credentials_store,
                runtimes,
                notifications,
                settings.data_dir,
                prompt_lock=prompt_lock,
                prompt_edit_lock=prompt_edit_lock,
                images_lock=job_runner.images_lock,
                release_code_sessions=app.state.session_service.release_deleted_code_sessions,
            )
            app.state.sync_service = sync_service
            server_proxy = ServerProxy(sync_service)
            server_install_service = ServerInstallService(sync_store, sync_service)
            server_oauth_service = ServerOAuthService(server_proxy, callback_port)
            app.state.server_proxy = server_proxy
            app.state.server_install_service = server_install_service
            app.state.server_oauth_service = server_oauth_service
            if settings.server:
                database.on_sync_write = lambda: notifications.publish(
                    Notification(type="sync-changed")
                )
            else:
                database.on_sync_write = sync_service.notify_local_change
                sync_service.start()

            async def watch_settled_turns() -> None:
                async for event in notifications.subscribe():
                    if (
                        event
                        and event.type == "turn-settled"
                        and event.session_id
                        and event.kind != "chat"
                    ):
                        await plugin_service.turn_settled(event.session_id)

            turn_service.delivery_service.start_watching()
            settled_watcher = asyncio.create_task(watch_settled_turns())
            code_mcp = knowledge_mcp_app(
                path=CODE_MCP_PATH,
                read_sessions=sessions_store.list,
                read_session_by_id=sessions_store.get,
                read_entries=entries_store.list,
                read_ledger=graph_store.read,
                derive_graph=nodes_and_chains,
            )
            app.state.code_mcp = code_mcp
            antigravity_mcp = antigravity_mcp_app()
            app.state.antigravity_mcp = antigravity_mcp
            memory_trimmer = asyncio.create_task(trim_memory(database))
            try:
                await plugin_service.discover()
                async with (
                    code_mcp.router.lifespan_context(code_mcp),
                    antigravity_mcp.router.lifespan_context(antigravity_mcp),
                ):
                    yield
            finally:
                memory_trimmer.cancel()
                with suppress(asyncio.CancelledError):
                    await memory_trimmer
                settled_watcher.cancel()
                await terminal_service.close_all()
                await runtimes.close()
                await antigravity_service.close()
                await plugin_service.close()
                await server_oauth_service.close()
                await server_install_service.close()
                await sync_service.close()
                await turn_service.delivery_service.close()
                await extraction_service.close()
                await side_chat_service.close()
                await job_runner.close()
                if browser_download_service:
                    await browser_download_service.close()
                await title_service.close()
                claude_code_adapter.close()
                await chatgpt_sign_in_service.close()
                await chatgpt_adapter.close()

    app = FastAPI(lifespan=lifespan)
    app.state.settings = settings
    app.state.pairing_code_manager = PairingCodeManager()
    app.state.folder_picker = (
        folder_picker
        if folder_picker is not None
        else (
            StaticFolderPicker(settings.fake_folder_picker or None)
            if settings.fake_folder_picker is not None
            and not settings.desktop
            and not settings.server
            else None
        )
    )

    app.state.file_picker = (
        file_picker
        if file_picker is not None
        else (
            StaticFilePicker(settings.fake_file_picker)
            if settings.fake_file_picker is not None
            and not settings.desktop
            and not settings.server
            else None
        )
    )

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
            if path == ANTIGRAVITY_MCP_PATH:
                return await call_next(request)
            if is_agent_path(path):
                if code_token(settings) is None:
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
        )

    app.include_router(auth_router)
    app.include_router(sync_router)
    app.include_router(sync_status_router)
    app.include_router(server_setup_router)
    app.include_router(graph_router)
    app.include_router(tools_router)
    if not settings.desktop:
        app.include_router(demo_browser_router)
    app.include_router(router)
    app.include_router(sessions_router)
    app.include_router(stations_router)
    app.include_router(session_files_router)
    app.include_router(code_router)
    app.include_router(code_agent_router)
    app.router.routes.append(Route(CODE_MCP_PATH, endpoint=CodeMcpEndpoint()))
    app.router.routes.append(
        Route(ANTIGRAVITY_MCP_PATH, endpoint=AntigravityMcpEndpoint())
    )
    app.include_router(terminal_ws_router)
    app.include_router(settings_proposals_router)
    app.include_router(graph_proposals_router)
    app.include_router(images_router)
    app.include_router(jobs_router)
    app.include_router(side_chats_router)
    app.include_router(prompts_router)
    app.include_router(plugins_router)
    app.include_router(providers_router)
    app.include_router(claude_code_router)
    app.include_router(chatgpt_router)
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
