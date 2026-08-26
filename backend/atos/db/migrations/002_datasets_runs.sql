-- Phase 4: dataset registry, run tracking, scoped event log (ADR-007)
-- 002: datasets, runs, event_log.run_id

CREATE TABLE IF NOT EXISTS datasets (
    dataset_id   TEXT PRIMARY KEY,
    symbol       TEXT NOT NULL,
    timeframe    TEXT NOT NULL,
    source       TEXT NOT NULL,
    rows         INTEGER NOT NULL DEFAULT 0,
    first_ts     TEXT,
    last_ts      TEXT,
    checksum     TEXT,
    registered_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS runs (
    run_id       TEXT PRIMARY KEY,
    run_type     TEXT NOT NULL,
    strategy     TEXT NOT NULL,
    hypothesis_id TEXT,
    dataset_id   TEXT REFERENCES datasets(dataset_id),
    started_at   TEXT NOT NULL,
    finished_at  TEXT,
    status       TEXT NOT NULL DEFAULT 'running',
    metadata     TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_runs_type ON runs (run_type);
CREATE INDEX IF NOT EXISTS idx_runs_status ON runs (status);
CREATE INDEX IF NOT EXISTS idx_runs_dataset ON runs (dataset_id);

ALTER TABLE event_log ADD COLUMN run_id TEXT;

CREATE INDEX IF NOT EXISTS idx_event_log_run ON event_log (run_id, seq);