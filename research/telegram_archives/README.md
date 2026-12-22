# NOCTURNE archive evidence package

This directory stores reviewed source evidence and provenance metadata, not raw Telegram exports.

- `telegram_archive_manifest.json` records the date ranges, archive sizes, image/OCR coverage and handling limits for the three source exports.
- `academyvam_reviewed_facts.jsonl` contains 48 manually reviewed evidence records with their source references.
- Searchable player-facing explanations are maintained in `nocturne/guides/community/ru_43` through `ru_48` and the existing domain guides.

## Source handling

1. Preserve original source IDs, HTML fragment names, message IDs and publication dates.
2. Keep official announcement relays separate from community guides and individual player observations.
3. Treat historic prices, limits, event schedules and formulas as versioned snapshots.
4. Never infer unseen image/video content. OCR coverage is selective and stated in the manifest.
5. Raw group-chat exports, personal game IDs and unrelated conversation content are not included in this repository.
