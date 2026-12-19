-- Version 6: keep Warden Power, account Dominance and the four attributes separate.
-- Additive taxonomy only. Existing facts/evidence/domain links are not rewritten.

INSERT OR IGNORE INTO game_domains
(domain_id,parent_domain_id,domain_type,canonical_name,description,created_at,updated_at)
VALUES
('account_progression','game_systems','category','Account Progression',
 'Развитие профиля Лорда: агрегированные показатели, уровень и долгосрочный прогресс.',
 strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('account_dominance','account_progression','subsystem','Account Dominance',
 'Господство профиля/Лорда. Это агрегированный показатель развития, а не синоним Боевой мощи отдельного Смотрителя.',
 strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_power','warden_system','subsystem','Warden Power',
 'Боевая мощь отдельного Смотрителя. Не путать с атрибутом Сила (Strength) или Господством профиля (Dominance).',
 strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now'));

UPDATE game_domains
SET description='Четыре базовых атрибута Смотрителей: Strength, Allure, Intellect и Spirit. Не включает отдельную метрику Warden Power и агрегированное Account Dominance.',
    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
WHERE domain_id='warden_attributes';

INSERT OR IGNORE INTO game_domain_aliases
(domain_id,alias_text,normalized_alias,language,alias_type,confidence,notes,created_at)
VALUES
('account_progression','Развитие аккаунта','развитие аккаунта','ru','localized',1.0,
 'Родительская категория показателей развития профиля.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('account_progression','Account Progression','account progression','en','canonical',1.0,
 'Parent category for profile-level progression metrics.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('account_dominance','Господство','господство','ru','localized',1.0,
 'Профильный показатель Dominance.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('account_dominance','Показатель господства','показатель господства','ru','localized',1.0,
 'Полное русское наименование метрики.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('account_dominance','Dominance','dominance','en','canonical',1.0,
 'Не является синонимом Warden Power.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_power','Боевая мощь','боевая мощь','ru','localized',1.0,
 'Метрика Power отдельного Смотрителя.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_power','Боевая мощь Смотрителя','боевая мощь смотрителя','ru','localized',1.0,
 'Полное русское наименование метрики.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_power','Warden Power','warden power','en','canonical',1.0,
 'Отдельная метрика Смотрителя; не синоним Strength.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_power','Power','power','en','localized',0.85,
 'Короткий alias неоднозначен без игрового контекста; классификатор использует его только как слабый сигнал.',strftime('%Y-%m-%dT%H:%M:%fZ','now'));
