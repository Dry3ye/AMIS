CREATE TABLE studio_rules (
    rule_id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    definition TEXT NOT NULL,
    hypothesis TEXT NOT NULL,
    parent_id TEXT REFERENCES studio_rules(rule_id),
    generation INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
