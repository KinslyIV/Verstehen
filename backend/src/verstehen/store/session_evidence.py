import json
from dataclasses import dataclass, field

from pydantic import ValidationError

from verstehen.store.database import Database
from verstehen.store.sessions import Session
from verstehen.store.side_chats import SideAnchor, SideExchange, SideThread

EVIDENCE_KINDS = ("teach", "practice")


@dataclass
class SavedSessionRecord:
    """One saved session as stored: unreadable rows mark it corrupt so one bad session skips only itself."""

    session: Session | None
    payloads: list[str] = field(default_factory=list)
    side_threads: list[SideThread] = field(default_factory=list)
    corrupt: bool = False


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
                "AND t.share_with_tutor = 1 "
                "ORDER BY t.session_id, t.created_at, t.rowid, x.seq",
                params,
            )
        records: dict[str, SavedSessionRecord] = {}
        for row in sessions:
            try:
                parsed = Session.model_validate(dict(zip(Session.model_fields, row)))
            except ValidationError:
                records[str(row[0])] = SavedSessionRecord(None, corrupt=True)
            else:
                records[row[0]] = SavedSessionRecord(parsed)
        for owner, payload in entries:
            if owner in records and not records[owner].corrupt:
                records[owner].payloads.append(payload)
        threads: dict[str, SideThread] = {}
        for owner, thread_id, anchor, created, *exchange in exchanges:
            record = records.get(owner)
            if record is None or record.corrupt:
                continue
            try:
                thread = threads.get(thread_id)
                if thread is None:
                    thread = threads[thread_id] = SideThread(
                        id=thread_id,
                        anchor=SideAnchor.model_validate_json(anchor),
                        created_at=created,
                    )
                    record.side_threads.append(thread)
                if exchange[0] is not None:
                    message_id, role, text, at = exchange
                    thread.messages.append(
                        SideExchange(id=message_id, role=role, text=text, created_at=at)
                    )
            except ValidationError, ValueError:
                record.corrupt = True
        return list(records.values())
