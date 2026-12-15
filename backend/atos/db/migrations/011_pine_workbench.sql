CREATE TABLE pine_proposals (
    proposal_id TEXT PRIMARY KEY,
    parent_hash TEXT NOT NULL,
    proposal TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE pine_jobs (
    job_id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK(status IN ('queued','running','interrupted','completed','failed','cancelled')),
    plan TEXT NOT NULL,
    checkpoint TEXT NOT NULL DEFAULT '{}',
    report TEXT,
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_pine_jobs_status ON pine_jobs(status,created_at);
CREATE TABLE pine_final_exposures (
    job_id TEXT PRIMARY KEY REFERENCES pine_jobs(job_id),
    dataset_hash TEXT NOT NULL,
    starts TEXT NOT NULL,
    ends TEXT NOT NULL,
    exposed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE pine_paper_sessions (
    session_id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    settings TEXT NOT NULL,
    seed TEXT NOT NULL,
    bars TEXT NOT NULL DEFAULT '[]',
    report TEXT NOT NULL DEFAULT '{}',
    revision INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE pine_comparisons (
    comparison_id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES pine_jobs(job_id),
    csv_hash TEXT NOT NULL,
    report TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
