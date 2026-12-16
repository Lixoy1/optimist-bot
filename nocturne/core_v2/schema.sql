PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    source_id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL,
    title TEXT NOT NULL,
    url TEXT,
    language TEXT,
    author TEXT,
    publisher TEXT,
    url_status TEXT NOT NULL DEFAULT 'unknown'
      CHECK(url_status IN ('verified_opened','search_snippet_only','unverified','unavailable','not_applicable')),
    access_status TEXT NOT NULL DEFAULT 'unknown'
      CHECK(access_status IN ('public','login_required','private','not_applicable','unknown')),
    integrity_score REAL CHECK(integrity_score IS NULL OR integrity_score BETWEEN 0 AND 1),
    authority_score REAL CHECK(authority_score IS NULL OR authority_score BETWEEN 0 AND 1),
    freshness_score REAL CHECK(freshness_score IS NULL OR freshness_score BETWEEN 0 AND 1),
    score_basis TEXT,
    published_at TEXT,
    first_retrieved_at TEXT NOT NULL,
    last_retrieved_at TEXT NOT NULL,
    game_version TEXT,
    server_scope TEXT,
    notes TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS source_versions (
    source_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    snapshot_json TEXT NOT NULL,
    snapshot_hash TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    change_kind TEXT NOT NULL,
    PRIMARY KEY(source_id, version),
    FOREIGN KEY(source_id) REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS evidence_snapshots (
    evidence_id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL,
    source_url TEXT,
    page_title TEXT,
    content_hash TEXT,
    captured_at TEXT NOT NULL,
    published_at TEXT,
    game_version TEXT,
    server_scope TEXT,
    language TEXT,
    evidence_kind TEXT NOT NULL
      CHECK(evidence_kind IN ('game_screenshot','game_video','api_response','official_page','community_page','community_message','spreadsheet','catalogue_snapshot','search_snippet','user_report','other')),
    excerpt TEXT,
    locator_json TEXT NOT NULL DEFAULT '{}',
    asset_ref TEXT,
    raw_material_ref TEXT,
    review_status TEXT NOT NULL DEFAULT 'unreviewed'
      CHECK(review_status IN ('unreviewed','reviewed','rejected','restricted')),
    notes TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(source_id) REFERENCES sources(source_id)
);
CREATE INDEX IF NOT EXISTS idx_evidence_source ON evidence_snapshots(source_id, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_evidence_hash ON evidence_snapshots(content_hash);

CREATE TABLE IF NOT EXISTS entities (
    entity_id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    game_id TEXT,
    canonical_name TEXT NOT NULL,
    display_name TEXT,
    language TEXT,
    entity_status TEXT NOT NULL DEFAULT 'active'
      CHECK(entity_status IN ('active','provisional','unresolved','deprecated','outdated')),
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_entities_game_id ON entities(entity_type, game_id);
CREATE INDEX IF NOT EXISTS idx_entities_name ON entities(entity_type, canonical_name);

CREATE TABLE IF NOT EXISTS entity_aliases (
    alias_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_id TEXT NOT NULL,
    alias_text TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    language TEXT,
    alias_type TEXT NOT NULL DEFAULT 'localized'
      CHECK(alias_type IN ('localized','transliteration','gender_variant','historical_spelling','community_name','possible_alias')),
    resolution_status TEXT NOT NULL DEFAULT 'confirmed'
      CHECK(resolution_status IN ('confirmed','unresolved','rejected','deprecated')),
    source_id TEXT,
    evidence_id TEXT,
    confidence REAL CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1),
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(entity_id) REFERENCES entities(entity_id),
    FOREIGN KEY(source_id) REFERENCES sources(source_id),
    FOREIGN KEY(evidence_id) REFERENCES evidence_snapshots(evidence_id)
);
CREATE INDEX IF NOT EXISTS idx_alias_normalized ON entity_aliases(normalized_alias, resolution_status);

CREATE TABLE IF NOT EXISTS entity_snapshots (
    entity_id TEXT NOT NULL,
    snapshot_version INTEGER NOT NULL,
    dataset_version TEXT NOT NULL,
    source_id TEXT NOT NULL,
    record_json TEXT NOT NULL,
    record_hash TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    game_version TEXT,
    record_status TEXT NOT NULL DEFAULT 'archive_record'
      CHECK(record_status IN ('archive_record','observed_api','official','confirmed','community','outdated')),
    PRIMARY KEY(entity_id, snapshot_version),
    FOREIGN KEY(entity_id) REFERENCES entities(entity_id),
    FOREIGN KEY(source_id) REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS facts (
    fact_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    subject_id TEXT NOT NULL,
    predicate TEXT NOT NULL,
    value_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN (
      'archive_record','observed_api','official','confirmed','community','hypothesis','disputed','outdated'
    )),
    claim_confidence REAL CHECK(claim_confidence IS NULL OR claim_confidence BETWEEN 0 AND 1),
    confidence_basis TEXT,
    primary_source_id TEXT,
    observed_at TEXT,
    valid_from TEXT,
    valid_until TEXT,
    game_version TEXT,
    server_scope TEXT,
    derivation_method TEXT,
    derivation_version TEXT,
    derivation_inputs_json TEXT NOT NULL DEFAULT '[]',
    content_hash TEXT NOT NULL,
    change_kind TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    PRIMARY KEY(fact_id, version),
    FOREIGN KEY(subject_id) REFERENCES entities(entity_id),
    FOREIGN KEY(primary_source_id) REFERENCES sources(source_id)
);
CREATE INDEX IF NOT EXISTS idx_facts_subject_predicate ON facts(subject_id, predicate, version DESC);
CREATE INDEX IF NOT EXISTS idx_facts_status ON facts(status, version DESC);

CREATE TABLE IF NOT EXISTS fact_evidence (
    fact_id TEXT NOT NULL,
    fact_version INTEGER NOT NULL,
    evidence_id TEXT NOT NULL,
    stance TEXT NOT NULL CHECK(stance IN ('supports','contradicts','qualifies','context_only')),
    note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY(fact_id, fact_version, evidence_id, stance),
    FOREIGN KEY(fact_id, fact_version) REFERENCES facts(fact_id, version),
    FOREIGN KEY(evidence_id) REFERENCES evidence_snapshots(evidence_id)
);

CREATE TABLE IF NOT EXISTS fact_links (
    link_id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_fact_id TEXT NOT NULL,
    from_fact_version INTEGER NOT NULL,
    to_fact_id TEXT NOT NULL,
    to_fact_version INTEGER NOT NULL,
    link_type TEXT NOT NULL CHECK(link_type IN (
      'corroborates','contradicts','extends','refines','supersedes','duplicates','qualifies'
    )),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(from_fact_id, from_fact_version) REFERENCES facts(fact_id, version),
    FOREIGN KEY(to_fact_id, to_fact_version) REFERENCES facts(fact_id, version),
    UNIQUE(from_fact_id, from_fact_version, to_fact_id, to_fact_version, link_type)
);

CREATE TABLE IF NOT EXISTS fact_dependencies (
    fact_id TEXT NOT NULL,
    fact_version INTEGER NOT NULL,
    depends_on_fact_id TEXT NOT NULL,
    depends_on_version INTEGER NOT NULL,
    input_role TEXT,
    PRIMARY KEY(fact_id, fact_version, depends_on_fact_id, depends_on_version),
    FOREIGN KEY(fact_id, fact_version) REFERENCES facts(fact_id, version),
    FOREIGN KEY(depends_on_fact_id, depends_on_version) REFERENCES facts(fact_id, version)
);
CREATE INDEX IF NOT EXISTS idx_fact_dependencies_input ON fact_dependencies(depends_on_fact_id, depends_on_version);

CREATE TABLE IF NOT EXISTS relations (
    relation_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    from_entity_id TEXT NOT NULL,
    to_entity_id TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN (
      'archive_record','observed_api','official','confirmed','community','hypothesis','disputed','outdated'
    )),
    confidence REAL CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1),
    source_id TEXT,
    evidence_note TEXT NOT NULL DEFAULT '',
    valid_from TEXT,
    valid_until TEXT,
    change_kind TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(relation_id, version),
    FOREIGN KEY(from_entity_id) REFERENCES entities(entity_id),
    FOREIGN KEY(to_entity_id) REFERENCES entities(entity_id),
    FOREIGN KEY(source_id) REFERENCES sources(source_id)
);
CREATE INDEX IF NOT EXISTS idx_relations_from ON relations(from_entity_id, relation_type, version DESC);
CREATE INDEX IF NOT EXISTS idx_relations_to ON relations(to_entity_id, relation_type, version DESC);

