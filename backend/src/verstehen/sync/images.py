import hashlib
import re
from collections.abc import Iterable
from pathlib import Path

from verstehen.store.atomic import atomic_write
from verstehen.store.sync import SyncChange

MAX_IMAGE_BYTES = 25 * 1024 * 1024
IMAGE_EXTENSIONS = ("png", "jpeg", "gif", "webp")
MIME_TO_EXT = {
    "image/png": "png",
    "image/jpeg": "jpeg",
    "image/gif": "gif",
    "image/webp": "webp",
}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
IMAGE_URL_RE = re.compile(r"/api/images/([0-9a-f]{64})\.(png|jpeg|gif|webp)")


def _probe_extension(data_dir: Path | None, digest: str) -> str | None:
    if data_dir is None:
        return None
    for candidate in IMAGE_EXTENSIONS:
        if (data_dir / "images" / f"{digest}.{candidate}").is_file():
            return candidate
    return None


def _image_payload(change: SyncChange, *, legacy_only: bool = False) -> object:
    if change.op != "upsert":
        return None
    if change.entity == "job":
        return change.payload.get("result")
    if change.entity == "side_exchange" and not legacy_only:
        return change.payload.get("images")
    if change.entity == "entry":
        entry = change.payload.get("payload")
        if isinstance(entry, dict):
            if entry.get("kind") == "tool_result":
                return entry.get("details")
            if entry.get("kind") == "user" and not legacy_only:
                return entry.get("images")
            if (
                entry.get("kind") == "marker"
                and entry.get("marker_type") == "practice-thinking"
                and not legacy_only
                and isinstance(details := entry.get("details"), dict)
            ):
                return details.get("images")
    return None


def _walk_images(
    value: object, data_dir: Path | None, found: set[tuple[str, str]] | None
) -> None:
    """Collect references into found, or fill missing extensions on a private wire copy."""
    if isinstance(value, str):
        if found is not None:
            found.update(IMAGE_URL_RE.findall(value))
    elif isinstance(value, list):
        for item in value:
            _walk_images(item, data_dir, found)
    elif isinstance(value, dict):
        for key in ("sha256", "snapshot_id"):
            digest = value.get(key)
            if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
                continue
            ext = value.get("extension")
            if ext not in IMAGE_EXTENSIONS:
                mime = value.get("mime_type")
                ext = MIME_TO_EXT.get(mime) if isinstance(mime, str) else None
            if not ext:
                ext = _probe_extension(data_dir, digest)
                if found is None and ext:
                    value["extension"] = ext
            if found is not None:
                found.add((digest, ext or "png"))
        for child in value.values():
            _walk_images(child, data_dir, found)


def enrich_legacy_image_refs(
    changes: list[SyncChange], data_dir: Path
) -> list[SyncChange]:
    """Attach canonical blob extensions to legacy visual/image refs on the wire."""
    enriched: list[SyncChange] = []
    for change in changes:
        if _image_payload(change, legacy_only=True) is not None:
            change = change.model_copy(deep=True)
            _walk_images(_image_payload(change), data_dir, found=None)
        enriched.append(change)
    return enriched


def extract_image_refs(
    changes: Iterable[SyncChange], data_dir: Path | None = None
) -> list[tuple[str, str]]:
    """Collect unique image references only from fields that can contain stored blobs."""
    found: set[tuple[str, str]] = set()
    for change in changes:
        _walk_images(_image_payload(change), data_dir, found)
    return sorted(found)


def image_path(data_dir: Path, sha256: str, ext: str) -> Path:
    if not SHA256_RE.fullmatch(sha256) or ext not in IMAGE_EXTENSIONS:
        raise ValueError("Invalid image identifier.")
    return data_dir / "images" / f"{sha256}.{ext}"


def missing_local_images(data_dir: Path, refs: Iterable[tuple[str, str]]) -> list[str]:
    missing: list[str] = []
    for sha256, ext in refs:
        if not image_path(data_dir, sha256, ext).is_file():
            missing.append(f"{sha256}.{ext}")
    return missing


def save_verified_image(data_dir: Path, sha256: str, ext: str, data: bytes) -> Path:
    """Verify SHA-256 and size, then write an image blob atomically under data_dir/images."""
    target = image_path(data_dir, sha256, ext)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds maximum size.")
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("Image digest does not match SHA-256.")
    if target.is_file():
        return target
    atomic_write(target, data)
    return target


def read_local_image(data_dir: Path, sha256: str, ext: str) -> bytes | None:
    target = image_path(data_dir, sha256, ext)
    if not target.is_file():
        return None
    return target.read_bytes()
