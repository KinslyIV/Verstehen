import json
import math
import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass

MAX_SAFE_INTEGER = 2**53 - 1
MAX_SQL_BYTES = 16 * 1024
MAX_ROWS = 100
MAX_CELL_BYTES = 2 * 1024
MAX_RESULT_BYTES = 32 * 1024
MAX_VALUE_BYTES = 32 * 1024 * 1024
PROGRESS_STEPS = 1000

SCHEMA = """
CREATE TABLE sessions (
    session_id TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
) STRICT, WITHOUT ROWID;
CREATE TABLE events (
    session_id TEXT NOT NULL, message_index INTEGER NOT NULL, part_index INTEGER NOT NULL,
    message_id TEXT NOT NULL, at_ms INTEGER, kind TEXT NOT NULL,
    text TEXT, context TEXT, tool TEXT, call_id TEXT, node_id TEXT, question_type TEXT,
    pose_message_index INTEGER, pose_part_index INTEGER, options_json TEXT, choices_json TEXT,
    other_text TEXT, thinking TEXT, reading_thinking TEXT, correct INTEGER, dont_know INTEGER,
    dismissed INTEGER, confidence INTEGER, reveal_text TEXT, outcome TEXT, rung TEXT, miss_class TEXT,
    PRIMARY KEY (session_id, message_index, part_index)
) STRICT, WITHOUT ROWID;
CREATE TABLE side_messages (
    session_id TEXT NOT NULL, thread_id TEXT NOT NULL, message_index INTEGER NOT NULL,
    message_id TEXT NOT NULL, at_ms INTEGER, role TEXT NOT NULL, text TEXT NOT NULL,
    anchor_message_id TEXT, anchor_part_id TEXT, anchor_block_index INTEGER,
    PRIMARY KEY (session_id, thread_id, message_index)
) STRICT, WITHOUT ROWID;
"""
TABLES = frozenset({"sessions", "events", "side_messages"})
JSON_TABLES = frozenset({"json_each", "json_tree"})
FUNCTIONS = frozenset(
    """
    abs avg ceil ceiling char coalesce concat concat_ws count cume_dist date datetime dense_rank exp
    first_value floor format glob group_concat hex if ifnull iif instr julianday lag last_value lead length like
    likelihood likely ln log log10 log2 lower ltrim max min mod nth_value ntile nullif octet_length percent_rank
    pow power printf quote radians random randomblob rank replace round row_number rtrim sign sin sinh sqrt
    strftime string_agg substr substring sum tan tanh time timediff total trim trunc typeof unicode unixepoch
    unlikely unhex upper zeroblob acos acosh asin asinh atan atan2 atanh cos cosh degrees pi
    json json_array json_array_length json_error_position json_extract json_group_array json_group_object
    json_insert json_object json_patch json_pretty json_quote json_remove json_replace json_set
    json_type json_valid -> ->>
    """.split()
)
TRIVIA = re.compile(r"(?:[\t\n\f\r ﻿]+|--[^\n]*(?:\n|$)|/\*(?:.|\n)*?(?:\*/|$))*")
STATEMENT_START = re.compile(r"(SELECT|WITH)\b", re.IGNORECASE)
SYSTEM_RELATION = re.compile(r"^(?:sqlite_|pragma_|dbstat$)")


class EvidenceStopped(Exception):
    """The deadline passed or the caller cancelled; the operation's result is discarded."""


type ShouldStop = Callable[[], bool]
type Cell = str | int | float | None | dict[str, object]


@dataclass(frozen=True)
class EvidenceRows:
    """One session's rows for the `sessions`, `events` and `side_messages` tables, in column order."""

    session: tuple[object, ...]
    events: list[tuple[object, ...]]
    side_messages: list[tuple[object, ...]]


@dataclass(frozen=True)
class Coverage:
    sessions: int
    skipped: int
    complete: bool


def dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def json_bytes(value: object) -> int:
    return len(dumps(value).encode())


def validate_sql(sql: str) -> None:
    if "\0" in sql or len(sql.encode()) > MAX_SQL_BYTES:
        raise ValueError(f"SQL must be text of at most {MAX_SQL_BYTES} UTF-8 bytes")
    start = TRIVIA.match(sql)
    if not STATEMENT_START.match(sql, start.end() if start else 0):
        raise ValueError("Expected one read-only SQLite SELECT or WITH statement")


def open_database(should_stop: ShouldStop) -> sqlite3.Connection:
    database = sqlite3.connect(":memory:", autocommit=True, check_same_thread=False)
    database.text_factory = lambda value: value.decode(errors="replace")
    database.setconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE, True)
    database.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)
    database.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DDL, False)
    database.setconfig(sqlite3.SQLITE_DBCONFIG_TRUSTED_SCHEMA, False)
    database.execute("PRAGMA temp_store = FILE")
    database.execute("PRAGMA cache_size = -16384")
    database.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)
    database.set_progress_handler(lambda: int(should_stop()), PROGRESS_STEPS)
    database.executescript(SCHEMA)
    return database


