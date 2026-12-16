# NOCTURNE Core v2 integration contract

## Current rollout boundary

This change is additive and is based on the `deploy/nocturne-web-discovery` line. It does not merge PR #16/#17, deploy a service, change environment variables, or run the catalogue importer automatically.

## Runtime bridge

The existing bot keeps its `SQLiteStore`, FTS guide index, entity catalogue, deterministic calculators, discovery/review workflow, profiles and private player memories. When `NOCTURNE_CORE_V2_ENABLED=true`, startup applies the versioned Core v2 schema on the existing SQLite connection and attaches a read-only `CoreKnowledgeAdapter`. The adapter adds structured archive facts to the current dialogue context when a known entity alias is present. It never reads player profile or private memory tables.

Default: `NOCTURNE_CORE_V2_ENABLED=false`.

## Data onboarding

The explicit command `python -m nocturne.core_v2 --database <db> import-dampir` reads the existing `nocturne/data` catalogue files. It does not copy or rewrite those files. The manifest pins a static community repository snapshot and explicitly states it is not a live game API.

Every imported Warden, Lover, talent, aura, Scarlet Bond, Presence, skin, item and progression row is stored with `archive_record`. Asset records preserve the existing paths and ownership. Pixel-level visual review is not claimed.

## Database safety

- Schema is tracked by a migration version and SHA-256 checksum.
- A first migration against an existing DB creates a consistent SQLite backup using SQLite's online backup API.
- An existing backup destination is never overwritten.
- Legacy tables, including `knowledge_candidates`, `knowledge_documents` and `knowledge_fts`, are not dropped, renamed or repurposed.
- Core review records use `knowledge_candidates_v2`.
- Migration and import are independently repeatable. Re-importing unchanged records does not create new entity/fact/relation versions.

## Verification included

`tests/test_nocturne_core_v2.py` exercises legacy-table preservation, backup creation, idempotent schema install, archive-only import, localized alias retrieval, and read-only adapter behavior. The existing NOCTURNE test workflow also compiles all modules and runs the existing test suite.
