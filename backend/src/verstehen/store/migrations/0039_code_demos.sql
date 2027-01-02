CREATE TABLE code_demos (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES code_sessions(session_id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    html TEXT,
    draft TEXT,
    draft_error TEXT,
    link_token TEXT NOT NULL UNIQUE,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (session_id, title),
    CHECK (html IS NOT NULL OR draft IS NOT NULL),
    CHECK (draft IS NOT NULL OR draft_error IS NULL)
);

CREATE INDEX code_demos_by_session ON code_demos(session_id, created_at);
