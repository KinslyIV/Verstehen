import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import (
    AbstractAsyncContextManager,
    AsyncExitStack,
    asynccontextmanager,
    nullcontext,
    suppress,
)
from datetime import UTC, datetime
from itertools import chain
from pathlib import Path

import httpx2
from pydantic import BaseModel, Field

from verstehen.providers.credentials import CredentialsStore
from verstehen.session.events import Notification, Notifications
from verstehen.session.runtime import RuntimeRegistry, SessionRuntime
from verstehen.store.database import wait_for_completion
from verstehen.store.rewinds import RemovedContent
from verstehen.store.sync import (
    AcceptedChange,
    ApplySummary,
    SyncChange,
    SyncState,
    SyncStatus,
    SyncStore,
    add_incoming_links,
)
from verstehen.sync.images import (
    enrich_legacy_image_refs,
    extract_image_refs,
    image_path,
    read_local_image,
    save_verified_image,
)
from verstehen.sync.prompts import (
    make_prompt_tx_hooks,
    record_prompt_snapshot,
)

logger = logging.getLogger(__name__)

DEFAULT_DEBOUNCE_SECONDS = 0.3
DEFAULT_FALLBACK_SECONDS = 60.0
DEFAULT_BACKOFF_SCHEDULE = (5.0, 15.0, 30.0, 60.0)


class ConnectionSnapshot(BaseModel):
    """The server URL, token and connection generation captured together under the lock."""

    server_url: str | None
    token: str | None = Field(repr=False)
    generation: int
    ssh_user: str | None = None
    ssh_port: int | None = None


def emit_sync_notifications(
    notifications: Notifications, summary: ApplySummary
) -> None:
    for kind, session_ids in (
        ("chats-changed", summary.chats_changed),
        ("jobs-changed", summary.jobs_changed),
        ("side-chats-changed", summary.side_chats_changed),
    ):
        for sid in sorted(session_ids):
            notifications.publish(
                Notification(type=kind, session_id=sid, from_sync=True)
            )
    if summary.graph_revision is not None:
        notifications.publish(
            Notification(
                type="graph-changed",
                revision=summary.graph_revision,
                from_sync=True,
            )
        )
    for folder_id in sorted(summary.syllabi_changed):
        notifications.publish(
            Notification(
                type="syllabus-changed",
                folder_id=folder_id,
                from_sync=True,
            )
        )


def _is_busy(runtime: SessionRuntime) -> bool:
    return (
        runtime.run is not None or runtime.compaction is not None or runtime.rewinding
    )


@asynccontextmanager
async def lock_sync_sessions(
    runtimes: RuntimeRegistry, session_ids: set[str]
) -> AsyncIterator[set[str]]:
    """Lock affected sessions in ID order and report which changes must wait."""
    async with AsyncExitStack() as stack:
        busy: set[str] = set()
        for sid in sorted(session_ids):
            runtime = runtimes.get(sid)
            await stack.enter_async_context(runtime.lock)
            if _is_busy(runtime):
                busy.add(sid)
        yield busy


class SyncRefused(Exception):
    """The server will not sync with this device; the status says why."""

    def __init__(self, message: str, status: SyncStatus = "error"):
        super().__init__(message)
        self.status: SyncStatus = status


def _check_response(response: httpx2.Response) -> None:
    if response.status_code == 409:
        body = response.json()
        if body.get("code") == "schema_mismatch":
            message = body.get("error", "Schema version mismatch; update Verstehen.")
            raise SyncRefused(message, "update_required")
        if body.get("code") == "missing_images":
            message = body.get("error", "Referenced image blobs missing on server.")
            raise SyncRefused(message)
    if response.status_code == 401:
        raise SyncRefused("Device token was rejected or revoked.")
    response.raise_for_status()


