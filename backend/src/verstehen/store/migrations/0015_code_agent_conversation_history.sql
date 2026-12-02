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
SELECT
    session_id,
    conversation_id,
    (SELECT agent FROM code_agent_conversations latest
        WHERE latest.session_id = rows.session_id AND latest.conversation_id = rows.conversation_id
        ORDER BY updated_at DESC, pane_id DESC LIMIT 1),
    (SELECT pane_id FROM code_agent_conversations latest
        WHERE latest.session_id = rows.session_id AND latest.conversation_id = rows.conversation_id
        ORDER BY updated_at DESC, pane_id DESC LIMIT 1),
    (SELECT transcript_path FROM code_agent_conversations latest
        WHERE latest.session_id = rows.session_id AND latest.conversation_id = rows.conversation_id
            AND transcript_path IS NOT NULL
        ORDER BY updated_at DESC, pane_id DESC LIMIT 1),
    MIN(updated_at),
    MAX(updated_at)
FROM code_agent_conversations rows
GROUP BY session_id, conversation_id;

INSERT INTO sync_log (
    entity, op, entity_id, session_id, payload, origin_device_id, origin_seq, created_at
)
SELECT
    'session',
    'upsert',
    code.id,
    code.id,
    json_object(
        'id', code.id, 'title', code.title, 'kind', code.kind,
        'created_at', code.created_at, 'updated_at', code.updated_at,
        'model_account', code.model_account, 'model_id', code.model_id,
        'thinking_level', code.thinking_level
    ),
    state.device_id,
    (SELECT COALESCE(MAX(origin_seq), 0) FROM sync_log WHERE origin_device_id = state.device_id)
        + ROW_NUMBER() OVER (ORDER BY code.created_at, code.id),
    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
FROM sessions code, sync_state state
WHERE code.kind = 'code' AND state.id = 1;
