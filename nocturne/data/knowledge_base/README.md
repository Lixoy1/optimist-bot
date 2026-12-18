# NOCTURNE Knowledge Base snapshot

Snapshot: 2026-12-18 (base Wiki snapshot 2026-12-17 plus Family/Heir, Warden roster, daily activities and guild-mode expansions).

Machine-readable registries:
- sources.json (136)
- entities.json (441)
- facts.json (777)
- relations.json (106)

Bundled Russian guides: 22 (including Family/Heirs, Warden candidate selection and profiles, daily activities, guild modes, a special Dominance sprint case study, and official version-history changes 1.046–1.053, resource economy/Prestige/Power, and Warden potential and multi-mode roster).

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
