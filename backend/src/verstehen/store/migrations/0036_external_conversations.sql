CREATE TABLE code_projects (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('git', 'folder')),
    path TEXT NOT NULL,
    session_id TEXT NOT NULL REFERENCES code_sessions(session_id) ON DELETE CASCADE,
    UNIQUE (kind, path)
);

CREATE TABLE external_code_conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent TEXT NOT NULL CHECK (agent IN ('claude', 'codex', 'pi', 'omp', 'generic')),
    conversation_id TEXT NOT NULL,
    project_id INTEGER NOT NULL REFERENCES code_projects(id) ON DELETE CASCADE,
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    generation INTEGER NOT NULL DEFAULT 1,
    UNIQUE (agent, conversation_id)
);

CREATE INDEX code_projects_by_session ON code_projects(session_id);
CREATE INDEX external_code_conversations_by_project ON external_code_conversations(project_id);

CREATE TABLE external_code_messages (
    id INTEGER PRIMARY KEY,
    conversation INTEGER NOT NULL REFERENCES external_code_conversations(id) ON DELETE CASCADE,
    message_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('learner', 'agent')),
    text TEXT NOT NULL,
    UNIQUE (conversation, message_id)
);
