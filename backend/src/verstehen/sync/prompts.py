import asyncio
import hashlib
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from pydantic import JsonValue

from verstehen.store.atomic import atomic_write
from verstehen.store.database import wait_for_completion
from verstehen.store.sync import (
    PromptApplyHook,
    PromptRollbackHook,
    SyncChange,
    SyncStore,
    validate_prompt_rel_path,
)


@dataclass(frozen=True)
class PromptScan:
    """On-disk prompt snapshot separating confirmed files from skipped/unreadable paths."""

    files: dict[str, tuple[str, str]] = field(default_factory=dict)
    skipped_all: bool = False
    skipped_paths: frozenset[str] = frozenset()


def _ensure_no_symlinks(root: Path, pure: PurePosixPath) -> Path:
    if root.is_symlink():
        raise ValueError("Prompts directory must not be a symlink.")
    current = root
    for part in pure.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(
                f"Prompt override path contains a symlink: {pure.as_posix()!r}"
            )
    return current


def scan_prompts(data_dir: Path) -> PromptScan:
    """Scan data_dir/prompts for regular .md files while tracking skipped symlinks/errors."""
    root = data_dir / "prompts"
    if root.is_symlink():
        return PromptScan(skipped_all=True)
    if not root.exists():
        return PromptScan()
    if not root.is_dir():
        return PromptScan(skipped_all=True)
    resolved_root = root.resolve()
    files: dict[str, tuple[str, str]] = {}
    skipped: set[str] = set()
    skipped_all = False

    def on_walk_error(error: OSError) -> None:
        nonlocal skipped_all
        if not error.filename:
            skipped_all = True
            return
        failed = Path(error.filename)
        if failed == root:
            skipped_all = True
            return
        try:
            skipped.add(failed.relative_to(root).as_posix())
        except ValueError:
            skipped_all = True

    for current_dir, _, filenames in root.walk(on_error=on_walk_error):
        for name in sorted(filenames):
            path = current_dir / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                skipped.add(rel)
                continue
            if not name.endswith(".md"):
                continue
            if not path.is_file() or not path.resolve().is_relative_to(resolved_root):
                skipped.add(rel)
                continue
            try:
                content = path.read_text(encoding="utf-8")
            except OSError, UnicodeError:
                skipped.add(rel)
                continue
            digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
            files[rel] = (content, digest)
    return PromptScan(
        files=files, skipped_all=skipped_all, skipped_paths=frozenset(skipped)
    )


async def record_prompt_snapshot(
    sync_store: SyncStore,
    data_dir: Path,
    setting: tuple[str, JsonValue] | None = None,
    omit: str | None = None,
) -> None:
    """Record the on-disk prompts; `omit` records one file as already deleted."""
    scan = await asyncio.to_thread(scan_prompts, data_dir)
    files = {path: file for path, file in scan.files.items() if path != omit}
    await sync_store.sync_prompt_snapshot(
        files,
        skipped_all=scan.skipped_all,
        skipped_paths=scan.skipped_paths,
        setting=setting,
    )


def prompt_file_path(data_dir: Path, rel_path: str) -> Path:
    """Find an override path within the prompt directory without following symlinks."""
    pure = validate_prompt_rel_path(rel_path)
    root = data_dir / "prompts"
    target = _ensure_no_symlinks(root, pure)
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Prompt override escapes prompts directory: {rel_path!r}")
    return target


def read_prompt_file(data_dir: Path, rel_path: str) -> str | None:
    try:
        target = prompt_file_path(data_dir, rel_path)
        return target.read_text(encoding="utf-8") if target.is_file() else None
    except OSError, ValueError:
        return None


def write_prompt_file(data_dir: Path, rel_path: str, content: str) -> str:
    """Atomically write one prompt override file and return its sha256."""
    target = prompt_file_path(data_dir, rel_path)
    data = content.encode("utf-8")
    atomic_write(target, data)
    return hashlib.sha256(data).hexdigest()


def delete_prompt_file(data_dir: Path, rel_path: str) -> None:
    """Delete one prompt override file and its emptied parent folders."""
    root = data_dir / "prompts"
    target = prompt_file_path(data_dir, rel_path)
    target.unlink(missing_ok=True)
    parent = target.parent
    while parent != root and parent.is_dir() and not parent.is_symlink():
        try:
            parent.rmdir()
        except OSError:
            break
        parent = parent.parent


def apply_prompt_change(data_dir: Path, change: SyncChange) -> tuple[str, str | None]:
    """Write or delete one remote prompt override file, returning (rel_path, sha256 | None)."""
    rel = str(change.payload.get("path", change.entity_id))
    if change.op == "delete":
        delete_prompt_file(data_dir, rel)
        return rel, None
    return rel, write_prompt_file(data_dir, rel, str(change.payload["content"]))


def apply_prompt_winners_with_rollback(
    data_dir: Path,
    changes: list[SyncChange],
    backups: dict[str, bytes | None],
) -> dict[str, str | None]:
    """Coalesce winning prompt changes by path, back up before write, and apply."""
    coalesced: dict[str, SyncChange] = {}
    for change in changes:
        raw_path = str(change.payload.get("path", change.entity_id))
        rel = validate_prompt_rel_path(raw_path).as_posix()
        coalesced[rel] = change

    hashes: dict[str, str | None] = {}
    try:
        for rel, change in coalesced.items():
            if rel not in backups:
                target = prompt_file_path(data_dir, rel)
                backups[rel] = target.read_bytes() if target.is_file() else None
            applied_rel, digest = apply_prompt_change(data_dir, change)
            hashes[applied_rel] = digest
    except Exception:
        restore_prompt_backups(data_dir, backups)
        raise
    return hashes


def restore_prompt_backups(data_dir: Path, backups: dict[str, bytes | None]) -> None:
    """Restore prompt files after a failed or cancelled SQLite commit."""
    for rel, original in backups.items():
        target = prompt_file_path(data_dir, rel)
        if original is None:
            target.unlink(missing_ok=True)
        else:
            atomic_write(target, original)


def make_prompt_tx_hooks(
    data_dir: Path,
) -> tuple[PromptApplyHook, PromptRollbackHook]:
    """Build cancellation-safe prompt write and rollback hooks for one SQLite transaction."""
    backups: dict[str, bytes | None] = {}

    async def write_winners(winners: list[SyncChange]) -> dict[str, str | None]:
        worker = asyncio.create_task(
            asyncio.to_thread(
                apply_prompt_winners_with_rollback, data_dir, winners, backups
            )
        )
        if await wait_for_completion(worker):
            if backups:
                await asyncio.to_thread(restore_prompt_backups, data_dir, backups)
            raise asyncio.CancelledError
        return worker.result()

    async def rollback_winners() -> None:
        if backups:
            await asyncio.to_thread(restore_prompt_backups, data_dir, backups)

    return write_winners, rollback_winners
