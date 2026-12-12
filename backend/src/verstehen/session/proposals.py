from collections.abc import Collection, Iterable, Sequence
from typing import Literal

from pydantic import BaseModel, JsonValue, ValidationError

from verstehen.session.results import Refused
from verstehen.session.runtime import SessionRuntime
from verstehen.store.entries import Entry, MarkerEntry, ToolResultEntry
from verstehen.store.sessions import Session


class OutcomeItem(BaseModel):
    """`current` is set only for stale items, `error` only for failed ones."""

    id: str
    status: Literal["applied", "stale", "failed", "dismissed"]
    current: JsonValue = None
    error: str | None = None


class ProposalOutcome(BaseModel):
    tool_call_id: str
    items: list[OutcomeItem]


def open_proposal[Proposal: BaseModel](
    session: Session | None,
    entries: Sequence[Entry],
    runtime: SessionRuntime,
    tool_call_id: str,
    tool: str,
    marker: str,
    model: type[Proposal],
) -> Proposal | Refused:
    """Check and decode a saved proposal in an idle Chat session. Hold the session lock."""
    if session is None or runtime.deleted or session.kind != "chat":
        return Refused(404, {"error": "Not found"})
    result = next(
        (
            entry
            for entry in reversed(entries)
            if isinstance(entry, ToolResultEntry)
            and entry.tool_call_id == tool_call_id
            and entry.tool_name == tool
            and not entry.is_error
        ),
        None,
    )
    if result is None:
        return Refused(404, {"error": "Unknown proposal"})
    if (
        runtime.turn_in_flight
        or runtime.compaction is not None
        or runtime.applying_proposal
    ):
        return Refused(
            409, {"error": "This session is busy — try again when it finishes"}
        )
    if any(
        isinstance(entry, MarkerEntry)
        and entry.marker_type == marker
        and isinstance(entry.details, dict)
        and entry.details.get("tool_call_id") == tool_call_id
        for entry in entries
    ):
        return Refused(409, {"error": "This proposal was already applied or dismissed"})
    try:
        return model.model_validate(result.details)
    except ValidationError:
        return Refused(409, {"error": "This proposal can no longer be read"})


def selected_items(
    item_ids: Collection[str], known_ids: Iterable[str]
) -> set[str] | Refused:
    selected = set(item_ids)
    if not selected or not set(known_ids).issuperset(selected):
        return Refused(400, {"error": "Tick at least one change from this proposal."})
    return selected


def outcome_marker(
    session_id: str,
    outcome: ProposalOutcome,
    marker_type: Literal["settings-proposal-outcome", "graph-proposal-outcome"],
    content: str,
) -> MarkerEntry:
    prefix = "settings" if marker_type == "settings-proposal-outcome" else "graph"
    return MarkerEntry(
        entry_id=f"{prefix}_outcome_{session_id}_{outcome.tool_call_id}",
        marker_type=marker_type,
        content=content,
        details=outcome.model_dump(mode="json", exclude_unset=True),
    )
