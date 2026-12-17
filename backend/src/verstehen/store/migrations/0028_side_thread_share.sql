ALTER TABLE side_threads ADD COLUMN share_with_tutor INTEGER NOT NULL DEFAULT 1 CHECK (share_with_tutor IN (0, 1));
