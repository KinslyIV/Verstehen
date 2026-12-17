import json
from dataclasses import dataclass, field

from verstehen.store.database import Database
from verstehen.store.sessions import Session
from verstehen.store.side_chats import SideAnchor, SideExchange, SideThread

EVIDENCE_KINDS = ("teach", "practice")


@dataclass
class SavedSessionRecord:
    """One saved session as stored: entry payloads stay unparsed, so one bad entry skips only its session."""

    session: Session
    payloads: list[str] = field(default_factory=list)
    side_threads: list[SideThread] = field(default_factory=list)


class SessionEvidenceStore:
    """Read every saved teaching and practice session in one snapshot, ordered by session id."""

    def __init__(self, database: Database):
        self.database = database

    async def read(self, session_id: str | None = None) -> list[SavedSessionRecord]:
        kinds = json.dumps(EVIDENCE_KINDS)
        where = "s.kind IN (SELECT value FROM json_each(?))" + (
            " AND s.id = ?" if session_id is not None else ""
        )
        params = (kinds,) if session_id is None else (kinds, session_id)
        columns = ", ".join(f"s.{name}" for name in Session.model_fields)
        async with self.database.read() as connection:
            sessions = await connection.execute_fetchall(
                f"SELECT {columns} FROM sessions s WHERE {where} ORDER BY s.id", params
            )
            entries = await connection.execute_fetchall(
                f"SELECT e.session_id, e.payload FROM entries e JOIN sessions s "
                f"ON s.id = e.session_id WHERE {where} ORDER BY e.session_id, e.seq",
                params,
            )
            exchanges = await connection.execute_fetchall(
                "SELECT t.session_id, t.id, t.anchor, t.created_at, x.id, x.role, x.text, "
                "x.created_at FROM side_threads t JOIN sessions s ON s.id = t.session_id "
                f"LEFT JOIN side_exchanges x ON x.thread_id = t.id WHERE {where} "
                "ORDER BY t.session_id, t.created_at, t.rowid, x.seq",
                params,
            )
        records = {
            row[0]: SavedSessionRecord(
                Session.model_validate(dict(zip(Session.model_fields, row)))
            )
            for row in sessions
        }
        for owner, payload in entries:
            records[owner].payloads.append(payload)
        threads: dict[str, SideThread] = {}
        for owner, thread_id, anchor, created, *exchange in exchanges:
            thread = threads.get(thread_id)
            if thread is None:
                thread = threads[thread_id] = SideThread(
                    id=thread_id,
                    anchor=SideAnchor.model_validate_json(anchor),
                    created_at=created,
                )
                records[owner].side_threads.append(thread)
            if exchange[0] is not None:
                message_id, role, text, at = exchange
                thread.messages.append(
                    SideExchange(id=message_id, role=role, text=text, created_at=at)
                )
        return list(records.values())
