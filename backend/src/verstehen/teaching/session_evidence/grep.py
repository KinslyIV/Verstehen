import math
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import asdict, dataclass
from time import monotonic
from typing import TYPE_CHECKING

from verstehen.store.evidence_query import (
    MAX_RESULT_BYTES,
    MAX_SAFE_INTEGER,
    EvidenceStopped,
    ShouldStop,
    json_bytes,
)
from verstehen.teaching.session_evidence.projection import (
    EvidenceEvent,
    SavedEvidence,
    SideMessage,
)

if TYPE_CHECKING:
    import regex

MAX_PATTERN_BYTES = 2048
MAX_EXCERPT_CHARS = 500
MAIN_FIELDS = (
    ("text", "text"),
    ("context", "context"),
    ("options", "options_json"),
    ("choices", "choices_json"),
    ("other_text", "other_text"),
    ("thinking", "thinking"),
    ("reading_thinking", "reading_thinking"),
    ("reveal_text", "reveal_text"),
)

type Row = EvidenceEvent | SideMessage


@dataclass(frozen=True)
class GrepInput:
    pattern: str
    literal: bool = False
    ignore_case: bool = False
    session_id: str | None = None
    limit: int = 20
    context: int = 0


@dataclass(frozen=True)
class Excerpt:
    snippet: str
    clipped: bool


def compile_pattern(input: GrepInput) -> regex.Pattern[str]:
    import regex

    if not input.pattern or len(input.pattern.encode()) > MAX_PATTERN_BYTES:
        raise ValueError(
            "Invalid grep_sessions input: pattern must contain 1–2048 UTF-8 bytes"
        )
    if not 1 <= input.limit <= 100 or not 0 <= input.context <= 2:
        raise ValueError(
            "Invalid grep_sessions input: limit must be 1–100 and context must be 0–2"
        )
    source = regex.escape(input.pattern) if input.literal else input.pattern
    try:
        return regex.compile(source, regex.IGNORECASE if input.ignore_case else 0)
    except regex.error as error:
        raise ValueError(
            "Invalid grep_sessions input: pattern is not a valid regular expression"
        ) from error


def excerpt(text: str, start: int, end: int) -> Excerpt:
    """Up to 500 characters: the match first, then context alternating left and right."""
    right = min(end, start + MAX_EXCERPT_CHARS)
    left, chars = start, right - start
    while chars < MAX_EXCERPT_CHARS and (left > 0 or right < len(text)):
        if left > 0:
            left, chars = left - 1, chars + 1
        if chars < MAX_EXCERPT_CHARS and right < len(text):
            right, chars = right + 1, chars + 1
    return Excerpt(text[left:right], left > 0 or right < len(text))


def locator(session_id: str, row: Row) -> dict[str, object]:
    if isinstance(row, SideMessage):
        return {
            "table": "side_messages",
            "session_id": session_id,
            "message_index": row.message_index,
            "thread_id": row.thread_id,
            "role": row.role,
        }
    return {
        "table": "events",
        "session_id": session_id,
        "message_index": row.position.message_index,
        "part_index": row.position.part_index,
        "kind": row.kind,
    }


def fields(row: Row) -> Iterator[tuple[dict[str, object], str]]:
    """Each searchable field's location and text; option and choice labels one entry at a time."""
    if isinstance(row, SideMessage):
        yield {"field": "text"}, row.text
        return
    for attribute, field in MAIN_FIELDS:
        value = getattr(row, attribute)
        if isinstance(value, str):
            yield {"field": field}, value
        elif isinstance(value, list):
            for entry_index, entry in enumerate(value):
                label = entry["label"]
                assert isinstance(label, str)
                yield {"field": field, "entry_index": entry_index}, label


