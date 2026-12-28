from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from verstehen.lh_transfer.conversion import ImageFile
from verstehen.lh_transfer.matching import (
    JobOwners,
    RetiredIds,
    SessionHistory,
    SessionMatch,
    SessionPlan,
)
from verstehen.lh_transfer.prompts import PromptChoice
from verstehen.lh_transfer.reader import LearnHarnessData
from verstehen.lh_transfer.records import ChatRecord, JobRecord
from verstehen.store.entries import Entry
from verstehen.store.graph import GraphLedger
from verstehen.store.session_notes import SessionNotesState
from verstehen.store.transfer import SessionContents, StoreContents
from verstehen.store.usage import UsageRecord

Direction = Literal["import", "export"]


class PreviewInput(BaseModel):
    direction: Direction
    folder: str


class ApplyInput(PreviewInput):
    fingerprint: str
    sessions: list[str]
    prompts: list[str] = Field(default_factory=list)
    overwrite: dict[str, str] = Field(default_factory=dict)
    graph: bool = True
    notes: bool = False


class TransferPreview(BaseModel):
    direction: Direction
    folder: str
    fingerprint: str
    sessions: list[SessionMatch]
    prompts: list[PromptChoice]
    warnings: list[str]
    note_warnings: list[str]


class TransferCounts(BaseModel):
    added: int = 0
    extended: int = 0
    copied: int = 0
    overwritten: int = 0
    unchanged: int = 0


class TransferResult(TransferCounts):
    backup_path: str
    warnings: list[str]
    sessions: int


class StalePreview(ValueError):
    pass


@dataclass
class LocalSnapshot:
    """One pinned SQLite view and the main connection version that preparation must preserve."""

    contents: StoreContents
    switches: dict[str, bool]
    notes_states: dict[str, SessionNotesState]
    notes_root: Path
    retired: RetiredIds
    paired: bool
    busy: frozenset[str]
    version: tuple[int, int]


@dataclass
class Library:
    """Native histories and portable forms converted once for a prepared snapshot."""

    histories: dict[str, SessionHistory] = field(default_factory=dict)
    chats: dict[str, ChatRecord] = field(default_factory=dict)
    jobs: dict[str, list[JobRecord]] = field(default_factory=dict)
    entries: dict[str, list[Entry]] = field(default_factory=dict)
    imported: dict[str, SessionContents] = field(default_factory=dict)
    usage: dict[str, list[UsageRecord]] = field(default_factory=dict)
    graph: GraphLedger = field(default_factory=GraphLedger)
    graph_usage: list[UsageRecord] = field(default_factory=list)
    images: dict[str, ImageFile] = field(default_factory=dict)
    refused: dict[str, str] = field(default_factory=dict)
    job_owners: JobOwners = field(default_factory=dict)
    session_images: dict[str, dict[str, ImageFile]] = field(default_factory=dict)
    fingerprints: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class FileSnapshot:
    hashes: dict[str, str]
    listings: dict[str, tuple[str, ...]]


@dataclass
class PreparedTransfer:
    """The two libraries, verified matches and file state for one preview; contains no writes."""

    request: PreviewInput
    data_dir: Path
    folder: Path
    local: LocalSnapshot
    lh_data: LearnHarnessData
    source: Library
    destination: Library
    plans: dict[str, SessionPlan]
    preview: TransferPreview
    notes: dict[str, str | None]
    lh_notes: dict[str, str]
    files: FileSnapshot


@dataclass
class SessionTransfer:
    """One selected session: remapped incoming entries and a chat preserving the destination prefix."""

    source_id: str
    chat: ChatRecord
    jobs: list[JobRecord]
    mapping: dict[str, str]
    plan: SessionPlan
    replacement: str | None = None
    contents: SessionContents | None = None
    usage: list[UsageRecord] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)
