-- Version 5: split the legacy combined Events/Rankings category.
-- Keep the old domain row for compatibility and mark it deprecated. No fact
-- assignments are rewritten because legacy package facts are still unclassified.

INSERT OR IGNORE INTO game_domains
(domain_id,parent_domain_id,domain_type,canonical_name,description,created_at,updated_at)
VALUES
('events','game_systems','category','Events','Временные, повторяющиеся и сезонные игровые события и их собственные механики.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('rankings','game_systems','category','Rankings','Личные, гильдейские и межсерверные рейтинги, таблицы лидеров и начисление рейтинговых очков.',strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now'));

UPDATE game_domains
SET status='deprecated',
    description='Legacy combined Events and Rankings domain. Use events or rankings separately.',
    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
WHERE domain_id='events_rankings';

INSERT OR IGNORE INTO game_domain_aliases
(domain_id,alias_text,normalized_alias,language,alias_type,confidence,notes,created_at)
VALUES
('events','Events','events','en','canonical',1.0,'Time-limited and recurring game activities.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('events','События','события','ru','localized',1.0,'Временные и повторяющиеся игровые события.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('events','Ивенты','ивенты','ru','community_name',0.95,'Разговорное название игровых событий.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('rankings','Rankings','rankings','en','canonical',1.0,'Ranking and leaderboard system.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('rankings','Leaderboard','leaderboard','en','localized',0.95,'A ranking/leaderboard system.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('rankings','Рейтинги','рейтинги','ru','localized',1.0,'Личные, гильдейские и межсерверные рейтинги.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('rankings','Таблица лидеров','таблица лидеров','ru','localized',0.95,'Таблица позиций и очков игроков.',strftime('%Y-%m-%dT%H:%M:%fZ','now'));
