-- Version 7: split aggregate Dominance into Warden and Intimacy components.
-- The old community reference describes both components under total/profile Dominance.
-- Additive taxonomy only: no package fact, evidence snapshot or domain link is rewritten.

UPDATE game_domains
SET domain_type='category',
    canonical_name='Account Dominance',
    description='Общий/профильный показатель Dominance, который в исторических community-материалах описан как агрегат нескольких компонентов. Не путать с Warden Power; не приписывать конкретную формулу без актуального подтверждения.',
    updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
WHERE domain_id='account_dominance';

INSERT OR IGNORE INTO game_domains
(domain_id,parent_domain_id,domain_type,canonical_name,description,created_at,updated_at)
VALUES
('warden_dominance','account_dominance','subsystem','Warden Dominance',
 'Компонент Dominance, относящийся к развитию Смотрителей. В старом стороннем руководстве перечислены уровни, таланты, книги, ауры, Scarlet Bond, дерево навыков и облики; состав и вклад требуют проверки по текущей версии.',
 strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('intimacy_dominance','account_dominance','subsystem','Intimacy Dominance',
 'Компонент Dominance, связанный в старом стороннем руководстве с воспитанием и браком Наследников. Точные правила и формула требуют проверки по текущей версии.',
 strftime('%Y-%m-%dT%H:%M:%fZ','now'),strftime('%Y-%m-%dT%H:%M:%fZ','now'));

-- Generic "Dominance" cannot be safely assigned to one component.
UPDATE game_domain_aliases
SET resolution_status='unresolved',
    notes='Неоднозначный общий термин. Может обозначать Warden Dominance, Intimacy Dominance или общий показатель профиля; уточнять по контексту.'
WHERE domain_id='account_dominance'
  AND normalized_alias IN ('dominance','господство');

UPDATE game_domain_aliases
SET resolution_status='unresolved',
    notes='Неоднозначное короткое название; уточнять компонент Dominance по контексту.'
WHERE domain_id='account_dominance'
  AND normalized_alias='показатель господства';

INSERT OR IGNORE INTO game_domain_aliases
(domain_id,alias_text,normalized_alias,language,alias_type,confidence,notes,created_at)
VALUES
('account_dominance','Profile Dominance','profile dominance','en','canonical',1.0,
 'Explicit aggregate/profile context.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('account_dominance','Total Dominance','total dominance','en','localized',1.0,
 'Explicit total/aggregate context; not a component.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('account_dominance','Общее Господство','общее господство','ru','localized',1.0,
 'Explicit aggregate/profile context.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('account_dominance','Господство профиля','господство профиля','ru','localized',1.0,
 'Explicit profile context.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_dominance','Warden Dominance','warden dominance','en','canonical',1.0,
 'Exact component name in historical community guide.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_dominance','Individual Warden Dominance','individual warden dominance','en','localized',1.0,
 'Exact per-Warden component context.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('warden_dominance','Господство Смотрителя','господство смотрителя','ru','localized',1.0,
 'Exact per-Warden component context.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('intimacy_dominance','Intimacy Dominance','intimacy dominance','en','canonical',1.0,
 'Exact component name in historical community guide.',strftime('%Y-%m-%dT%H:%M:%fZ','now')),
('intimacy_dominance','Господство близости','господство близости','ru','localized',1.0,
 'Exact Intimacy component context.',strftime('%Y-%m-%dT%H:%M:%fZ','now'));
