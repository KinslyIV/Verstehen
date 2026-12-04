CREATE TABLE code_agent_conversations_new (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    pane_id TEXT NOT NULL,
    agent TEXT NOT NULL CHECK (agent IN ('claude', 'codex', 'pi')),
    conversation_id TEXT NOT NULL,
    transcript_path TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (session_id, pane_id)
);

INSERT INTO code_agent_conversations_new
SELECT session_id, pane_id, agent, conversation_id, transcript_path, updated_at
FROM code_agent_conversations;

DROP TABLE code_agent_conversations;
ALTER TABLE code_agent_conversations_new RENAME TO code_agent_conversations;

CREATE TABLE code_agent_conversation_history_new (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL,
    agent TEXT NOT NULL CHECK (agent IN ('claude', 'codex', 'pi')),
    pane_id TEXT NOT NULL,
    transcript_path TEXT,
    recorded_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (session_id, conversation_id)
);

INSERT INTO code_agent_conversation_history_new
SELECT session_id, conversation_id, agent, pane_id, transcript_path, recorded_at, updated_at
FROM code_agent_conversation_history;

DROP TABLE code_agent_conversation_history;
ALTER TABLE code_agent_conversation_history_new RENAME TO code_agent_conversation_history;