CREATE TABLE IF NOT EXISTS relation_evidence (
    relation_id TEXT NOT NULL,
    relation_version INTEGER NOT NULL,
    evidence_id TEXT NOT NULL,
    stance TEXT NOT NULL CHECK(stance IN ('supports','contradicts','qualifies','context_only')),
    PRIMARY KEY(relation_id, relation_version, evidence_id, stance),
    FOREIGN KEY(relation_id, relation_version) REFERENCES relations(relation_id, version),
    FOREIGN KEY(evidence_id) REFERENCES evidence_snapshots(evidence_id)
);

CREATE TABLE IF NOT EXISTS conflicts (
    conflict_id TEXT PRIMARY KEY,
    subject_id TEXT,
    predicate TEXT,
    conflict_type TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'open' CHECK(state IN ('open','resolved','deferred','invalidated')),
    summary TEXT NOT NULL,
    resolution TEXT,
    resolution_evidence_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(subject_id) REFERENCES entities(entity_id),
    FOREIGN KEY(resolution_evidence_id) REFERENCES evidence_snapshots(evidence_id)
);

CREATE TABLE IF NOT EXISTS conflict_claims (
    conflict_id TEXT NOT NULL,
    fact_id TEXT NOT NULL,
    fact_version INTEGER NOT NULL,
    side_label TEXT NOT NULL,
    PRIMARY KEY(conflict_id, fact_id, fact_version),
    FOREIGN KEY(conflict_id) REFERENCES conflicts(conflict_id),
    FOREIGN KEY(fact_id, fact_version) REFERENCES facts(fact_id, version)
);