class SyncService:
    """Coordinate laptop two-way sync: pull-first cycle, SSE listener, and active-turn deferral."""

    def __init__(
        self,
        sync_store: SyncStore,
        credentials_store: CredentialsStore,
        runtimes: RuntimeRegistry,
        notifications: Notifications,
        data_dir: Path,
        *,
        prompt_lock: asyncio.Lock | None = None,
        prompt_edit_lock: asyncio.Lock,
        images_lock: asyncio.Lock | None = None,
        client_factory: Callable[[], httpx2.AsyncClient] = lambda: httpx2.AsyncClient(
            trust_env=False
        ),
        debounce_seconds: float = DEFAULT_DEBOUNCE_SECONDS,
        fallback_seconds: float = DEFAULT_FALLBACK_SECONDS,
        backoff_schedule: tuple[float, ...] = DEFAULT_BACKOFF_SCHEDULE,
        release_code_sessions: Callable[[set[str]], Awaitable[None]] | None = None,
        forget_rewound: Callable[[str, RemovedContent], None] | None = None,
        receive_rewinds: Callable[
            [list[SyncChange]], AbstractAsyncContextManager[set[str]]
        ]
        | None = None,
    ):
        self.sync_store = sync_store
        self.credentials_store = credentials_store
        self.runtimes = runtimes
        self.notifications = notifications
        self.data_dir = data_dir
        self._prompt_lock = prompt_lock or asyncio.Lock()
        self._edit_lock = prompt_edit_lock
        self._images_lock = images_lock or asyncio.Lock()
        self._client_factory = client_factory
        self._debounce_seconds = debounce_seconds
        self._fallback_seconds = fallback_seconds
        self._backoff_schedule = backoff_schedule
        self._release_code_sessions = release_code_sessions
        self._forget_rewound = forget_rewound
        self._receive_rewinds = receive_rewinds or (lambda _: nullcontext(set()))
        self._releases: set[asyncio.Task[None]] = set()

        self.lifecycle_lock = asyncio.Lock()
        self.connection_generation = 0
        self._sync_lock = asyncio.Lock()
        self._deferred: dict[str, list[SyncChange]] = {}
        self._pinned_pull_hashes: set[str] = set()
        self._seen_seq: int = 0
        self._closed = False
        self._local_changed = asyncio.Event()
        self._local_watch_task: asyncio.Task[None] | None = None
        self._sse_task: asyncio.Task[None] | None = None
        self._fallback_task: asyncio.Task[None] | None = None

        self.peer_streams: dict[str, int] = {}
        self.peer_activity: dict[str, float] = {}
        self.remote_stream: str | None = None
        self.remote_owner_id: str | None = None

    def note_peer_activity(self, identity: str) -> None:
        self.peer_activity[identity] = asyncio.get_running_loop().time()

    def owner_connection(self, owner_id: str) -> tuple[bool, float, str]:
        connected = owner_id in self.peer_streams or owner_id == self.remote_stream
        return (
            connected,
            self.peer_activity.get(owner_id, float("-inf")),
            "Server" if owner_id == self.remote_owner_id else "",
        )

    def stream_peer(self, sync_id: str, delta: int) -> None:
        count = self.peer_streams.get(sync_id, 0) + delta
        if count:
            self.peer_streams[sync_id] = count
        else:
            self.peer_streams.pop(sync_id, None)
        self.publish_status_changed()

    def live_image_hashes(self) -> set[str]:
        """Blobs a pull is downloading or a deferred session still needs; deleting another session keeps them."""
        queued = chain.from_iterable(self._deferred.values())
        return self._pinned_pull_hashes | {
            sha256 for sha256, _ in extract_image_refs(queued)
        }

    @property
    def deferred_sessions(self) -> list[str]:
        return sorted(self._deferred)

    def start(self) -> None:
        if self._local_watch_task is None:
            self._local_watch_task = asyncio.create_task(self._watch_local_events())
        self._ensure_remote_loops()

    def _ensure_remote_loops(self) -> None:
        if self._closed:
            return
        if self._sse_task is None or self._sse_task.done():
            self._sse_task = asyncio.create_task(self._sse_loop())
        if self._fallback_task is None or self._fallback_task.done():
            self._fallback_task = asyncio.create_task(self._fallback_loop())

    async def _cancel_loops(self, *others: asyncio.Task[None] | None) -> None:
        """Cancel the remote loops, and any other given task, and wait for them to stop."""
        tasks = [t for t in (self._sse_task, self._fallback_task, *others) if t]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def publish_status_changed(self) -> None:
        self.notifications.publish(Notification(type="sync-status-changed"))

    async def configure(
        self,
        server_url: str,
        token: str,
        *,
        ssh_user: str | None = None,
        ssh_port: int | None = None,
        server_device_id: str | None = None,
    ) -> SyncState:
        """Save server URL and bearer token, seed pre-existing local data, and enable sync."""
        async with self.lifecycle_lock:
            return await self.configure_locked(
                server_url,
                token,
                ssh_user=ssh_user,
                ssh_port=ssh_port,
                server_device_id=server_device_id,
            )

    async def configure_locked(
        self,
        server_url: str,
        token: str,
        *,
        ssh_user: str | None = None,
        ssh_port: int | None = None,
        server_device_id: str | None = None,
    ) -> SyncState:
        """Run configure() for a caller that already holds lifecycle_lock."""
        cleaned_url = server_url.strip().rstrip("/")
        self.connection_generation += 1
        previous = await self.sync_store.read_state()
        switching = previous.server_url != cleaned_url
        self.sync_store.configure_committed = False
        try:
            if switching:
                await self._cancel_loops()
            async with self._sync_lock, self._prompt_lock:
                previous_token = self.credentials_store.sync_token()
                self.credentials_store.set_sync_token(token)
                try:
                    await self.sync_store.configure(
                        cleaned_url,
                        ssh_user=ssh_user,
                        ssh_port=ssh_port,
                        server_device_id=server_device_id,
                    )
                finally:
                    if not self.sync_store.configure_committed:
                        self.credentials_store.set_sync_token(previous_token)
                    elif switching:
                        self.remote_owner_id = None
                        self.peer_activity.clear()
                        self._deferred.clear()
                        self._seen_seq = 0
                await self.sync_store.seed_initial_snapshot(
                    keep_prompt_changes=not switching
                )
                await record_prompt_snapshot(self.sync_store, self.data_dir)
        finally:
            if self.sync_store.configure_committed or previous.server_url:
                self._ensure_remote_loops()
                self.notify_local_change()
        self.publish_status_changed()
        return await self.sync_store.read_state()

    async def capture_connection(self) -> ConnectionSnapshot:
        """Read URL, token and generation atomically; compare the generation later under the lock."""
        async with self.lifecycle_lock:
            state = await self.sync_store.read_state()
            return ConnectionSnapshot(
                server_url=state.server_url,
                token=self.credentials_store.sync_token(),
                generation=self.connection_generation,
                ssh_user=state.ssh_user,
                ssh_port=state.ssh_port,
            )

    async def update_ssh_meta(
        self,
        ssh_user: str | None,
        ssh_port: int | None,
        server_device_id: str | None = None,
    ) -> SyncState:
        state = await self.sync_store.update_ssh_meta(
            ssh_user, ssh_port, server_device_id
        )
        self.publish_status_changed()
        return state

    def _client(self, server_url: str, token: str) -> httpx2.AsyncClient:
        client = self._client_factory()
        client.base_url = server_url
        client.headers["Authorization"] = f"Bearer {token}"
        return client

    async def disconnect(self) -> SyncState:
        """Stop remote sync loops, best-effort revoke server device, and clear sync config."""
        async with self.lifecycle_lock:
            self.connection_generation += 1
            await self._cancel_loops()
            async with self._sync_lock:
                state = await self.sync_store.read_state()
                token = self.credentials_store.sync_token()
                if state.server_url and state.server_device_id and token:
                    with suppress(Exception):
                        async with self._client(state.server_url, token) as client:
                            await client.delete(
                                f"/api/auth/devices/{state.server_device_id}",
                                timeout=5.0,
                            )
                self.credentials_store.set_sync_token(None)
                self.remote_owner_id = None
                self.peer_activity.clear()
                self._deferred.clear()
                self._seen_seq = 0
                cleared = await self.sync_store.clear_config()
                self.publish_status_changed()
                return cleared

    def notify_local_change(self) -> None:
        """Ask for a sync once local SQLite commits have been quiet for the debounce window."""
        self._local_changed.set()

    async def _safe_sync_now(self) -> None:
        try:
            await self.sync_now()
        except Exception:
            logger.exception("Background sync cycle failed")

    async def _watch_local_events(self) -> None:
        async for event in self.notifications.subscribe():
            if event is None or event.from_sync or not event.session_id:
                continue
            if event.type == "turn-settled" or (
                event.type == "compaction-changed" and event.running is False
            ):
                try:
                    await self.flush_deferred(event.session_id)
                except Exception:
                    logger.exception(
                        "Deferred sync flush failed for session %s", event.session_id
                    )
                self.notify_local_change()

    async def _fallback_loop(self) -> None:
        """Debounce local writes without postponing the periodic sync indefinitely."""
        clock = asyncio.get_running_loop().time
        deadline = wake_at = clock() + self._fallback_seconds
        while not self._closed:
            try:
                async with asyncio.timeout_at(wake_at):
                    await self._local_changed.wait()
                self._local_changed.clear()
                wake_at = min(clock() + self._debounce_seconds, deadline)
            except TimeoutError:
                await self._safe_sync_now()
                deadline = wake_at = clock() + self._fallback_seconds

    async def _sse_loop(self) -> None:
        attempt = 0
        while not self._closed:
            state = await self.sync_store.read_state()
            token = self.credentials_store.sync_token()
            if not state.server_url or not token:
                await asyncio.sleep(2.0)
                continue
            with suppress(Exception):
                async with self._client(state.server_url, token) as client:
                    async with client.stream(
                        "GET",
                        "/api/events",
                        timeout=None,
                        headers={"X-Verstehen-Sync-Id": state.device_id},
                    ) as response:
                        response.raise_for_status()
                        self.remote_stream = response.headers.get("X-Verstehen-Sync-Id")
                        self.remote_owner_id = self.remote_stream
                        self.publish_status_changed()
                        try:
                            await self._safe_sync_now()
                            event_name = ""
                            async for line in response.aiter_lines():
                                if line.startswith("event:"):
                                    event_name = line.partition(":")[2].strip()
                                elif line.startswith(("data:", ":")):
                                    attempt = 0
                                elif not line:
                                    if event_name == "sync-changed":
                                        await self._safe_sync_now()
                                    event_name = ""
                        finally:
                            self.remote_stream = None
                            self.publish_status_changed()
            delay = self._backoff_schedule[
                min(attempt, len(self._backoff_schedule) - 1)
            ]
            attempt += 1
            await asyncio.sleep(delay)

    def _make_prompt_hooks(self):
        return make_prompt_tx_hooks(self.data_dir)

    async def _apply_pulled(
        self,
        changes: list[SyncChange],
        deferred: dict[str, list[SyncChange]],
        seen_seq: int,
        accepted: list[AcceptedChange] | None = None,
    ) -> ApplySummary:
        """Commit changes, then advance both pull cursors. A cancelled caller
        keeps its locks until the commit and its follow-up have settled.
        """
        deferred_seqs = [c.change_seq for queue in deferred.values() for c in queue]
        write_winners, rollback_winners = self._make_prompt_hooks()
        async with self._edit_lock, self._images_lock:
            work = asyncio.create_task(
                self.sync_store.apply_pulled_changes(
                    changes,
                    advance_pulled_seq=min(deferred_seqs, default=seen_seq + 1) - 1,
                    accepted=accepted,
                    on_prompt_winners=write_winners,
                    on_prompt_rollback=rollback_winners,
                )
            )
            cancelled = await wait_for_completion(work)
            if work.exception() is None:
                summary = work.result()
                self._seen_seq, self._deferred = seen_seq, deferred
                if summary.deleted_code_sessions and self._release_code_sessions:
                    release = asyncio.create_task(
                        self._release_deleted(summary.deleted_code_sessions)
                    )
                    self._releases.add(release)
                    release.add_done_callback(self._releases.discard)
                if self._forget_rewound is not None:
                    for session_id, removed in summary.rewound.items():
                        self._forget_rewound(session_id, removed)
                emit_sync_notifications(self.notifications, summary)
            if cancelled:
                raise asyncio.CancelledError
            return work.result()

    async def _release_deleted(self, session_ids: set[str]) -> None:
        assert self._release_code_sessions is not None
        try:
            await self._release_code_sessions(session_ids)
        except Exception:
            logger.exception("Releasing deleted Code sessions failed")

    async def _wait_for_releases(self) -> None:
        """Wait for the release tasks; a cancel here leaves them running."""
        if self._releases:
            await asyncio.wait(set(self._releases))

    async def _flush_deferred_unlocked(self, session_id: str) -> int:
        queued = self._deferred.get(session_id)
        if not queued:
            return 0
        linked = await self.sync_store.job_sessions(queued)
        async with (
            self._prompt_lock,
            lock_sync_sessions(
                self.runtimes, {session_id}.union(*linked.values())
            ) as busy,
        ):
            if busy:
                return 0
            async with self._receive_rewinds(queued) as winding_down:
                if winding_down:
                    return 0
                remaining = {s: q for s, q in self._deferred.items() if s != session_id}
                summary = await self._apply_pulled(queued, remaining, self._seen_seq)
        await self._wait_for_releases()
        return summary.applied

    async def flush_deferred(self, session_id: str) -> int:
        """Apply deferred remote changes for a session once its runtime is idle."""
        async with self._sync_lock:
            return await self._flush_deferred_unlocked(session_id)

    async def _download_missing_images(
        self, client: httpx2.AsyncClient, image_refs: list[tuple[str, str]]
    ) -> None:
        for sha256, ext in image_refs:
            if image_path(self.data_dir, sha256, ext).is_file():
                continue
            response = await client.get(f"/api/images/{sha256}.{ext}")
            if response.status_code == 404:
                raise RuntimeError(
                    f"Referenced image {sha256}.{ext} is missing on server."
                )
            response.raise_for_status()
            await asyncio.to_thread(
                save_verified_image, self.data_dir, sha256, ext, response.content
            )

    async def _upload_referenced_images(
        self, client: httpx2.AsyncClient, changes: list[SyncChange]
    ) -> None:
        for sha256, ext in extract_image_refs(changes, self.data_dir):
            data = await asyncio.to_thread(read_local_image, self.data_dir, sha256, ext)
            if data is None:
                raise RuntimeError(
                    f"Referenced image {sha256}.{ext} is missing locally."
                )
            response = await client.post(
                f"/api/sync/images/{sha256}.{ext}",
                content=data,
                headers={"Content-Type": f"image/{ext}"},
            )
            response.raise_for_status()

    async def sync_now(self) -> SyncState:
        """Run one full pull-then-push sync cycle against the configured server."""
        async with self._sync_lock:
            state = await self.sync_store.read_state()
            token = self.credentials_store.sync_token()
            if not state.server_url or not token:
                return state
            schema = await self.sync_store.schema_version()
            self._seen_seq = max(self._seen_seq, state.last_pulled_seq)
            await self.sync_store.update_state(status="syncing")
            self.publish_status_changed()

            status: SyncStatus = "idle"
            error: str | None = None
            try:
                for sid in list(self._deferred):
                    try:
                        await self._flush_deferred_unlocked(sid)
                    except Exception:
                        logger.exception(
                            "Deferred sync retry failed for session %s", sid
                        )
                async with self._prompt_lock:
                    await record_prompt_snapshot(self.sync_store, self.data_dir)
                async with self._client(state.server_url, token) as client:
                    client.headers["X-Verstehen-Sync-Id"] = state.device_id
                    await self._pull_all(client, schema)
                    await self._push_all(client, state.device_id, schema)
            except SyncRefused as refusal:
                status, error = refusal.status, str(refusal)
            except httpx2.HTTPError as failure:
                status, error = "offline", str(failure)
            except Exception as failure:
                logger.exception("Sync failed")
                status, error = "error", str(failure)

            succeeded = status == "idle"
            await self.sync_store.update_state(
                status=status,
                last_error=error,
                clear_error=succeeded,
                last_sync_at=datetime.now(UTC) if succeeded else None,
            )
            self.publish_status_changed()
            return await self.sync_store.read_state()

    async def _pull_all(self, client: httpx2.AsyncClient, schema: int) -> None:
        has_more = True
        while has_more:
            response = await client.get(
                "/api/sync/pull",
                params={"since": self._seen_seq, "schema_version": schema},
            )
            _check_response(response)
            data = response.json()
            server_schema = int(data["schema_version"])
            if server_schema != schema:
                raise SyncRefused(
                    f"Schema mismatch: local {schema}, server {server_schema}.",
                    "update_required",
                )
            if peer := response.headers.get("X-Verstehen-Sync-Id"):
                self.remote_owner_id = peer
                self.note_peer_activity(peer)
            changes = [SyncChange.model_validate(item) for item in data["changes"]]
            accepted = [
                AcceptedChange.model_validate(item) for item in data["accepted_changes"]
            ]
            image_refs = extract_image_refs(changes)
            try:
                async with self._images_lock:
                    self._pinned_pull_hashes.update(digest for digest, _ in image_refs)
                await self._download_missing_images(client, image_refs)
                session_ids = {
                    c.session_id for c in changes if c.session_id is not None
                }
                linked = await self.sync_store.job_sessions(changes)
                add_incoming_links(linked, changes)
                for queued in self._deferred.values():
                    add_incoming_links(linked, queued)
                session_ids = session_ids.union(*linked.values())
                async with (
                    self._prompt_lock,
                    lock_sync_sessions(self.runtimes, session_ids) as busy,
                ):
                    waiting = busy | set(self._deferred)
                    async with self._receive_rewinds(
                        [c for c in changes if c.session_id not in waiting]
                    ) as winding_down:
                        waiting |= winding_down
                        deferred = {s: q.copy() for s, q in self._deferred.items()}
                        ready: list[SyncChange] = []
                        for change in changes:
                            sid = change.session_id
                            if change.entity == "job":
                                blocked = linked.get(change.entity_id, set()) & waiting
                                sid = min(blocked, default=None)
                            if sid is not None and sid in waiting:
                                deferred.setdefault(sid, []).append(change)
                            else:
                                ready.append(change)
                        seen_seq = max(self._seen_seq, int(data["latest_seq"]))
                        await self._apply_pulled(ready, deferred, seen_seq, accepted)
            finally:
                self._pinned_pull_hashes.clear()
            await self._wait_for_releases()
            has_more = bool(data["has_more"])

    async def _push_all(
        self, client: httpx2.AsyncClient, device_id: str, schema: int
    ) -> None:
        server_deferred: set[str] = set()
        while True:
            busy = {s for s, rt in self.runtimes.runtimes.items() if _is_busy(rt)}
            batch = await self.sync_store.list_pending_push(
                exclude_sessions=busy | set(self._deferred) | server_deferred
            )
            if not batch:
                return
            wire_batch = await asyncio.to_thread(
                enrich_legacy_image_refs, batch, self.data_dir
            )
            await self._upload_referenced_images(client, wire_batch)
            response = await client.post(
                "/api/sync/push",
                json={
                    "device_id": device_id,
                    "schema_version": schema,
                    "pulled_seq": self._seen_seq,
                    "changes": [c.model_dump(mode="json") for c in wire_batch],
                },
            )
            _check_response(response)
            data = response.json()
            accepted = [
                AcceptedChange.model_validate(item)
                for item in data.get("accepted_changes", ())
            ]
            newly_deferred = set(data.get("deferred_session_ids", ())) - server_deferred
            server_deferred |= newly_deferred
            if accepted:
                async with self._prompt_lock, self._edit_lock:
                    write_winners, rollback_winners = self._make_prompt_hooks()
                    summary = await self.sync_store.mark_pushed_and_reconcile(
                        batch,
                        accepted,
                        on_prompt_winners=write_winners,
                        on_prompt_rollback=rollback_winners,
                    )
                emit_sync_notifications(self.notifications, summary)
            elif not newly_deferred:
                return

    async def close(self) -> None:
        self._closed = True
        await self._cancel_loops(self._local_watch_task)
        async with self._edit_lock:
            pass
        await self._wait_for_releases()