@dataclass
class Grep:
    """Collect hits across sessions in saved order, within the hit, excerpt, and byte caps."""

    input: GrepInput
    pattern: regex.Pattern[str]
    deadline: float
    should_stop: ShouldStop

    def __post_init__(self) -> None:
        self.hits: list[dict[str, object]] = []
        self.truncated = {"hits": False, "excerpts": False, "bytes": False}
        reserve = {"sessions": MAX_SAFE_INTEGER, "skipped": MAX_SAFE_INTEGER}
        self.bytes = json_bytes(
            {
                "hits": [],
                "truncated": self.truncated,
                "coverage": {**reserve, "complete": False, "scanFinished": False},
            }
        )

    def search(self, text: str) -> regex.Match[str] | None:
        remaining = self.deadline - monotonic()
        if remaining <= 0 or self.should_stop():
            raise EvidenceStopped
        try:
            timeout = None if math.isinf(remaining) else remaining
            return self.pattern.search(text, timeout=timeout)
        except TimeoutError as error:
            raise EvidenceStopped from error

    def add(self, hit: dict[str, object], clipped: bool) -> bool:
        """Keep one hit; false when the hit or byte cap stops the scan."""
        if len(self.hits) >= self.input.limit:
            self.truncated["hits"] = True
            return False
        size = json_bytes(hit) + (1 if self.hits else 0)
        if self.bytes + size > MAX_RESULT_BYTES:
            self.truncated["bytes"] = True
            return False
        self.bytes += size
        self.hits.append(hit)
        self.truncated["excerpts"] = self.truncated["excerpts"] or clipped
        return True

    def neighbors(
        self, session_id: str, rows: Sequence[Row], index: int, clipped: bool
    ) -> tuple[list[dict[str, object]], bool]:
        nearby: list[dict[str, object]] = []
        row = rows[index]
        for relative in range(-self.input.context, self.input.context + 1):
            at = index + relative
            if not relative or not 0 <= at < len(rows):
                continue
            neighbor = rows[at]
            if isinstance(row, SideMessage) and (
                not isinstance(neighbor, SideMessage)
                or neighbor.thread_id != row.thread_id
            ):
                continue
            item = {**locator(session_id, neighbor), "relative": relative}
            first = next(fields(neighbor), None)
            if first is not None:
                location, text = first
                preview = excerpt(text, 0, 0)
                clipped = clipped or preview.clipped
                item.update(location, snippet=preview.snippet)
            nearby.append(item)
        return nearby, clipped

    def scan(self, session_id: str, title: Excerpt, rows: Sequence[Row]) -> bool:
        """Append this table's hits; false when a hit or byte cap stopped the scan."""
        for index, row in enumerate(rows):
            matched_field = None
            for location, text in fields(row):
                if location["field"] == matched_field:
                    continue
                match = self.search(text)
                if match is None:
                    continue
                matched_field = location["field"]
                start, end = match.span()
                hit: dict[str, object] = {
                    **locator(session_id, row),
                    **location,
                    "title": title.snippet,
                    "snippet": "",
                }
                if "entry_index" not in location:
                    hit["offset"] = start + 1
                    nul = text.find("\0")
                    if nul != -1 and nul <= end:
                        hit["byte_offset"] = len(text[:start].encode()) + 1
                main = excerpt(text, start, end)
                hit["snippet"] = main.snippet
                clipped = main.clipped or title.clipped
                if self.input.context:
                    hit["context"], clipped = self.neighbors(
                        session_id, rows, index, clipped
                    )
                if not self.add(hit, clipped):
                    return False
        return True

    def load(self, evidence: SavedEvidence) -> bool:
        title = excerpt(evidence.title, 0, 0)
        return self.scan(evidence.session_id, title, evidence.events) and self.scan(
            evidence.session_id, title, evidence.side_messages
        )


@dataclass(frozen=True)
class GrepCoverage:
    sessions: int
    skipped: int
    complete: bool
    scanFinished: bool


def grep_evidence(
    input: GrepInput,
    sessions: Iterable[SavedEvidence | None],
    should_stop: ShouldStop,
    deadline: float = math.inf,
) -> dict[str, object]:
    """Search projected sessions in order; None counts as a skipped session."""
    grep = Grep(input, compile_pattern(input), deadline, should_stop)
    loaded = skipped = 0
    finished = True
    for evidence in sessions:
        if should_stop():
            raise EvidenceStopped
        if evidence is None:
            skipped += 1
            continue
        loaded += 1
        if not grep.load(evidence):
            finished = False
            break
    coverage = GrepCoverage(loaded, skipped, finished and skipped == 0, finished)
    return {
        "hits": grep.hits,
        "truncated": grep.truncated,
        "coverage": asdict(coverage),
    }
