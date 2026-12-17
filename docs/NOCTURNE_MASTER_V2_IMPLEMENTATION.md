# NOCTURNE Master v2 — repository integration

This change set is the first implementation slice of the NOCTURNE Master specification.

## Included

- A versioned knowledge snapshot under `nocturne/data/knowledge_base/`: 114 sources, 401 entities, 661 facts and 106 candidate relations.
- An idempotent importer targeting the existing NOCTURNE Core v2 schema.
- A read-only validation/dry-run mode. Writes require an explicit `--apply`.
- Provenance snapshots for sources and entities, evidence pointers for facts/relations, and versioned Core v2 fact/relation writes.
- Unresolved facts and relationships are queued in `knowledge_candidates_v2` rather than forced into the active graph.
- A deterministic L1–L6 response validator reference module with claim-span-specific numeric grounding.
- A fail-closed private-memory gate and config wiring for owner-only private DMs.

## Knowledge import

Run the read-only validation first:

```bash
python -m nocturne.core_v2.knowledge_package \
  --package ./nocturne/data/knowledge_base \
  --database ./nocturne/data/nocturne.sqlite3
```

Only after reviewing the report, import into an existing Core v2 database:

```bash
python -m nocturne.core_v2.knowledge_package \
  --package ./nocturne/data/knowledge_base \
  --database ./nocturne/data/nocturne.sqlite3 \
  --apply
```

The importer refuses to apply if the Core v2 schema is absent. It does not create a second database or run migrations implicitly.

## Private memory safety

The public repository contains no Polina chronicle, personal memory text, or owner Telegram ID.

Private-memory access is disabled unless both environment settings are deliberately configured:

- `NOCTURNE_POLINA_MEMORY_ENABLED=true`
- `NOCTURNE_PRIVATE_MEMORY_OWNER_IDS=<numeric Telegram user ID>`

Even when enabled, the gate allows access only in a private DM from a configured numeric owner ID. Group chats, usernames, mentions and display names never grant access. The personal chronicle itself must be kept in a private, untracked data location and is not included in this commit.

## Explicit non-claims

- The L1–L6 validator is unit-tested but is not yet wired into the live LLM output flow.
- A Judge LLM, Decision Engine and Strategy Engine are not implemented in this slice.
- The 4-registry snapshot is the base knowledge package. The separate event archive remains governed by the existing Core v2 event importer.
- No formulas are activated. Community and hypothesis claims retain their original status.
- No production database was imported or modified. Core v2 remains controlled by its existing feature flag.
