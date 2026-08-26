-- Initial canonical schema (ADR-007)
-- 001: event_log — append-only canonical event store

CREATE TABLE IF NOT EXISTS event_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    TEXT NOT NULL UNIQUE,
    event_type  TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    aggregate_id TEXT NOT NULL,
    version     INTEGER NOT NULL DEFAULT 1,
    payload     TEXT NOT NULL,
    seq         INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_event_log_type ON event_log (event_type);
CREATE INDEX IF NOT EXISTS idx_event_log_aggregate ON event_log (aggregate_id);
CREATE INDEX IF NOT EXISTS idx_event_log_occurred ON event_log (occurred_at);