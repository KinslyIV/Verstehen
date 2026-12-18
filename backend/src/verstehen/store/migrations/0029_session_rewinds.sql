CREATE TABLE session_rewinds (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    removed TEXT NOT NULL CHECK (json_valid(removed)),
    last_entry_id TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX session_rewinds_by_session ON session_rewinds(session_id, created_at);
