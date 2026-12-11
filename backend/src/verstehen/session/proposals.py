from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, JsonValue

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


def saved_result(
    entries: Sequence[Entry], tool_call_id: str, tool: str = "propose_settings_change"
) -> ToolResultEntry | None:
    return next(
        (
            e
            for e in reversed(entries)
            if isinstance(e, ToolResultEntry)
            and e.tool_call_id == tool_call_id
            and e.tool_name == tool
            and not e.is_error
        ),
        None,
    )


def is_decided(
    entries: Sequence[Entry],
    tool_call_id: str,
    marker: str = "settings-proposal-outcome",
) -> bool:
    return any(
        isinstance(e, MarkerEntry)
        and e.marker_type == marker
        and isinstance(e.details, dict)
        and e.details.get("tool_call_id") == tool_call_id
        for e in entries
    )


def open_proposal(
    session: Session | None,
    entries: Sequence[Entry],
    runtime: SessionRuntime,
    tool_call_id: str,
    tool: str,
    marker: str,
) -> ToolResultEntry | Refused:
    """Check a saved proposal is undecided in an idle Chat session. Hold the session lock."""
    if session is None or runtime.deleted or session.kind != "chat":
        return Refused(404, {"error": "Not found"})
    result = saved_result(entries, tool_call_id, tool)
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
    if is_decided(entries, tool_call_id, marker):
        return Refused(409, {"error": "This proposal was already applied or dismissed"})
    return result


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
