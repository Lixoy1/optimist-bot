# NOCTURNE Knowledge Base snapshot

Snapshot: **2026-12-19**.

## Machine-readable package

- `sources.json`: **151** source records.
- `source_registry.json`: **180** registry records, representing **177** canonical source groups after alias/URL reconciliation.
- `entities.json`: **510** entities.
- `facts.json`: **905** structured facts.
- `relations.json`: **132** graph relations.
- Bundled Russian guides: **30**, including the Codex PC research supplement.

The package keeps official release-history facts separate from community Wiki, player guides, guild-leader strategies, video research and player observations. Community material is valid practical game knowledge and should be used confidently for mechanics, builds, resource priorities and strategy. It is not silently relabelled as developer documentation. Where sources conflict, retain the competing claims and their scope rather than flattening them into one unsupported rule.

## Russian encyclopedia and guide corpus

The NOCTURNE Encyclopedia v1.0 contains **47 chapters** indexed across six Markdown volumes in `nocturne/guides/community/ru_27–ru_32`. Chapter facts/entities are navigation aids; detailed claims remain in the original chapters with their own source attribution and trust level.

The corpus also contains dedicated guides for:
- Family, Partners, Heirs, School, marriage and rings.
- Wardens, individual profiles, talents, Inspiration/Auras and roster building.
- Resources, Blood/Nectar/Bats, Prestige, Power and Dominance.
- Conclave, Arena, Warden League, Underworld, Bloodtide and Rite of War.
- Fishing, Masquerade, Exploration, daily activities, events and rankings.
- Familiar systems, evolution, breeding, mutation and Bonds.
- Russian player slang, guild chat language and practical player workflows.
- Ranking forecasts and resource banking, kept distinct from a live event calendar.

## Runtime retrieval and graph behavior

The normal answer path retrieves Russian/English guide passages and structured facts together. The local ontology graph is also searched for explicitly resolved relations around entities named in the current query. Only relations with resolved endpoints and `import_state=resolved` are exposed to the player-facing expert context; review candidates remain quarantined. When Core v2 is enabled, its evidence remains an additional read-only source and is deduplicated against the static graph by relation ID.

Russian localization is primary in player-facing terminology; the English game label is shown in parentheses on first mention where useful. Distinguish similar but non-equivalent stats such as Strength, Warden Power and Dominance, and keep mechanics from Arena, Rite of War, Bloodtide, Fishing and Underworld in their own domains.

## Validation and import

Validate the package without writing to a database:

```bash
python -m nocturne.core_v2.knowledge_package --package ./nocturne/data/knowledge_base --database ./nocturne/data/nocturne.sqlite3
```

Explicit import, only after a verified backup and an intentional database change:

```bash
python -m nocturne.core_v2.knowledge_package --package ./nocturne/data/knowledge_base --database ./nocturne/data/nocturne.sqlite3 --apply
```

The first command is a dry-run. Import writes only to an already-installed Core v2 schema and does not run migrations automatically. The importer preserves source provenance and status, leaves URLs unverified, and quarantines unresolved facts/relations. Formula execution remains disabled unless separately reviewed and enabled.

The repository deliberately excludes the private Polina chronicle and personal access identifiers. No production database import or VPS deployment is part of this package update.


## Дополнительная практическая библиотека

В `nocturne/data/guides/` лежит отдельный автоматически индексируемый корпус. Он включает 13 дополнительных руководств по интерфейсу, ежедневным задачам и Reset, событийным спискам, «Паутине теней», «Ночным крыльям», Проклятым руинам, Исследованию, Синистрии и новым системам фамильяров/Зимнего солнцестояния. Также добавлена поисковая Markdown-версия 13 тактических таблиц старой исследовательской ветки и 17 отсутствовавших в основном глоссарии игровых разговорных терминов. Ссылки на источники, оговорки по версиям и статусы гипотез сохранены.

При старте бот отдельно индексирует `data_dir/guides`, шесть томов основной энциклопедии, Wiki synthesis и исследовательский корпус. Поэтому дополнительные файлы доступны обычному поиску гайдов без ручного импорта в SQLite и без второго каталога фактов.

Дополнительно индексируются два узкоспециализированных руководства: сундуки Рыбалки в чате Гильдии и атакующий ростер Арены с типами вызовов/флагами. Основной документ по Family/Heirs дополнен официальной историей версий 1.035 и 1.038.005 по быстрому воспитанию и Синтезу колец.
