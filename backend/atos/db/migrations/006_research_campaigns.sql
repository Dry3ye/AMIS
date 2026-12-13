-- Milestone 5: research campaigns, experiment ancestry and background jobs.
-- Forward-only per ADR-007. Nothing existing is altered; every new table is
-- additive and cascades from the campaign it belongs to.

CREATE TABLE research_campaigns (
    campaign_id      TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    hypothesis_id    TEXT NOT NULL,
    phase            TEXT NOT NULL DEFAULT 'explore',
    status           TEXT NOT NULL DEFAULT 'open',
    -- Budgets are declared at creation and enforced by the runner. Storing them
    -- with the campaign is what makes "we stopped after N trials" auditable
    -- rather than a value someone retypes in a report.
    max_trials       INTEGER NOT NULL DEFAULT 200,
    max_wall_seconds REAL NOT NULL DEFAULT 3600,
    max_bars         INTEGER NOT NULL DEFAULT 500000,
    -- Full experiment ancestry: the campaign this one descends from, plus a
    -- free-form parent run id, so a tree of experiments can be reconstructed.
    parent_campaign_id TEXT REFERENCES research_campaigns(campaign_id) ON DELETE SET NULL,
    parent_run_id    TEXT,
    config           TEXT NOT NULL DEFAULT '{}',
    created_at       TEXT NOT NULL,
    closed_at        TEXT
);

CREATE INDEX IF NOT EXISTS idx_campaigns_status ON research_campaigns (status);
CREATE INDEX IF NOT EXISTS idx_campaigns_hypothesis ON research_campaigns (hypothesis_id);

CREATE TABLE research_jobs (
    job_id           TEXT PRIMARY KEY,
    campaign_id      TEXT NOT NULL REFERENCES research_campaigns(campaign_id) ON DELETE CASCADE,
    job_type         TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'queued',
    -- Inputs are hashed so an identical submission is detectable, and stored so
    -- the job can be reproduced without the caller's request object.
    inputs_hash      TEXT NOT NULL,
    inputs           TEXT NOT NULL DEFAULT '{}',
    progress         REAL NOT NULL DEFAULT 0.0,
    processed        INTEGER NOT NULL DEFAULT 0,
    total            INTEGER NOT NULL DEFAULT 0,
    trials_used      INTEGER NOT NULL DEFAULT 0,
    -- Cancellation is cooperative: the runner checks this flag between units
    -- of work, so a cancel never leaves a half-written result marked complete.
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    -- Checkpoint is opaque JSON the runner defines; its only contract is that
    -- resuming from it must not repeat completed work.
    checkpoint       TEXT,
    result           TEXT,
    error            TEXT,
    created_at       TEXT NOT NULL,
    started_at       TEXT,
    finished_at      TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_campaign ON research_jobs (campaign_id);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON research_jobs (status);

CREATE TABLE research_trials (
    campaign_id      TEXT NOT NULL REFERENCES research_campaigns(campaign_id) ON DELETE CASCADE,
    job_id           TEXT REFERENCES research_jobs(job_id) ON DELETE CASCADE,
    trial_index      INTEGER NOT NULL,
    -- ADR-005 §4: promotion review sees the full trial history, not the best run.
    parameters       TEXT NOT NULL DEFAULT '{}',
    score            REAL,
    metric           TEXT NOT NULL DEFAULT 'expectancy_cash',
    trades           INTEGER NOT NULL DEFAULT 0,
    discarded        INTEGER NOT NULL DEFAULT 0,
    note             TEXT NOT NULL DEFAULT '',
    created_at       TEXT NOT NULL,
    PRIMARY KEY (campaign_id, trial_index)
);

CREATE INDEX IF NOT EXISTS idx_trials_job ON research_trials (job_id);

-- Provider download state: resumable pulls and immutable revisions.
CREATE TABLE data_downloads (
    download_id      TEXT PRIMARY KEY,
    provider_name    TEXT NOT NULL,
    instrument_id    TEXT NOT NULL,
    timeframe        TEXT NOT NULL,
    status           TEXT NOT NULL DEFAULT 'pending',
    cursor           TEXT NOT NULL DEFAULT '{}',
    -- Every revision appends; a re-download that disagrees with a stored
    -- dataset never overwrites it.
    revision         INTEGER NOT NULL DEFAULT 1,
    dataset_id       TEXT,
    content_hash     TEXT,
    requested_start  TEXT,
    requested_end    TEXT,
    bars             INTEGER NOT NULL DEFAULT 0,
    error            TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_downloads_instrument ON data_downloads (provider_name, instrument_id, timeframe);

-- Provenance evidence for independently verified datasets. A row here is the
-- only thing that can lift a dataset out of 'imported'.
CREATE TABLE dataset_verification (
    dataset_id       TEXT PRIMARY KEY REFERENCES datasets(dataset_id) ON DELETE CASCADE,
    origin           TEXT NOT NULL,
    reference_source TEXT NOT NULL,
    reference_url    TEXT,
    compared_bars    INTEGER NOT NULL,
    tolerance_price  REAL NOT NULL,
    max_abs_difference REAL NOT NULL,
    passed           INTEGER NOT NULL,
    checked_at       TEXT NOT NULL,
    checked_by       TEXT NOT NULL DEFAULT '',
    notes            TEXT NOT NULL DEFAULT ''
);
