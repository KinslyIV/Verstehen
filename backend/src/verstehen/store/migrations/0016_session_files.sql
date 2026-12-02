CREATE TABLE session_files (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    attachments TEXT NOT NULL,
    viewer_state TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
