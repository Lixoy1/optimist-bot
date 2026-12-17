# NOCTURNE Core v2 integration contract

## Release scope

This consolidated release line is built on `deploy/nocturne-launch` and includes the hybrid guide retrieval, live web-discovery pipeline, Core v2 storage/events, curated knowledge package, and the live conversational expert response route.

The Core v2 layer is additive. It does not replace the existing `SQLiteStore`, FTS guide index, entity catalogue, deterministic calculators, guide review workflow, player profiles, or private player memories.

## Runtime bridge

When `NOCTURNE_CORE_V2_ENABLED=true`, startup applies the versioned Core v2 schema to the existing SQLite connection and attaches a read-only `CoreKnowledgeAdapter`. The adapter adds structured evidence to the current dialogue context when a known entity alias is present. It does not read player-profile or private-memory tables.

Default: `NOCTURNE_CORE_V2_ENABLED=false`.

The expert response validator is a separate layer. It can validate answers based on legacy catalogue/guides/calculations while Core v2 remains disabled.

## Data onboarding

Run against the same SQLite database configured through `NOCTURNE_DATABASE_PATH`:

```bash
DB=./nocturne/data/nocturne.sqlite3

python -m nocturne.core_v2 --database "$DB" migrate
python -m nocturne.core_v2 --database "$DB" import-dampir
python -m nocturne.core_v2 --database "$DB" import-events --input ./nocturne/data/events.json
python -m nocturne.core_v2 --database "$DB" verify
```

The curated knowledge-package importer is separate and requires an existing Core v2 schema. It validates without writing by default. Add `--apply` only after reviewing the report:

```bash
python -m nocturne.core_v2.knowledge_package \
  --package ./nocturne/data/knowledge_base \
  --database "$DB"

python -m nocturne.core_v2.knowledge_package \
  --package ./nocturne/data/knowledge_base \
  --database "$DB" --apply
```

The static Dampir catalogue is stored as `archive_record`; it is not a live API or official statement of current game mechanics. Event observations preserve their own evidence/status. A `user_report` or `community_forecast` is never silently upgraded to an official announcement.

## Database safety

- Migrations are numbered and SHA-256 checksum-pinned.
- A first migration against an existing database creates a consistent SQLite backup with SQLite's online backup API.
- An existing backup destination is never overwritten.
- Legacy tables, including `knowledge_candidates`, `knowledge_documents`, and `knowledge_fts`, are not dropped, renamed, or repurposed.
- Core review records use the separate `knowledge_candidates_v2` queue.
- Migration and import are independently repeatable. Re-importing unchanged records does not create new versions.

## Verification included

The NOCTURNE test workflow covers schema migration, backup preservation, idempotent imports, archival provenance, event observations, evidence retrieval, and read-only adapter behavior. The live expert pipeline also has tests for answer parsing, reference checks, claim-specific numeric grounding, retry, safe fallback, and private-memory gating.

Core v2 remains opt-in. Do not enable it in a live service until the schema and all selected packages have been imported and verified in that service's persistent database.
