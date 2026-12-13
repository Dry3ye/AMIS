-- Milestone 1/2: versioned dataset specs, run manifests, session ledgers and reports.
-- Forward-only migration per ADR-007; existing datasets/runs/journals are untouched.

CREATE TABLE dataset_specs (
    dataset_id       TEXT PRIMARY KEY REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    spec_version     INTEGER NOT NULL,
    spec             TEXT NOT NULL,
    validation       TEXT NOT NULL DEFAULT '{}',
    imported_at      TEXT NOT NULL
);

CREATE TABLE run_manifests (
    run_id           TEXT PRIMARY KEY REFERENCES runs(run_id) ON DELETE CASCADE,
    config_hash      TEXT NOT NULL,
    manifest         TEXT NOT NULL,
    created_at       TEXT NOT NULL
);

CREATE TABLE run_trades (
    run_id           TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    trade_index      INTEGER NOT NULL,
    instrument_id    TEXT NOT NULL,
    model            TEXT NOT NULL,
    side             TEXT NOT NULL,
    session_name     TEXT NOT NULL,
    session_date     TEXT NOT NULL,
    signal_time      TEXT NOT NULL,
    entry_time       TEXT NOT NULL,
    exit_time        TEXT NOT NULL,
    entry_price      REAL NOT NULL,
    exit_price       REAL NOT NULL,
    stop_price       REAL NOT NULL,
    target_price     REAL,
    quantity         REAL NOT NULL,
    multiplier       REAL NOT NULL,
    gross_pnl        REAL NOT NULL,
    spread_cost      REAL NOT NULL,
    slippage_cost    REAL NOT NULL,
    fees             REAL NOT NULL,
    net_pnl          REAL NOT NULL,
    planned_risk     REAL NOT NULL,
    realised_risk    REAL NOT NULL,
    net_r            REAL,
    exit_reason      TEXT NOT NULL,
    flags            TEXT NOT NULL DEFAULT '[]',
    holding_bars     INTEGER NOT NULL,
    trade            TEXT NOT NULL,
    PRIMARY KEY (run_id, trade_index)
);

CREATE TABLE run_sessions (
    run_id           TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    session_name     TEXT NOT NULL,
    session_date     TEXT NOT NULL,
    status           TEXT NOT NULL,
    reason           TEXT,
    trade_index      INTEGER,
    PRIMARY KEY (run_id, session_name, session_date)
);

CREATE TABLE run_reports (
    run_id           TEXT PRIMARY KEY REFERENCES runs(run_id) ON DELETE CASCADE,
    status           TEXT NOT NULL,
    report           TEXT NOT NULL,
    created_at       TEXT NOT NULL
);
