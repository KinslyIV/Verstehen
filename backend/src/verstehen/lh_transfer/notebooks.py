import json
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator
from pydantic.alias_generators import to_camel

from verstehen.lh_transfer.backup import FileChanges, safe_path
from verstehen.lh_transfer.matching import derived_id

if TYPE_CHECKING:
    from verstehen.lh_transfer.models import PreparedTransfer, SessionTransfer

PLUGIN = "marimo-visualizer"


class NotebookRecord(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid", strict=True
    )
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,63}$")
    revision: int = Field(ge=1)
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    title: str
    summary: str
    session_id: str | None
    packages: list[str]
    file: str
    route_slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,80}$")
    created_at: str
    updated_at: str
    fork_of: dict | None = None

    @model_validator(mode="after")
    def safe_file(self):
        if (
            self.route_slug != f"{self.slug}-{self.id}-v{self.revision}"
            or self.file != self.route_slug + ".py"
        ):
            raise ValueError("Unsafe notebook filename")
        if self.fork_of is not None:
            fork = NotebookFork.model_validate(self.fork_of)
            if self.session_id is not None or fork.id == self.id:
                raise ValueError("Invalid learner fork provenance")
        return self


class NotebookFork(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,63}$")
    revision: int = Field(ge=1)


class NotebookIndex(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    version: Literal[1]
    items: list[NotebookRecord]

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Duplicate notebook ids")
        return self


def serialized_index(records: list[NotebookRecord]) -> bytes:
    items = []
    for record in records:
        raw = record.model_dump(mode="json", by_alias=True)
        if record.fork_of is None:
            raw.pop("forkOf")
        items.append(raw)
    encoded = json.dumps({"version": 1, "items": items}, indent=2).encode()
    NotebookIndex.model_validate_json(encoded)
    return encoded


def plugin_root(root: Path) -> Path:
    return root / "plugins" / PLUGIN / "data"


def read_notebooks(root: Path) -> tuple[list[NotebookRecord], dict[str, bytes]]:
    directory = plugin_root(root)
    index = directory / "visualizers.json"
    safe_path(index)
    if not index.exists():
        return [], {}
    records = NotebookIndex.model_validate_json(index.read_bytes()).items
    files = {}
    for record in records:
        for path in sorted(
            (directory / "notebooks").glob(f"{record.slug}-{record.id}-v*.py")
        ):
            safe_path(path)
            files[path.name] = path.read_bytes()
        if record.file not in files:
            raise ValueError(f"Missing notebook {record.file}")
    return records, files


def copy_notebook_ids(
    records: list[NotebookRecord], mappings: dict[str, dict[str, str]]
) -> dict[str, str]:
    return {
        record.id: derived_id(
            mappings[record.session_id][record.session_id], record.id
        )[:16]
        for record in records
        if record.session_id in mappings
    }


def plan_notebooks(
    changes: FileChanges,
    source: Path,
    destination: Path,
    session_map: dict[str, str],
    notebook_map: dict[str, str],
    warnings: list[str],
    *,
    exporting: bool,
) -> None:
    records, files = read_notebooks(source)
    selected = [r for id in session_map for r in records if r.session_id == id]
    if not selected:
        return
    if (
        exporting
        and not (destination / "plugins" / PLUGIN / "dist" / "manifest.json").is_file()
    ):
        warnings.append(
            "Marimo is not installed in LearnHarness; notebooks are left out."
        )
        return
    existing, target_files = read_notebooks(destination)
    by_id = {r.id: r for r in existing}
    changed = False
    for record in selected:
        assert record.session_id is not None
        old_id = record.id
        new_id = notebook_map.get(old_id, old_id)
        raw = record.model_dump(mode="json", by_alias=True, exclude_none=True)
        raw.update(
            id=new_id,
            sessionId=session_map[record.session_id],
            file=f"{record.slug}-{new_id}-v{record.revision}.py",
            routeSlug=f"{record.slug}-{new_id}-v{record.revision}",
        )
        if record.fork_of and record.fork_of.get("id") in notebook_map:
            raw["forkOf"] = {**record.fork_of, "id": notebook_map[record.fork_of["id"]]}
        incoming = NotebookRecord.model_validate(raw)
        revision_files = {
            name.replace(f"-{old_id}-v", f"-{new_id}-v"): data
            for name, data in files.items()
            if name.startswith(f"{record.slug}-{old_id}-v")
        }
        current = by_id.get(new_id)
        conflict = any(
            name in target_files and target_files[name] != data
            for name, data in revision_files.items()
        )
        if current and current.slug != record.slug:
            conflict = True
        if conflict:
            warnings.append(
                f"{record.title}: notebook revisions differ; destination notebook is kept."
            )
            continue
        for name, data in revision_files.items():
            if name not in target_files:
                changes.put(plugin_root(destination) / "notebooks" / name, data)
                target_files[name] = data
        if current is None or incoming.revision > current.revision:
            if current is not None:
                incoming.session_id = current.session_id
            by_id[new_id] = incoming
            changed = True
    if changed:
        changes.put(
            plugin_root(destination) / "visualizers.json",
            serialized_index(list(by_id.values())),
        )


def rewrite_notebook_fields(
    value: JsonValue, mapping: dict[str, str], key: str = ""
) -> JsonValue:
    from verstehen.lh_transfer.merge import remap

    value = remap(value, mapping, key)
    if isinstance(value, list):
        return [rewrite_notebook_fields(item, mapping, key) for item in value]
    if isinstance(value, dict):
        return {
            name: rewrite_notebook_fields(item, mapping, name)
            for name, item in value.items()
        }
    if isinstance(value, str) and key in ("file", "routeSlug"):
        for old, new in mapping.items():
            value = value.replace(f"-{old}-v", f"-{new}-v")
    return value


def plan_transfer_notebooks(
    prepared: "PreparedTransfer",
    transfers: list["SessionTransfer"],
    changes: FileChanges,
    warnings: list[str],
) -> None:
    from verstehen.lh_transfer import records as lh
    from verstehen.store.entries import ENTRY

    importing = prepared.request.direction == "import"
    source, target = (
        (prepared.folder, prepared.data_dir)
        if importing
        else (prepared.data_dir, prepared.folder)
    )
    records, _ = read_notebooks(source)
    destination, _ = read_notebooks(target)
    by_source = {transfer.source_id: transfer for transfer in transfers}
    mapping = {}
    for record in records:
        if record.session_id not in by_source:
            continue
        transfer = by_source[record.session_id]
        copied_id = derived_id(transfer.chat.id, record.id)[:16]
        if transfer.plan.new_copy:
            mapping[record.id] = copied_id
        else:
            existing = min(
                (
                    other
                    for other in destination
                    if other.session_id == transfer.chat.id
                    and (
                        other.id == record.id
                        or derived_id(transfer.source_id, other.id)[:16] == record.id
                        or copied_id == other.id
                    )
                ),
                key=lambda other: other.id != record.id,
                default=None,
            )
            if existing is not None:
                mapping[record.id] = existing.id
            elif copied_id in transfer.chat.model_dump_json():
                mapping[record.id] = copied_id
    for transfer in transfers:
        transfer.chat = lh.ChatRecord.model_validate(
            rewrite_notebook_fields(
                transfer.chat.model_dump(mode="json", by_alias=True), mapping
            )
        )
        if transfer.contents is not None:
            transfer.contents.entries = [
                ENTRY.validate_python(
                    rewrite_notebook_fields(entry.model_dump(mode="json"), mapping)
                )
                for entry in transfer.contents.entries
            ]
    plan_notebooks(
        changes,
        source,
        target,
        {transfer.source_id: transfer.chat.id for transfer in transfers},
        mapping,
        warnings,
        exporting=not importing,
    )