CREATE TABLE IF NOT EXISTS knowledge_gaps (
    gap_id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    question TEXT NOT NULL,
    impact TEXT NOT NULL,
    priority INTEGER NOT NULL CHECK(priority BETWEEN 1 AND 5),
    status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','investigating','blocked','resolved','deferred')),
    verification_method TEXT,
    acceptance_criteria TEXT,
    owner TEXT,
    related_entity_id TEXT,
    related_fact_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(related_entity_id) REFERENCES entities(entity_id)
);

CREATE TABLE IF NOT EXISTS event_templates (
    event_id TEXT PRIMARY KEY,
    canonical_name TEXT NOT NULL,
    event_type TEXT NOT NULL,
    duration_days REAL,
    recurrence_text TEXT,
    timezone TEXT,
    access_conditions_json TEXT NOT NULL DEFAULT '{}',
    rules_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'community' CHECK(status IN ('official','confirmed','community','forecast','hypothesis','outdated')),
    source_id TEXT,
    notes TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    FOREIGN KEY(source_id) REFERENCES sources(source_id)
);

CREATE TABLE IF NOT EXISTS event_observations (
    observation_id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    server_scope TEXT,
    region TEXT,
    starts_at TEXT,
    ends_at TEXT,
    observed_at TEXT NOT NULL,
    schedule_kind TEXT NOT NULL CHECK(schedule_kind IN ('in_game_screen','official_announcement','user_report','community_forecast','historical_archive')),
    status TEXT NOT NULL CHECK(status IN ('observed','announced','forecast','expired','disputed')),
    source_id TEXT,
    evidence_id TEXT,
    details_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(event_id) REFERENCES event_templates(event_id),
    FOREIGN KEY(source_id) REFERENCES sources(source_id),
    FOREIGN KEY(evidence_id) REFERENCES evidence_snapshots(evidence_id)
);

CREATE TABLE IF NOT EXISTS calculations (
    calculation_id TEXT PRIMARY KEY,
    calculation_type TEXT NOT NULL,
    engine_name TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    input_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    precision_label TEXT NOT NULL,
    fact_refs_json TEXT NOT NULL DEFAULT '[]',
    warnings_json TEXT NOT NULL DEFAULT '[]',
    calculated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_candidates_v2 (
    candidate_id TEXT PRIMARY KEY,
    candidate_type TEXT NOT NULL CHECK(candidate_type IN ('fact','relation','entity_alias','event_rule','source_update')),
    source_id TEXT NOT NULL,
    evidence_id TEXT,
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','deferred')),
    submitted_at TEXT NOT NULL,
    reviewed_at TEXT,
    reviewer TEXT,
    review_note TEXT,
    FOREIGN KEY(source_id) REFERENCES sources(source_id),
    FOREIGN KEY(evidence_id) REFERENCES evidence_snapshots(evidence_id)
);
CREATE INDEX IF NOT EXISTS idx_core_v2_candidates_status ON knowledge_candidates_v2(status, submitted_at DESC);

CREATE TABLE IF NOT EXISTS assets (
    asset_id TEXT PRIMARY KEY,
    asset_type TEXT NOT NULL,
    owner_entity_id TEXT,
    game_record_id TEXT,
    relative_path TEXT NOT NULL,
    repository_url TEXT NOT NULL,
    path_exists_in_repository_tree INTEGER NOT NULL CHECK(path_exists_in_repository_tree IN (0,1)),
    source_id TEXT NOT NULL,
    visual_review_status TEXT NOT NULL DEFAULT 'not_visually_reviewed'
      CHECK(visual_review_status IN ('not_visually_reviewed','visually_reviewed','missing','rejected')),
    raw_image_ref TEXT,
    notes TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(owner_entity_id) REFERENCES entities(entity_id),
    FOREIGN KEY(source_id) REFERENCES sources(source_id)
);
CREATE INDEX IF NOT EXISTS idx_assets_owner ON assets(owner_entity_id, asset_type);
CREATE INDEX IF NOT EXISTS idx_assets_path ON assets(relative_path);

CREATE TABLE IF NOT EXISTS event_template_versions (
    event_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    source_id TEXT,
    status TEXT NOT NULL,
    template_json TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    change_kind TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    PRIMARY KEY(event_id, version),
    FOREIGN KEY(event_id) REFERENCES event_templates(event_id),
    FOREIGN KEY(source_id) REFERENCES sources(source_id)
);