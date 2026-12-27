ALTER TABLE devices ADD COLUMN manages_files INTEGER NOT NULL DEFAULT 0;
ALTER TABLE devices ADD COLUMN sync_device_id TEXT;
CREATE UNIQUE INDEX devices_active_sync_identity ON devices(sync_device_id)
WHERE revoked_at IS NULL AND sync_device_id IS NOT NULL;

CREATE TABLE file_mappings (
    id TEXT PRIMARY KEY,
    laptop_id TEXT NOT NULL,
    server_id TEXT NOT NULL,
    laptop_root TEXT NOT NULL,
    server_root TEXT NOT NULL
);

CREATE TABLE portable_attachments (
    id TEXT PRIMARY KEY,
    attachments TEXT NOT NULL CHECK (json_valid(attachments))
);

CREATE TABLE job_sources (
    job_id TEXT PRIMARY KEY,
    original TEXT NOT NULL,
    replacement TEXT NOT NULL,
    uploaded INTEGER NOT NULL CHECK (uploaded IN (0, 1))
);
