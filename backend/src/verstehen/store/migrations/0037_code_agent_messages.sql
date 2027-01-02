CREATE TABLE code_agent_messages (
    id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    message_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('learner', 'agent')),
    text TEXT NOT NULL,
    FOREIGN KEY (session_id, conversation_id)
        REFERENCES code_agent_conversation_history(session_id, conversation_id)
        ON DELETE CASCADE,
    UNIQUE (session_id, conversation_id, message_id)
);

CREATE INDEX code_agent_messages_by_session ON code_agent_messages(session_id, id);
