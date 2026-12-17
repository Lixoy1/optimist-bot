# NOCTURNE Knowledge Base snapshot

Snapshot: 2026-12-17.

Machine-readable registries:
- sources.json (122)
- entities.json (405)
- facts.json (699)
- relations.json (106)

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