def load(database: sqlite3.Connection, rows: EvidenceRows) -> None:
    database.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?)", rows.session)
    database.executemany(
        f"INSERT INTO events VALUES ({', '.join('?' * 27)})", rows.events
    )
    database.executemany(
        f"INSERT INTO side_messages VALUES ({', '.join('?' * 10)})", rows.side_messages
    )


def authorize_reads(database: sqlite3.Connection) -> None:
    """Allow only SELECT over the three evidence tables, JSON table functions, CTEs and safe functions."""
    stored = {
        name
        for (name,) in database.execute(
            "SELECT lower(name) FROM main.sqlite_schema WHERE type IN ('table', 'view')"
        )
    }
    database.execute("PRAGMA query_only = ON")

    def authorizer(
        action: int,
        first: str | None,
        second: str | None,
        schema: str | None,
        _: object,
    ) -> int:
        if action in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_RECURSIVE):
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_READ:
            name = (first or "").lower()
            if schema in ("main", None) and (name in TABLES or name in JSON_TABLES):
                return sqlite3.SQLITE_OK
            if (
                schema is None
                and second == ""
                and name
                and name not in stored
                and not SYSTEM_RELATION.match(name)
            ):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_FUNCTION:
            allowed = (second or "").lower() in FUNCTIONS
            return sqlite3.SQLITE_OK if allowed else sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_DENY

    database.set_authorizer(authorizer)


def bounded_cell(value: object, truncated: dict[str, bool]) -> Cell:
    if isinstance(value, str):
        encoded = value.encode()
        if len(encoded) <= MAX_CELL_BYTES:
            return value
        truncated["cells"] = True
        prefix = encoded[:MAX_CELL_BYTES].decode(errors="ignore")
        return {
            "textPrefix": prefix,
            "omittedBytes": len(encoded) - len(prefix.encode()),
        }
    if isinstance(value, bytes):
        kept = min(len(value), MAX_CELL_BYTES // 2)
        if kept < len(value):
            truncated["cells"] = True
        return {"hexPrefix": value[:kept].hex(), "omittedBytes": len(value) - kept}
    if isinstance(value, int):
        return value if abs(value) <= MAX_SAFE_INTEGER else {"integer": str(value)}
    if isinstance(value, float) and not math.isfinite(value):
        return {"real": "Infinity" if value > 0 else "-Infinity"}
    assert value is None or isinstance(value, float)
    return value


def execute(
    database: sqlite3.Connection, sql: str, coverage: Coverage
) -> dict[str, object]:
    """Run the one statement, keeping the encoded result within the row and byte caps."""
    authorize_reads(database)
    try:
        cursor = database.execute(sql)
    except sqlite3.ProgrammingError as error:
        if "one statement" in str(error):
            raise ValueError("Expected just one SQL statement") from error
        raise
    columns = [column[0] for column in cursor.description or ()]
    truncated = {"rows": False, "cells": False, "bytes": False}
    rows: list[list[Cell]] = []
    body: dict[str, object] = {
        "columns": columns,
        "rows": rows,
        "truncated": truncated,
        "coverage": asdict(coverage),
    }
    size = json_bytes(body)
    if size > MAX_RESULT_BYTES:
        raise ValueError(
            "Result column names are too large; use shorter aliases or select fewer columns"
        )
    for raw in cursor:
        if len(rows) >= MAX_ROWS:
            truncated["rows"] = True
            break
        status = {"cells": False}
        row = [bounded_cell(value, status) for value in raw]
        row_size = json_bytes(row) + (1 if rows else 0)
        if size + row_size > MAX_RESULT_BYTES:
            truncated["bytes"] = True
            break
        rows.append(row)
        truncated["cells"] = truncated["cells"] or status["cells"]
        size += row_size
    return body


def query_rows(
    sql: str,
    sessions: Iterable[EvidenceRows | None],
    should_stop: ShouldStop,
) -> dict[str, object]:
    """Load each session's rows (None counts as skipped) into a fresh in-memory database and query it."""
    validate_sql(sql)
    database = open_database(should_stop)
    try:
        loaded = skipped = 0
        database.execute("BEGIN")
        for rows in sessions:
            if should_stop():
                raise EvidenceStopped
            if rows is None:
                skipped += 1
                continue
            try:
                load(database, rows)
            except sqlite3.Error as error:
                if should_stop():
                    raise EvidenceStopped from error
                raise ValueError("Could not load saved session evidence") from error
            loaded += 1
        database.execute("COMMIT")
        coverage = Coverage(loaded, skipped, skipped == 0)
        try:
            return execute(database, sql, coverage)
        except sqlite3.OperationalError as error:
            if should_stop():
                raise EvidenceStopped from error
            raise ValueError(str(error)[:400]) from error
        except sqlite3.DatabaseError as error:
            raise ValueError(str(error)[:400]) from error
    finally:
        database.close()
