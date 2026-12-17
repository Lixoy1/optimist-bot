-- Version 2: evidence-backed event aliases and template evidence links.
-- The original Core v2 schema (version 1) remains immutable and checksum-pinned.

CREATE TABLE IF NOT EXISTS event_template_evidence (
    event_id TEXT NOT NULL,
    event_version INTEGER NOT NULL,
    evidence_id TEXT NOT NULL,
    stance TEXT NOT NULL CHECK(stance IN ('supports','contradicts','qualifies','context_only')),
    note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(event_id, event_version, evidence_id, stance),
    FOREIGN KEY(event_id, event_version) REFERENCES event_template_versions(event_id, version),
    FOREIGN KEY(evidence_id) REFERENCES evidence_snapshots(evidence_id)
);

CREATE INDEX IF NOT EXISTS idx_event_template_evidence_evidence
    ON event_template_evidence(evidence_id);

CREATE TABLE IF NOT EXISTS event_aliases (
    event_id TEXT NOT NULL,
    alias_text TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT '',
    alias_type TEXT NOT NULL DEFAULT 'localized'
      CHECK(alias_type IN ('canonical','localized','transliteration','community_name','historical_spelling')),
    resolution_status TEXT NOT NULL DEFAULT 'confirmed'
      CHECK(resolution_status IN ('confirmed','unresolved','deprecated')),
    source_id TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    confidence REAL CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1),
    created_at TEXT NOT NULL,
    PRIMARY KEY(event_id, normalized_alias, language),
    FOREIGN KEY(event_id) REFERENCES event_templates(event_id),
    FOREIGN KEY(source_id) REFERENCES sources(source_id),
    FOREIGN KEY(evidence_id) REFERENCES evidence_snapshots(evidence_id)
);

CREATE INDEX IF NOT EXISTS idx_event_aliases_normalized
    ON event_aliases(normalized_alias, resolution_status);

CREATE INDEX IF NOT EXISTS idx_event_observations_event_time
    ON event_observations(event_id, observed_at DESC);

CREATE INDEX IF NOT EXISTS idx_event_observations_status
    ON event_observations(status, starts_at);
