import asyncio
from contextlib import nullcontext
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse, Response

from verstehen.api.sessions import ApiError, Ok
from verstehen.session.rewind import RewindService
from verstehen.session.runtime import RuntimeRegistry
from verstehen.store.sync import (
    AcceptedChange,
    InboundPush,
    InvalidSyncPayloadError,
    SyncChange,
    SyncStatus,
    SyncStore,
)
from verstehen.store.sync_log import SESSION_OWNED_ENTITIES
from verstehen.sync.images import (
    MAX_IMAGE_BYTES,
    enrich_legacy_image_refs,
    extract_image_refs,
    missing_local_images,
    save_verified_image,
)
from verstehen.sync.prompts import make_prompt_tx_hooks, record_prompt_snapshot
from verstehen.sync.service import (
    SyncService,
    emit_sync_notifications,
    lock_sync_sessions,
)


def get_sync_service(request: Request) -> SyncService:
    return request.app.state.sync_service


def get_sync_store(request: Request) -> SyncStore:
    return request.app.state.sync_store


SyncServiceDependency = Annotated[SyncService, Depends(get_sync_service)]
SyncStoreDependency = Annotated[SyncStore, Depends(get_sync_store)]

router = APIRouter(responses={401: {"model": ApiError}, 404: {"model": ApiError}})
status_router = APIRouter(
    responses={400: {"model": ApiError}, 404: {"model": ApiError}}
)


class SchemaMismatchError(ApiError):
    code: Literal["schema_mismatch"] = "schema_mismatch"
    server_schema_version: int
    client_schema_version: int


class MissingImagesError(ApiError):
    code: Literal["missing_images"] = "missing_images"
    missing: list[str]


class InvalidSyncPayloadResponse(ApiError):
    code: Literal["invalid_sync_payload"] = "invalid_sync_payload"


class PushRequest(BaseModel):
    device_id: str = Field(min_length=1)
    schema_version: int
    pulled_seq: int = Field(default=0, ge=0)
    changes: list[SyncChange]


class PushResponse(BaseModel):
    accepted: int
    skipped: int
    server_seq: int
    schema_version: int
    deferred_session_ids: list[str] = Field(default_factory=list)
    accepted_changes: list[AcceptedChange] = Field(default_factory=list)


class PullResponse(BaseModel):
    changes: list[SyncChange]
    accepted_changes: list[AcceptedChange]
    latest_seq: int
    schema_version: int
    has_more: bool


SYNC_ID_HEADER = "X-Verstehen-Sync-Id"


async def identify_sync_peer(request: Request, sync_id: str | None) -> bool:
    if sync_id is None:
        return True
    state = request.app.state
    pairing_id = request.state.device_id
    if sync_id == await state.sync_store.device_id():
        return False
    if not await state.devices_store.bind_sync_identity(pairing_id, sync_id):
        return False
    state.sync_service.note_peer_activity(sync_id)
    return True


def invalid_sync_identity() -> JSONResponse:
    return JSONResponse({"error": "Sync identity does not match this pairing."}, 409)


def _missing_images_response(missing: list[str]) -> JSONResponse:
    return JSONResponse(
        MissingImagesError(
            error="Referenced image blobs must be uploaded before pushing.",
            missing=missing,
        ).model_dump(),
        status_code=409,
    )


def _applicable_changes(
    changes: list[SyncChange],
    tombstoned: set[str],
    busy_sessions: set[str],
) -> list[SyncChange]:
    """Changes the server will apply: not for a deleted session (its delete row itself still counts) or a busy one."""
    return [
        change
        for change in changes
        if (sid := change.session_id) is None
        or sid not in busy_sessions
        and not (
            sid in tombstoned
            and change.entity in SESSION_OWNED_ENTITIES
            and not (change.entity == "session" and change.op == "delete")
        )
    ]


def _schema_mismatch_response(server_version: int, client_version: int) -> JSONResponse:
    return JSONResponse(
        SchemaMismatchError(
            error=f"Schema version mismatch: server is v{server_version}, client is v{client_version}.",
            server_schema_version=server_version,
            client_schema_version=client_version,
        ).model_dump(),
        status_code=409,
    )


