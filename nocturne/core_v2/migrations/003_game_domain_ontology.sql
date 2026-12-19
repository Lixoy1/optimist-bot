-- Version 3: explicit game-domain ontology and many-to-many scope links.
-- Additive only: legacy facts, relations, evidence and package JSON are not rewritten.
-- Domain assignment is deliberately NOT inferred by this migration.

CREATE TABLE IF NOT EXISTS game_domains (
    domain_id TEXT PRIMARY KEY,
    parent_domain_id TEXT,
    domain_type TEXT NOT NULL CHECK(domain_type IN ('root','category','mode','subsystem','feature')),
    canonical_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','provisional','deprecated')),
    description TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(parent_domain_id) REFERENCES game_domains(domain_id)
);

CREATE INDEX IF NOT EXISTS idx_game_domains_parent
    ON game_domains(parent_domain_id, status);

CREATE TABLE IF NOT EXISTS game_domain_aliases (
    alias_id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain_id TEXT NOT NULL,
    alias_text TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT '',
    alias_type TEXT NOT NULL DEFAULT 'localized'
      CHECK(alias_type IN ('canonical','localized','transliteration','abbreviation','community_name','historical_name')),
    resolution_status TEXT NOT NULL DEFAULT 'confirmed'
      CHECK(resolution_status IN ('confirmed','unresolved','deprecated')),
    confidence REAL CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1),
    source_id TEXT,
    evidence_id TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    FOREIGN KEY(domain_id) REFERENCES game_domains(domain_id),
    FOREIGN KEY(source_id) REFERENCES sources(source_id),
    FOREIGN KEY(evidence_id) REFERENCES evidence_snapshots(evidence_id),
    UNIQUE(domain_id, normalized_alias, language)
);

CREATE INDEX IF NOT EXISTS idx_game_domain_aliases_lookup
    ON game_domain_aliases(normalized_alias, language, resolution_status);

CREATE TABLE IF NOT EXISTS entity_domain_links (
    entity_id TEXT NOT NULL,
    domain_id TEXT NOT NULL,
    relationship_type TEXT NOT NULL CHECK(relationship_type IN (
      'belongs_to','participates_in','governed_by','appears_in','unlocks','affects','rewards_from','references'
    )),
    confidence REAL CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1),
    evidence_id TEXT,
    source_id TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    PRIMARY KEY(entity_id, domain_id, relationship_type),
    FOREIGN KEY(entity_id) REFERENCES entities(entity_id),
    FOREIGN KEY(domain_id) REFERENCES game_domains(domain_id),
    FOREIGN KEY(evidence_id) REFERENCES evidence_snapshots(evidence_id),
    FOREIGN KEY(source_id) REFERENCES sources(source_id)
);

CREATE INDEX IF NOT EXISTS idx_entity_domain_links_domain
    ON entity_domain_links(domain_id, relationship_type, entity_id);

