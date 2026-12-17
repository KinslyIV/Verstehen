from collections.abc import Iterable

from verstehen.store.evidence_query import EvidenceRows, ShouldStop, dumps, query_rows
from verstehen.teaching.session_evidence.projection import EvidenceEvent, SavedEvidence


def flag(value: bool | None) -> int | None:
    return None if value is None else int(value)


def event_row(session_id: str, row: EvidenceEvent) -> tuple[object, ...]:
    at = row.position
    return (
        session_id, at.message_index, at.part_index, at.message_id, at.at_ms, row.kind,
        row.text, row.context, row.tool, row.call_id, row.node_id, row.question_type,
        row.pose.message_index if row.pose else None,
        row.pose.part_index if row.pose else None,
        None if row.options is None else dumps(row.options),
        None if row.choices is None else dumps(row.choices),
        row.other_text, row.thinking, row.reading_thinking, flag(row.correct),
        flag(row.dont_know), flag(row.dismissed), row.confidence, row.reveal_text,
        row.outcome, row.rung, row.miss_class,
    )  # fmt: skip


def evidence_rows(evidence: SavedEvidence) -> EvidenceRows:
    return EvidenceRows(
        (evidence.session_id, evidence.title, evidence.kind)
        + (evidence.created_at, evidence.updated_at),
        [event_row(evidence.session_id, row) for row in evidence.events],
        [
            (evidence.session_id, row.thread_id, row.message_index, row.message_id)
            + (row.at_ms, row.role, row.text, row.anchor_message_id, None, None)
            for row in evidence.side_messages
        ],
    )


def query_evidence(
    sql: str, sessions: Iterable[SavedEvidence | None], should_stop: ShouldStop
) -> dict[str, object]:
    """Run `query_sessions` SQL over projected sessions; None counts as skipped."""
    rows = (
        None if evidence is None else evidence_rows(evidence) for evidence in sessions
    )
    return query_rows(sql, rows, should_stop)
