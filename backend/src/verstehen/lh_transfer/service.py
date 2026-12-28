import asyncio
from collections.abc import Callable
from contextlib import AsyncExitStack
from pathlib import Path
from typing import TypeVar

from verstehen.lh_transfer.files import check_files
from verstehen.lh_transfer.graph import graph_files as graph_files
from verstehen.lh_transfer.models import (
    ApplyInput as ApplyInput,
)
from verstehen.lh_transfer.models import (
    LocalSnapshot,
    PreparedTransfer,
)
from verstehen.lh_transfer.models import (
    PreviewInput as PreviewInput,
)
from verstehen.lh_transfer.models import (
    StalePreview as StalePreview,
)
from verstehen.lh_transfer.models import (
    TransferPreview as TransferPreview,
)
from verstehen.lh_transfer.models import (
    TransferResult as TransferResult,
)
from verstehen.lh_transfer.paths import (
    default_folder as default_folder,
)
from verstehen.lh_transfer.paths import (
    json_bytes as json_bytes,
)
from verstehen.lh_transfer.paths import (
    require_stopped as require_stopped,
)
from verstehen.lh_transfer.preparation import (
    PreparedWrites,
    build_writes,
    prepare_transfer,
    validate_selection,
)
from verstehen.session.runtime import RuntimeRegistry
from verstehen.store.backup import backup_database
from verstehen.store.database import DATABASE_FILE, Database, wait_for_completion
from verstehen.store.transfer import (
    append_contents,
    append_note_paths,
    read_transfer_snapshot,
    record_prompt,
    set_prompt_switches,
    transfer_version,
    verify_transfer_histories,
    verify_transfer_version,
)

T = TypeVar("T")


async def finish_io(work: Callable[[], T]) -> T:
    task = asyncio.create_task(asyncio.to_thread(work))
    if await wait_for_completion(task):
        task.exception()
        raise asyncio.CancelledError
    return task.result()


class TransferService:
    """Capture stable stores, prepare portable writes off-thread, then commit one checked transfer."""

    def __init__(
        self,
        database: Database,
        data_dir: Path,
        runtimes: RuntimeRegistry,
        on_import: Callable[[], None] | None = None,
        prompt_locks: tuple[asyncio.Lock, ...] = (),
    ):
        self.database = database
        self.data_dir = data_dir
        self.runtimes = runtimes
        self.on_import = on_import
        self.prompt_locks = prompt_locks
        self.lock = asyncio.Lock()

    async def capture(self) -> LocalSnapshot:
        initial = await transfer_version(self.database)
        stored = await asyncio.to_thread(
            read_transfer_snapshot, self.data_dir / DATABASE_FILE, self.data_dir
        )
        busy = frozenset(
            item.session.id
            for item in stored.contents.sessions
            if self.busy(item.session.id)
        )
        if await transfer_version(self.database) != initial:
            raise StalePreview(
                "Verstehen changed while preparing the preview. Reload the preview."
            )
        return LocalSnapshot(
            stored.contents,
            stored.switches,
            stored.notes_states,
            stored.notes_root,
            stored.retired,
            stored.is_paired,
            busy,
            initial,
        )

    def busy(self, id: str) -> bool:
        runtime = self.runtimes.get(id)
        return (
            runtime.turn_in_flight
            or runtime.compaction is not None
            or runtime.rewinding
        )

    async def prepare(self, body: PreviewInput) -> PreparedTransfer:
        local = await self.capture()
        prepared = await asyncio.to_thread(prepare_transfer, body, local, self.data_dir)
        if await transfer_version(self.database) != local.version:
            raise StalePreview(
                "Verstehen changed while preparing the preview. Reload the preview."
            )
        return prepared

    async def build(
        self, prepared: PreparedTransfer, body: ApplyInput
    ) -> PreparedWrites:
        return await asyncio.to_thread(build_writes, prepared, body)

    async def preview(self, body: PreviewInput) -> TransferPreview:
        async with self.lock:
            prepared = await self.prepare(body)
            selected = [row.id for row in prepared.preview.sessions if row.checked]
            defaults = ApplyInput(
                direction=body.direction,
                folder=str(prepared.folder),
                fingerprint=prepared.preview.fingerprint,
                sessions=selected,
                notes=True,
            )
            writes = await self.build(prepared, defaults)
            prepared.preview.warnings = writes.warnings
            prepared.preview.note_warnings = writes.note_warnings
            return prepared.preview

    async def lock_sessions(
        self, stack: AsyncExitStack, prepared: PreparedTransfer, body: ApplyInput
    ) -> None:
        ids = {
            prepared.plans[id].row.target_id if body.direction == "import" else id
            for id in body.sessions
        }
        for id in sorted(ids):
            await stack.enter_async_context(self.runtimes.get(id).lock)
            if self.busy(id):
                raise StalePreview(
                    "A selected session became busy. Reload the preview."
                )
        if body.prompts:
            for lock in self.prompt_locks:
                await stack.enter_async_context(lock)

    def backup(self, writes: PreparedWrites) -> Path:
        backup = writes.changes.backup(self.data_dir / "backups")
        if writes.contents is not None:
            backup_database(self.data_dir / DATABASE_FILE, backup / DATABASE_FILE)
        return backup

    @staticmethod
    def write_files(prepared: PreparedTransfer, writes: PreparedWrites) -> None:
        check_files(prepared.files)
        if prepared.request.direction == "export":
            require_stopped(prepared.folder)
        writes.changes.apply()

    async def write_database(
        self, prepared: PreparedTransfer, writes: PreparedWrites
    ) -> None:
        async with self.database.transaction() as connection:
            await verify_transfer_version(connection, prepared.local.version)
            await verify_transfer_histories(connection, writes.expected_histories)
            if writes.contents is not None:
                await append_contents(self.database, connection, writes.contents)
                await append_note_paths(connection, writes.notes)
                if writes.prompts:
                    await set_prompt_switches(self.database, connection, writes.prompts)
                    for choice in prepared.preview.prompts:
                        if choice.key in writes.prompts:
                            await record_prompt(connection, choice.key, choice.incoming)
            await finish_io(lambda: self.write_files(prepared, writes))

    async def apply(self, body: ApplyInput) -> TransferResult:
        if body.direction == "import" and body.overwrite:
            raise ValueError("Import never overwrites a session.")
        async with self.lock, AsyncExitStack() as stack:
            prepared = await self.prepare(body)
            if body.fingerprint != prepared.preview.fingerprint:
                raise StalePreview(
                    "The source or destination changed. Reload the preview."
                )
            validate_selection(prepared, body)
            await self.lock_sessions(stack, prepared, body)
            writes = await self.build(prepared, body)
            refreshed = await self.prepare(body)
            if refreshed.preview.fingerprint != prepared.preview.fingerprint:
                raise StalePreview(
                    "The source or destination changed. Reload the preview."
                )
            backup = await finish_io(lambda: self.backup(writes))
            try:
                await self.write_database(prepared, writes)
            except BaseException as error:
                if not self.database.last_tx_committed:
                    try:
                        await finish_io(writes.changes.restore)
                    except OSError as restore_error:
                        raise OSError(f"{error}; {restore_error}") from restore_error
                raise
            if writes.contents is not None and self.on_import is not None:
                self.on_import()
            counts = writes.counts
            return TransferResult(
                backup_path=str(backup),
                warnings=writes.warnings + writes.note_warnings,
                sessions=counts.added
                + counts.extended
                + counts.copied
                + counts.overwritten,
                **counts.model_dump(),
            )
