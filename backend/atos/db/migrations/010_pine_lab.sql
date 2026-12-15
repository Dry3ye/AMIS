CREATE TABLE pine_research (
    run_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    request TEXT NOT NULL,
    report TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
