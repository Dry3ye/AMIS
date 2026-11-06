-- Phase 1: retain imported historical bars and explicit provider provenance.
ALTER TABLE datasets ADD COLUMN canonical_instrument_id TEXT;
ALTER TABLE datasets ADD COLUMN provider_symbol TEXT;
ALTER TABLE datasets ADD COLUMN provenance TEXT NOT NULL DEFAULT '{}';

CREATE TABLE market_bars (
    dataset_id       TEXT NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    sequence         INTEGER NOT NULL,
    occurred_at      TEXT NOT NULL,
    provider_symbol  TEXT NOT NULL,
    open             REAL NOT NULL,
    high             REAL NOT NULL,
    low              REAL NOT NULL,
    close            REAL NOT NULL,
    volume           REAL NOT NULL DEFAULT 0,
    provenance       TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (dataset_id, sequence),
    UNIQUE (dataset_id, occurred_at),
    CHECK (open > 0 AND high > 0 AND low > 0 AND close > 0),
    CHECK (volume >= 0),
    CHECK (high >= open AND high >= low AND high >= close),
    CHECK (low <= open AND low <= high AND low <= close)
);

CREATE INDEX idx_market_bars_time ON market_bars (occurred_at, dataset_id);
