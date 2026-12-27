ALTER TABLE jobs RENAME TO legacy_jobs;

CREATE TABLE jobs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('research', 'demo', 'visual', 'pdf')),
    input TEXT NOT NULL CHECK (json_valid(input)),
    status TEXT NOT NULL CHECK (status IN ('running', 'done', 'error')),
    activity TEXT NOT NULL,
    result TEXT CHECK (result IS NULL OR json_valid(result)),
    error TEXT,
    delivery_kind TEXT CHECK (delivery_kind IN ('result', 'abort', 'failure')),
    usage TEXT CHECK (usage IS NULL OR json_valid(usage)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    owner_device_id TEXT NOT NULL,
    attempt INTEGER NOT NULL CHECK (attempt > 0),
    revision INTEGER NOT NULL CHECK (revision >= 0)
);

CREATE TABLE session_jobs (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    job_id TEXT NOT NULL REFERENCES jobs(id),
    tool_call_id TEXT NOT NULL,
    cancelled_at TEXT,
    legacy_delivered INTEGER NOT NULL DEFAULT 0 CHECK (legacy_delivered IN (0, 1)),
    UNIQUE (session_id, tool_call_id),
    UNIQUE (session_id, job_id)
);
CREATE INDEX session_jobs_by_job ON session_jobs(job_id);
CREATE INDEX entries_by_job_delivery ON entries(session_id, json_extract(payload, '$.details.job_id'))
WHERE json_extract(payload, '$.marker_type') IN ('subagent-steer', 'subagent-abort');

INSERT INTO jobs
SELECT id, kind, input, status, activity, result, error, delivery_kind, usage,
       created_at, updated_at, coalesce(owner_device_id, (SELECT device_id FROM sync_state)),
       1, 0
FROM legacy_jobs;

INSERT INTO session_jobs
SELECT session_id || ':' || id, session_id, id, tool_call_id, NULL,
       CASE WHEN delivery_status = 'delivered' AND NOT EXISTS (
           SELECT 1 FROM entries WHERE entries.session_id = legacy_jobs.session_id
               AND json_extract(payload, '$.marker_type') IN ('subagent-steer', 'subagent-abort')
               AND json_extract(payload, '$.details.job_id') = legacy_jobs.id
       ) THEN 1 ELSE 0 END
FROM legacy_jobs;

INSERT OR IGNORE INTO sync_tombstones
SELECT 'session_job', session_id || ':' || removed_job.value, created_at,
       (SELECT device_id FROM sync_state)
FROM session_rewinds, json_each(session_rewinds.removed, '$.jobs') AS removed_job;

DROP TABLE legacy_jobs;

-- Keep origin and server sequence receipts for old pushes. Publish current rows in the new shape.
UPDATE sync_log SET entity = 'legacy_job' WHERE entity = 'job';
CREATE INDEX sync_log_job_changes ON sync_log(entity_id, change_seq) WHERE entity = 'job';

INSERT INTO sync_log (entity, op, entity_id, session_id, payload, origin_device_id, origin_seq, created_at)
SELECT 'job', 'upsert', jobs.id, NULL,
       json_object('id', jobs.id, 'kind', kind, 'input', json(input), 'status', jobs.status,
                   'activity', activity, 'result', json(result), 'error', error,
                   'delivery_kind', delivery_kind, 'usage', json(usage), 'created_at', created_at,
                   'updated_at', updated_at, 'owner_device_id', owner_device_id,
                   'attempt', attempt, 'revision', revision),
       device_id, seq + row_number() OVER (ORDER BY jobs.id), updated_at
FROM jobs, sync_state, (SELECT coalesce(max(origin_seq), 0) AS seq FROM sync_log
                       WHERE origin_device_id = (SELECT device_id FROM sync_state));

INSERT INTO sync_log (entity, op, entity_id, session_id, payload, origin_device_id, origin_seq, created_at)
SELECT 'session_job', 'upsert', session_jobs.id, session_id,
       json_object('id', session_jobs.id, 'session_id', session_id, 'job_id', job_id,
                   'tool_call_id', tool_call_id, 'cancelled_at', cancelled_at,
                   'legacy_delivered', legacy_delivered),
       device_id, seq + row_number() OVER (ORDER BY session_jobs.id), jobs.updated_at
FROM session_jobs JOIN jobs ON job_id = jobs.id, sync_state,
     (SELECT coalesce(max(origin_seq), 0) AS seq FROM sync_log
      WHERE origin_device_id = (SELECT device_id FROM sync_state));


ALTER TABLE usage ADD COLUMN job_id TEXT;
ALTER TABLE usage ADD COLUMN job_attempt INTEGER;
CREATE INDEX usage_by_job ON usage(job_id) WHERE job_id IS NOT NULL;

DROP TRIGGER delete_session_usage;
CREATE TRIGGER delete_session_usage AFTER DELETE ON sessions
BEGIN
    DELETE FROM usage WHERE session_id = OLD.id AND job_id IS NULL;
END;