CREATE TABLE IF NOT EXISTS fact_domain_links (
    fact_id TEXT NOT NULL,
    fact_version INTEGER NOT NULL,
    domain_id TEXT NOT NULL,
    scope_role TEXT NOT NULL DEFAULT 'primary'
      CHECK(scope_role IN ('primary','secondary','context_only')),
    classification_method TEXT NOT NULL DEFAULT 'manual'
      CHECK(classification_method IN ('manual','source_section','reviewed_rule','imported_metadata','heuristic')),
    review_status TEXT NOT NULL DEFAULT 'unreviewed'
      CHECK(review_status IN ('unreviewed','reviewed','disputed','rejected')),
    confidence REAL CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1),
    notes TEXT NOT NULL DEFAULT '',
    assigned_at TEXT NOT NULL,
    PRIMARY KEY(fact_id, fact_version, domain_id, scope_role),
    FOREIGN KEY(fact_id, fact_version) REFERENCES facts(fact_id, version),
    FOREIGN KEY(domain_id) REFERENCES game_domains(domain_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_fact_domain_one_primary
    ON fact_domain_links(fact_id, fact_version)
    WHERE scope_role='primary';

CREATE INDEX IF NOT EXISTS idx_fact_domain_lookup
    ON fact_domain_links(domain_id, review_status, fact_id, fact_version);

CREATE TABLE IF NOT EXISTS relation_domain_links (
    relation_id TEXT NOT NULL,
    relation_version INTEGER NOT NULL,
    domain_id TEXT NOT NULL,
    scope_role TEXT NOT NULL DEFAULT 'primary'
      CHECK(scope_role IN ('primary','secondary','context_only')),
    classification_method TEXT NOT NULL DEFAULT 'manual'
      CHECK(classification_method IN ('manual','source_section','reviewed_rule','imported_metadata','heuristic')),
    review_status TEXT NOT NULL DEFAULT 'unreviewed'
      CHECK(review_status IN ('unreviewed','reviewed','disputed','rejected')),
    confidence REAL CHECK(confidence IS NULL OR confidence BETWEEN 0 AND 1),
    notes TEXT NOT NULL DEFAULT '',
    assigned_at TEXT NOT NULL,
    PRIMARY KEY(relation_id, relation_version, domain_id, scope_role),
    FOREIGN KEY(relation_id, relation_version) REFERENCES relations(relation_id, version),
    FOREIGN KEY(domain_id) REFERENCES game_domains(domain_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_relation_domain_one_primary
    ON relation_domain_links(relation_id, relation_version)
    WHERE scope_role='primary';

CREATE INDEX IF NOT EXISTS idx_relation_domain_lookup
    ON relation_domain_links(domain_id, review_status, relation_id, relation_version);

CREATE TABLE IF NOT EXISTS evidence_domain_links (
    evidence_id TEXT NOT NULL,
    domain_id TEXT NOT NULL,
    scope_role TEXT NOT NULL DEFAULT 'supports'
      CHECK(scope_role IN ('primary','supports','contradicts','qualifies','context_only')),
    section_locator TEXT NOT NULL DEFAULT '',
    review_status TEXT NOT NULL DEFAULT 'unreviewed'
      CHECK(review_status IN ('unreviewed','reviewed','disputed','rejected')),
    notes TEXT NOT NULL DEFAULT '',
    assigned_at TEXT NOT NULL,
    PRIMARY KEY(evidence_id, domain_id, scope_role, section_locator),
    FOREIGN KEY(evidence_id) REFERENCES evidence_snapshots(evidence_id),
    FOREIGN KEY(domain_id) REFERENCES game_domains(domain_id)
);

CREATE INDEX IF NOT EXISTS idx_evidence_domain_lookup
    ON evidence_domain_links(domain_id, review_status, evidence_id);

-- Canonical domain tree. Parent rows are inserted before their children.
INSERT OR IGNORE INTO game_domains
(domain_id,parent_domain_id,domain_type,canonical_name,description,created_at,updated_at)
VALUES
('game_systems',NULL,'root','Game Systems','Корневой реестр игровых систем. Сам по себе не используется как точный поисковый домен.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_system','game_systems','category','Warden System','Смотрители: персонажи, ростер, атрибуты и развитие.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('guild_system','game_systems','category','Guild System','Гильдия как организация, участники, роли и экономика.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('competitive_modes','game_systems','category','Competitive Modes','Соревновательные режимы и PvP.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('family_system','game_systems','category','Family System','Партнёры, семейное развитие, наследники и брак.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_roster','warden_system','subsystem','Warden Roster','Состав Смотрителей и назначение персонажей в команды.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_talents','warden_system','subsystem','Warden Talents','Таланты, звёзды и развитие Смотрителей.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_attributes','warden_system','subsystem','Warden Attributes','Атрибуты и боевые показатели Смотрителей.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('guild_management','guild_system','subsystem','Guild Management','Управление гильдией, участники и полномочия.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('rite_of_war','guild_system','mode','Rite of War','Война гильдий: карта, команды, объекты и роли участников.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('guild_economy','guild_system','subsystem','Guild Economy','Взносы, пожертвования, гильдейские ресурсы и очки.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('arena','competitive_modes','mode','Arena','Арена: PvP-вызовы, навыки, баффы и флаги.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('league','competitive_modes','mode','Warden League','Лига Смотрителей: атрибутные категории, заявки и награды.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('fishing','game_systems','mode','Fishing','Рыбалка / Dark Lake Temple: мини-игра, улов и награды.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('bloodtide','game_systems','mode','Bloodtide','Кровавый прилив: удары по монстрам, попытки и награды.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('underworld','game_systems','mode','Underworld','Нижний мир: области, узлы, вылазки и награды.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('exploration','game_systems','mode','Exploration','Исследование: главы, этапы, прогресс и боссы.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('masquerade','game_systems','mode','Masquerade','Маскарад: карта, визиты, Luck, Stamina и встречи.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('conclave','game_systems','mode','Conclave','Конклав: советы, ветви, печати и развитие.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('courtyard','game_systems','mode','Courtyard','Сад / Двор: сооружения, сокровища и развитие.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('familiars','game_systems','mode','Familiars','Фамильяры: яйца, гнёзда, разведение, мутации и связи.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('events_rankings','game_systems','category','Events and Rankings','События, рейтинги, прогнозы и подготовка ресурсов.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('resources_economy','game_systems','category','Resource Economy','Экономика ресурсов, стоимость, источники и ограничения.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('heirs','family_system','subsystem','Heirs','Наследники: зачатие, ясли, школа, рост и таланты.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('marriage','family_system','subsystem','Marriage','Брак, предложения, кольца и межсерверные браки.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('lover_relationships','family_system','subsystem','Lover Relationships','Близость, Влечение, Доверие и взаимодействия с партнёрами.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('lover_lodge','family_system','feature','Lover Lodge','Домик возлюбленных и связанные награды.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('treasury_museum','game_systems','mode','Treasury and Museum','Казначейство и Музей: печати, экспонаты, наборы и испытания.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('sinistria','game_systems','category','Sinistria','Системы и временные активности Синистрии.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('wild_hunt','game_systems','mode','Wild Hunt','Дикая охота: монстры, вдохновение и связанные механики.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('catacombs','game_systems','mode','Catacombs','Катакомбы: построения, охота за призраками и награды.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('ghost_hunting','game_systems','mode','Ghost Hunting','Охота на призраков: отдельная активность и прогресс.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now'));

INSERT OR IGNORE INTO game_domain_aliases
(domain_id,alias_text,normalized_alias,language,alias_type,confidence,notes,created_at)
VALUES
('rite_of_war','Война гильдий','война гильдий','ru','localized',1.0,'Основное русское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('rite_of_war','Rite of War','rite of war','en','canonical',1.0,'Официальное/каноническое название режима.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('rite_of_war','RoW','row','en','abbreviation',0.95,'Сокращение режима.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('rite_of_war','ГВГ','гвг','ru','abbreviation',0.9,'Игровое сокращение; требует контекста гильдии.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('fishing','Рыбалка','рыбалка','ru','localized',1.0,'Основное русское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('fishing','Fishing','fishing','en','canonical',1.0,'Английское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('fishing','Dark Lake Temple','dark lake temple','en','community_name',0.95,'Контекстное название системы.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('bloodtide','Кровавый прилив','кровавый прилив','ru','localized',1.0,'Основное русское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('bloodtide','Bloodtide','bloodtide','en','canonical',1.0,'Английское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('league','Лига Смотрителей','лига смотрителей','ru','localized',1.0,'Основное русское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('league','Warden League','warden league','en','canonical',1.0,'Английское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('arena','Арена','арена','ru','localized',1.0,'Основное русское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('arena','Arena','arena','en','canonical',1.0,'Английское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('underworld','Нижний мир','нижний мир','ru','localized',1.0,'Основное русское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('underworld','Underworld','underworld','en','canonical',1.0,'Английское название.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('heirs','Наследники','наследники','ru','localized',1.0,'Подсистема семейного домена.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('marriage','Брак','брак','ru','localized',1.0,'Подсистема семейного домена.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('familiars','Фамильяры','фамильяры','ru','localized',1.0,'Отдельная игровая система.',strftime('%Y-%m-%dT%H:%M:%fZ','now'));

