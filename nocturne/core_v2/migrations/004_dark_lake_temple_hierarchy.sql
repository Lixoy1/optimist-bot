-- Version 4: distinguish the Dark Lake Temple system from its activities.
-- Migration 003 originally used "Dark Lake Temple" as a Fishing alias.
-- Preserve that historic alias as deprecated, then map the umbrella name to its
-- own category and model Fishing / bulk redeem as separate child features.

INSERT OR IGNORE INTO game_domains
(domain_id,parent_domain_id,domain_type,canonical_name,description,created_at,updated_at)
VALUES
('dark_lake_temple','game_systems','category','Dark Lake Temple','Родительская система Храма Тёмного озера; не является синонимом одной активности.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('dark_lake_bulk_redeem','dark_lake_temple','feature','Dark Lake Temple Bulk Redeem','Массовое получение / обмен наград в системе Храма Тёмного озера.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now'));

UPDATE game_domains
SET parent_domain_id='dark_lake_temple',
    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
WHERE domain_id='fishing';

UPDATE game_domain_aliases
SET resolution_status='deprecated',
    notes='Historical mapping retired in migration 004: Dark Lake Temple is the umbrella system; Fishing is a child activity.'
WHERE domain_id='fishing'
  AND normalized_alias='dark lake temple';

INSERT OR IGNORE INTO game_domain_aliases
(domain_id,alias_text,normalized_alias,language,alias_type,confidence,notes,created_at)
VALUES
('dark_lake_temple','Dark Lake Temple','dark lake temple','en','canonical',1.0,'Umbrella system; Fishing is a child activity.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('dark_lake_temple','Храм Тёмного озера','храм темного озера','ru','localized',1.0,'Общая игровая система, не только Рыбалка.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('dark_lake_bulk_redeem','Dark Lake Temple Bulk Redeem','dark lake temple bulk redeem','en','localized',1.0,'Отдельная функция массового получения наград.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('dark_lake_bulk_redeem','Bulk Redeem','bulk redeem','en','community_name',0.9,'Разрешать по контексту Dark Lake Temple.',strftime('%Y-%m-%dT%H:%M:%fZ','now'));