@router.post(
    "/api/sync/push",
    response_model=PushResponse,
    responses={
        400: {"model": InvalidSyncPayloadResponse},
        409: {"model": SchemaMismatchError | MissingImagesError},
    },
)
async def sync_push(
    body: PushRequest,
    request: Request,
    sync_store: SyncStoreDependency,
):
    server_schema = await sync_store.schema_version()
    if body.schema_version != server_schema:
        return _schema_mismatch_response(server_schema, body.schema_version)

    sync_id = request.headers.get(SYNC_ID_HEADER)
    if sync_id is not None and (
        sync_id != body.device_id or not await identify_sync_peer(request, sync_id)
    ):
        return invalid_sync_identity()

    data_dir = request.app.state.data_dir
    runtimes: RuntimeRegistry = request.app.state.runtimes
    prompt_lock: asyncio.Lock = request.app.state.prompt_lock
    rewind_service: RewindService = request.app.state.rewind_service
    origin_device_id = str(request.state.device_id)
    write_winners, rollback_winners = make_prompt_tx_hooks(data_dir)

    try:
        push = InboundPush(body.changes)
        job_sessions = await sync_store.job_sessions(push.changes)
        linked_sessions = set().union(*job_sessions.values())
        async with (
            prompt_lock,
            lock_sync_sessions(
                runtimes, push.session_ids | linked_sessions
            ) as busy_sessions,
            rewind_service.receiving(
                [c for c in push.changes if c.session_id not in busy_sessions]
            ) as winding_down,
            request.app.state.prompt_edit_lock,
        ):
            busy_sessions |= winding_down
            tombstoned = await sync_store.tombstoned_sessions(push.session_ids)
            applicable = _applicable_changes(push.changes, tombstoned, busy_sessions)
            image_refs = extract_image_refs(applicable, data_dir)
            affects_jobs = any(
                change.entity in ("job", "session_job", "rewind")
                or (change.entity == "session" and change.op == "delete")
                for change in applicable
            )
            async with (
                request.app.state.images_lock
                if image_refs or affects_jobs
                else nullcontext()
            ):
                if image_refs:
                    missing = await asyncio.to_thread(
                        missing_local_images, data_dir, image_refs
                    )
                    if missing:
                        return _missing_images_response(missing)
                (
                    accepted,
                    skipped,
                    server_seq,
                    summary,
                ) = await sync_store.apply_server_push(
                    push,
                    origin_device_id=origin_device_id,
                    pulled_seq=body.pulled_seq,
                    busy_sessions=busy_sessions,
                    on_prompt_winners=write_winners,
                    on_prompt_rollback=rollback_winners,
                )
    except InvalidSyncPayloadError as error:
        return JSONResponse(
            InvalidSyncPayloadResponse(error=str(error)).model_dump(),
            status_code=400,
        )

    for session_id, removed in summary.rewound.items():
        rewind_service.forget(session_id, removed)
    emit_sync_notifications(request.app.state.notifications, summary)

    return PushResponse(
        accepted=accepted,
        skipped=skipped,
        server_seq=server_seq,
        schema_version=server_schema,
        deferred_session_ids=summary.deferred_session_ids,
        accepted_changes=summary.accepted_changes,
    )


@router.get(
    "/api/sync/pull",
    response_model=PullResponse,
    responses={409: {"model": SchemaMismatchError}},
)
async def sync_pull(
    request: Request,
    response: Response,
    sync_store: SyncStoreDependency,
    schema_version: int = Query(...),
    since: int = Query(default=0, ge=0),
    limit: int = Query(default=500, ge=1, le=2000),
):
    server_schema = await sync_store.schema_version()
    if schema_version != server_schema:
        return _schema_mismatch_response(server_schema, schema_version)

    if not await identify_sync_peer(request, request.headers.get(SYNC_ID_HEADER)):
        return invalid_sync_identity()
    response.headers[SYNC_ID_HEADER] = await sync_store.device_id()

    prompt_lock: asyncio.Lock = request.app.state.prompt_lock
    async with prompt_lock:
        await record_prompt_snapshot(sync_store, request.app.state.data_dir)

    origin_device_id = str(request.state.device_id)
    changes, latest_seq, has_more = await sync_store.list_changes_since(
        since, exclude_device_id=origin_device_id, limit=limit
    )
    changes = await asyncio.to_thread(
        enrich_legacy_image_refs, changes, request.app.state.data_dir
    )
    return PullResponse(
        changes=changes,
        accepted_changes=await sync_store.list_accepted(
            origin_device_id, since, latest_seq
        ),
        latest_seq=latest_seq,
        schema_version=server_schema,
        has_more=has_more,
    )


@router.post(
    "/api/sync/images/{sha256}.{ext}",
    response_model=Ok,
    responses={400: {"model": ApiError}},
)
async def sync_upload_image(sha256: str, ext: str, request: Request):
    data = await request.body()
    if len(data) > MAX_IMAGE_BYTES:
        return JSONResponse({"error": "Image exceeds 25 MiB."}, status_code=400)
    try:
        async with request.app.state.images_lock:
            await asyncio.to_thread(
                save_verified_image, request.app.state.data_dir, sha256, ext, data
            )
    except ValueError as error:
        return JSONResponse({"error": str(error)}, status_code=400)
    return Ok()


class SyncStatusResponse(BaseModel):
    enabled: bool
    device_id: str
    server_url: str | None
    status: SyncStatus
    last_pushed_seq: int
    last_pulled_seq: int
    last_error: str | None
    last_sync_at: datetime | None
    pending_changes: int
    deferred_sessions: list[str]
    ssh_user: str | None = None
    ssh_port: int | None = None
    server_device_id: str | None = None
    device_identity_missing: bool = False


async def build_sync_status(
    sync_store: SyncStore, sync_service: SyncService
) -> SyncStatusResponse:
    state = await sync_store.read_state()
    pending = await sync_store.count_pending_push()
    enabled = bool(state.server_url and sync_service.credentials_store.sync_token())
    return SyncStatusResponse(
        enabled=enabled,
        **state.model_dump(),
        pending_changes=pending,
        deferred_sessions=sync_service.deferred_sessions,
        device_identity_missing=enabled and state.server_device_id is None,
    )


@status_router.get("/api/sync/status", response_model=SyncStatusResponse)
async def get_sync_status(
    sync_store: SyncStoreDependency,
    sync_service: SyncServiceDependency,
) -> SyncStatusResponse:
    return await build_sync_status(sync_store, sync_service)


@status_router.post("/api/sync/now", response_model=SyncStatusResponse)
async def trigger_sync_now(
    sync_store: SyncStoreDependency,
    sync_service: SyncServiceDependency,
):
    state = await sync_store.read_state()
    if not state.server_url or not sync_service.credentials_store.sync_token():
        return JSONResponse(
            {"error": "Sync is not configured."},
            status_code=400,
        )
    await sync_service.sync_now()
    return await build_sync_status(sync_store, sync_service)
