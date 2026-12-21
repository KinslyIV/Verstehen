-- Synced folder syllabi and syllabus-proposal-outcome markers; older peers must fail the schema handshake.
CREATE TABLE folder_syllabi (
    folder_id TEXT PRIMARY KEY,
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    updated_at TEXT NOT NULL
);
