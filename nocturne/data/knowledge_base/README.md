# NOCTURNE Knowledge Base snapshot

Snapshot: 2026-12-18 (base Wiki snapshot 2026-12-17 plus Family/Heir, Warden roster, daily activities, guild modes, and player-focused ranking preparation).

Machine-readable registries:
- sources.json (137)
- entities.json (448)
- facts.json (799)
- relations.json (114)

Bundled Russian guides: 26. Recent additions cover detailed Fishing rewards and shared chat chests, Russian player slang and Guild shorthand, plus an Arena attack-roster guide. Other guides cover Family/Heirs, Warden selection and profiles, daily activities, guild modes, Dominance sprint strategy, official version history 1.046–1.053, resource economy/Prestige/Power, and Warden potential/multi-mode roster.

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
