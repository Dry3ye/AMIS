CREATE TABLE history_parts (
    part_id TEXT PRIMARY KEY,
    checksum TEXT NOT NULL,
    payload BLOB NOT NULL,
    fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
