-- Phase A: bring the journal and RAG schemas under migration control.
-- Previously both tables were created ad-hoc in application code, which broke
-- ADR-007's "every schema change = new numbered migration" rule.

-- Ordered reads of the event log scan by seq; index it.
CREATE INDEX IF NOT EXISTS idx_event_log_seq ON event_log (seq);

-- Trade and run journal entries (Phase 10).
CREATE TABLE IF NOT EXISTS journal_entries (
    entry_id       TEXT PRIMARY KEY,
    entry_type     TEXT NOT NULL,
    run_id         TEXT NOT NULL,
    hypothesis_id  TEXT,
    strategy       TEXT,
    symbol         TEXT,
    side           TEXT,
    entry_price    REAL,
    exit_price     REAL,
    quantity       REAL,
    pnl            REAL,
    entry_time     TEXT,
    exit_time      TEXT,
    rationale      TEXT,
    ai_review      TEXT,
    run_type       TEXT,
    status         TEXT,
    started_at     TEXT,
    finished_at    TEXT,
    total_trades   INTEGER,
    total_pnl      REAL,
    expectancy     REAL,
    win_rate       REAL,
    profit_factor  REAL,
    sharpe         REAL,
    max_drawdown   REAL,
    turnover       REAL,
    ai_summary     TEXT,
    tags           TEXT,
    created_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_journal_run ON journal_entries (run_id);
CREATE INDEX IF NOT EXISTS idx_journal_hypothesis ON journal_entries (hypothesis_id);
CREATE INDEX IF NOT EXISTS idx_journal_created ON journal_entries (created_at);

-- Research-note retrieval index (Phase 9).
CREATE TABLE IF NOT EXISTS documents (
    doc_id     TEXT PRIMARY KEY,
    content    TEXT NOT NULL,
    metadata   TEXT NOT NULL,
    embedding  TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now'))
);
