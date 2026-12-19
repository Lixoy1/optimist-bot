# NOCTURNE Knowledge Base snapshot

Snapshot: 2026-12-19 (base Wiki snapshot 2026-12-17 plus Family/Heir, Warden roster, daily activities, guild modes, player-focused ranking preparation, and the complete 47-chapter encyclopedia plus Codex PC research supplement.

Machine-readable registries:
- sources.json (142)
- entities.json (496)
- facts.json (860)
- relations.json (122)

Bundled Russian guides: 30. The 47-chapter NOCTURNE Encyclopedia v1.0 is indexed as six Markdown volumes in `nocturne/guides/community/ru_27–ru_32`. Chapter synopsis records provide Wiki-fact discovery; full chapter text is retrieved through the guide index. The synopsis records are editorial/community navigation aids, not primary evidence.

The encyclopedia includes game systems, Wardens, Lovers, Heirs and marriage, resources, F2P/VIP economy, events and rankings, Guild and Rite of War, strategy templates, source methodology, screenshot evidence protocol, and answer/uncertainty rules. Original inline citations and source-status caveats are retained. Historical source S17 for Nightwings Race is registered separately as an old community guide; its timings and values are not current-game confirmation.

The ranking-preparation guide is community strategy, not an official event calendar. Archived forecasts are historical observations; they do not prove a fixed rotation or today's active events.

This folder is the versioned source package, not the live runtime database. It imports into the existing Core v2 schema only.

## Read-only validation

```bash
python -m nocturne.core_v2.knowledge_package --package ./nocturne/data/knowledge_base --database ./nocturne/data/nocturne.sqlite3
```

## Explicit import

```bash
python -m nocturne.core_v2.knowledge_package --package ./nocturne/data/knowledge_base --database ./nocturne/data/nocturne.sqlite3 --apply
```

The first command is dry-run. Apply writes only to an already-installed Core v2 schema. It does not create a second database or run migrations automatically.

The importer preserves status, confidence and source provenance. URLs are not marked verified by import. Unresolved facts and relations go to `knowledge_candidates_v2`. Formula execution remains disabled.

The public repository deliberately excludes the private Polina chronicle and personal access identifiers.

Validation note (2026-12-19): the 47 chapter entities/facts are navigation records, not 47 newly verified atomic game rules. Full text remains in the six guide volumes; individual claims retain their original source IDs and trust status. Package counts are checked by `test_nocturne_knowledge_package.py`.


Codex PC research supplement: `nocturne/guides/community/ru_33_codex_pc_research_supplement.md` adds Warden–Partner links, William/Gilgamesh profile facts, community Familiar Evolution observations and the separate Underworld player report. Community material remains usable for practical recommendations without promotion to official status.
