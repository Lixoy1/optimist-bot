# NOCTURNE Master v2 — integrated delivery

## Product intent

NOCTURNE is a living conversational expert and strategist for **«Наследие Вампиров: Новолуние»**, not a searchable encyclopedia. It should answer naturally, understand the current exchange, give a useful verdict, explain the trade-off, and suggest a practical next move. Structured knowledge and validation stay behind the scenes.

## What is assembled in this release line

This release consolidates the work previously split across PRs #16–#19, on top of the existing `deploy/nocturne-launch` line:

- Hybrid retrieval across local guides and game materials, including relevant passages from the middle and end of long documents.
- Live web discovery for game comparisons, current events/rankings, and questions not covered locally. Search results are treated as untrusted evidence and new extracts wait for administrator review.
- Core v2: versioned SQLite schema for sources, entities, facts, evidence, relations, events, observations, calculations, conflicts, and knowledge candidates.
- Event archive with 13 templates. User-reported schedules and historical community forecasts retain their own provenance and are not represented as official announcements.
- Curated knowledge package: 114 sources, 401 entities, 661 facts, and 106 candidate relations. Unresolved facts and relations remain in `knowledge_candidates_v2` rather than being forced into the active graph.
- Live expert response route: substantive game/strategy questions use an internal response envelope; the player sees only NOCTURNE's natural-language answer, never JSON or evidence IDs. Casual dialogue remains on the plain-text route, and image/vision requests remain separate.
- L1–L6 local validation checks claim references, numeric support, evidence statuses, and private-memory permissions. One repair attempt is allowed; an invalid draft is not shown and falls back safely.
- Private-memory access is fail-closed: owner-only numeric Telegram IDs, private DM only, and explicit feature enablement. Group messages, usernames, mentions, and display names do not unlock private memory.

## Runtime boundaries

- Standalone entrypoint: `python nocturne_bot.py`.
- Uses a separate `NOCTURNE_BOT_TOKEN`; it must not share the main Optimist token.
- The current runtime uses Telegram long polling. Host it as an always-on worker with outbound HTTPS access and persistent storage. A serverless-only deployment needs a webhook adapter, which is not part of this release yet.
- Core v2 remains opt-in through `NOCTURNE_CORE_V2_ENABLED=false`. The app does not import the large knowledge package automatically at startup.
- Expert validation is independent of the Core v2 flag and can use existing local guides, catalogue material, and deterministic calculations.

## First-time knowledge activation

Use the same persistent SQLite path for migration, imports, and runtime. First create/confirm the persistent storage location, then run:

```bash
DB=./nocturne/data/nocturne.sqlite3

python -m nocturne.core_v2 --database "$DB" migrate
python -m nocturne.core_v2 --database "$DB" import-dampir
python -m nocturne.core_v2 --database "$DB" import-events --input ./nocturne/data/events.json

# Read-only validation report; no records are written.
python -m nocturne.core_v2.knowledge_package \
  --package ./nocturne/data/knowledge_base \
  --database "$DB"

# Run only after reviewing the report and keeping a backup.
python -m nocturne.core_v2.knowledge_package \
  --package ./nocturne/data/knowledge_base \
  --database "$DB" --apply

python -m nocturne.core_v2 --database "$DB" verify
```

Only after successful verification set `NOCTURNE_CORE_V2_ENABLED=true`. The migration CLI creates a consistent SQLite backup before the first unapplied migration when the database already exists; keep a separate operational backup as well.

## Accuracy and safety limits

- The local catalogue and knowledge package are snapshots, not a live game API. Their records retain archival/community provenance.
- Community forecasts, user reports, hypotheses, and old schedules must not be presented as confirmed current mechanics.
- No official read-only game API is assumed.
- The L1–L6 validator is deterministic, not an independent semantic judge. It does not prove that every non-numeric sentence logically follows from its evidence.
- The StarIMG/DeepSeek vision model is provisional. Image understanding must be tested with a real Telegram screenshot before being advertised as reliable.
- The production database and live Telegram bot are not changed by repository tests or knowledge-package dry-runs.
