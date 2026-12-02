CREATE TABLE code_agent_conversation_history (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL,
    agent TEXT NOT NULL CHECK (agent IN ('claude', 'codex')),
    pane_id TEXT NOT NULL,
    transcript_path TEXT,
    recorded_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (session_id, conversation_id)
);

INSERT INTO code_agent_conversation_history (
    session_id, conversation_id, agent, pane_id, transcript_path, recorded_at, updated_at
)
SELECT session_id, conversation_id, agent, pane_id, transcript_path, updated_at, updated_at
FROM code_agent_conversations;
