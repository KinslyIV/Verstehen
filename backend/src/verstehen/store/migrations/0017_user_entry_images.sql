ALTER TABLE side_exchanges ADD COLUMN images TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(images));
