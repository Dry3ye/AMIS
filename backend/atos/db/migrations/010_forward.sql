CREATE TABLE forward_runs (
 id TEXT PRIMARY KEY,
 state TEXT NOT NULL CHECK(state IN ('active','stopped')),
 snapshot TEXT NOT NULL,
 report TEXT NOT NULL,
 revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE forward_bars (
 run_id TEXT NOT NULL REFERENCES forward_runs(id),
 ts INTEGER NOT NULL,
 candle TEXT NOT NULL,
 received INTEGER NOT NULL,
 PRIMARY KEY(run_id, ts)
);
