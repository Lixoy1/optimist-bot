# NOCTURNE game data

Full static catalogue snapshots are bundled in this folder:
- wardens.json — 68 Wardens, talents, partners and portrait paths.
- lovers.json — 45 Partners, bonds, linked Wardens and portrait paths.
- items.json — 237 item definitions and icon paths.
- warden_promotes.json — promotion thresholds and costs.
- conclave_levels.json and courtyard_levels.json — level tables.
- lover_presence_levels.json — partner presence progression curves.
- names_ru.json and names_en.json — localizations.
- limits.json — archived game limits.
- blood_costs.json — separate exact HAR observations and historical workbook estimates.
- sources.json — curated sources with type and confidence.

The import revision and image counts are in catalogue_manifest.json. These are historical
snapshots, not live API responses. Keep the provenance fields intact when updating any data.

Optional overrides:
- Put a newer JSON file with the same filename in this folder.
- The plain JSON override takes precedence over the compact fallback in archive/.

Guides:
- Place Markdown or TXT summaries under guides/.
- Include the source URL, source type, confidence label, checked date and game version (or
  explicitly state that the version is unknown).
- Keep official material, community wiki and third-party editorial content distinct.
