-- Confirmation claims survive retries and campaign deletion.
CREATE TABLE research_seals (
    family TEXT NOT NULL,
    revision TEXT NOT NULL,
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL,
    job_id TEXT UNIQUE NOT NULL,
    claimed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (family, revision, start_at, end_at)
);
CREATE TABLE intelligence_turns (
    id INTEGER PRIMARY KEY,
    thread TEXT NOT NULL,
    scope TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    provider TEXT NOT NULL,
    prompt TEXT NOT NULL,
    reply TEXT NOT NULL,
    evidence TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX idx_intelligence_thread ON intelligence_turns(thread, id);
