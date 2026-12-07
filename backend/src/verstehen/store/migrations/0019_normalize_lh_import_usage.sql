WITH usage_ids AS (
    SELECT
        request_id,
        session_id,
        account,
        input_tokens,
        cache_read_tokens,
        cache_write_tokens,
        CASE
            WHEN instr(request_id, '#') > 0
                THEN substr(request_id, 1, instr(request_id, '#') - 1)
            WHEN request_id LIKE '%:aborted'
                THEN substr(request_id, 1, length(request_id) - 8)
            ELSE request_id
        END AS base_id
    FROM usage
)
UPDATE usage
SET input_tokens = input_tokens + cache_read_tokens + cache_write_tokens
WHERE request_id IN (
    SELECT request_id
    FROM usage_ids
    WHERE input_tokens >= 0
    AND cache_read_tokens >= 0
    AND cache_write_tokens >= 0
    AND (
        account IN ('chatgpt:learnharness-import', 'openai')
        OR input_tokens < cache_read_tokens + cache_write_tokens
        OR NOT (length(base_id) = 32 AND base_id NOT GLOB '*[^0-9a-f]*')
    )
);

WITH lh_sessions AS (
    SELECT session_id, MAX(created_at) AS max_created_at
    FROM (
        SELECT
            session_id,
            created_at,
            account,
            CASE
                WHEN instr(request_id, '#') > 0
                    THEN substr(request_id, 1, instr(request_id, '#') - 1)
                WHEN request_id LIKE '%:aborted'
                    THEN substr(request_id, 1, length(request_id) - 8)
                ELSE request_id
            END AS base_id
        FROM usage
    )
    WHERE account IN ('chatgpt:learnharness-import', 'openai')
    OR NOT (length(base_id) = 32 AND base_id NOT GLOB '*[^0-9a-f]*')
    GROUP BY session_id
)
UPDATE entries
SET payload = json_set(
    payload,
    '$.usage.input_tokens',
    CAST(json_extract(payload, '$.usage.input_tokens') AS INTEGER)
    + CAST(COALESCE(json_extract(payload, '$.usage.cache_read_tokens'), 0) AS INTEGER)
    + CAST(COALESCE(json_extract(payload, '$.usage.cache_write_tokens'), 0) AS INTEGER)
)
WHERE kind = 'assistant'
AND json_type(payload, '$.usage.input_tokens') = 'integer'
AND CAST(json_extract(payload, '$.usage.input_tokens') AS INTEGER) >= 0
AND CAST(COALESCE(json_extract(payload, '$.usage.cache_read_tokens'), 0) AS INTEGER) >= 0
AND CAST(COALESCE(json_extract(payload, '$.usage.cache_write_tokens'), 0) AS INTEGER) >= 0
AND (
    EXISTS (
        SELECT 1
        FROM lh_sessions
        WHERE lh_sessions.session_id = entries.session_id
        AND entries.created_at <= lh_sessions.max_created_at
    )
    OR CAST(json_extract(payload, '$.usage.input_tokens') AS INTEGER)
        < CAST(COALESCE(json_extract(payload, '$.usage.cache_read_tokens'), 0) AS INTEGER)
        + CAST(COALESCE(json_extract(payload, '$.usage.cache_write_tokens'), 0) AS INTEGER)
);
