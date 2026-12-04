CREATE TABLE code_agent_conversations (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    pane_id TEXT NOT NULL,
    agent TEXT NOT NULL CHECK (agent IN ('claude', 'codex')),
    conversation_id TEXT NOT NULL,
    transcript_path TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (session_id, pane_id)
);
