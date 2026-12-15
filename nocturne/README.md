# NOCTURNE — Голос Новолуния

Standalone game assistant built on the useful parts of Optimist: conversational context,
a consistent personality, AI provider fallback and a persistent memory layer.

**Character rule:** in spirit, NOCTURNE is still Optimist. The vampire atmosphere is restrained:
mostly normal modern Russian, a little humour, and occasional New Moon flavour.

## AI routing

- **DeepSeek Flash** ("deepseek-flash") is the default model for chat and screenshot analysis.
  The model supports vision and is the lowest-cost production path in the current DeepSeek catalogue.
- **DeepSeek V4-Pro** ("deepseek-v4-pro") is selected for difficult text-only strategy and
  optimization questions. It is not a vision model.
- **Groq GPT-OSS 120B** is the text-only fallback. Image requests never silently drop the image.

Current API details:
https://api-docs.deepseek.com/quick_start/pricing/
https://api-docs.deepseek.com/api/create-chat-completion/
Groq model details: https://console.groq.com/docs/models .

## Run

1. Create a separate bot with BotFather and copy the token.
2. Copy .env.nocturne.example to .env and fill NOCTURNE_BOT_TOKEN plus at least one AI key.
3. Full game snapshots are bundled in nocturne/data/ (68 Wardens, 45 Partners, 237 items,
   promotion tables, Conclave, Courtyard, Presence curves, Russian and English localization).
   Their provenance and import revision are recorded in catalogue_manifest.json. Compact Warden/Partner
   snapshots remain in data/archive/ as a minimal fallback.
4. Original WebP portraits/icons are fetched on demand from the pinned user's source repository
   and converted to cached JPEG files under nocturne/assets/cache/. No bulk image download is needed.
   If that source is unreachable, the bot still returns the text card.
5. Put Markdown/text guides under nocturne/data/guides/.
6. Run python nocturne_bot.py.

Existing project dependencies already include aiogram 3.x, aiohttp and python-dotenv.
No API key or Telegram token is stored in this repository.

## First commands

- /warden Lorenzo — character card from local game data.
- /lover Michael — partner card from local game data.
- /guide inspiration — full-text guide search.
- /sources — indexed source list.
- /profile — player profile placeholder for the account-import phase.
- /status — provider and dataset health.

## Data correctness

Local JSON is treated as an archived snapshot, not automatically as the current live game.
Every player-facing card carries that warning. Guides are indexed with a source label.
Do not promote community advice to a confirmed game mechanic without verification.

## Next implementation milestones

1. Import all archive JSON and matching image files.
2. Add player account import and OCR-assisted screenshot parsing.
3. Port the deterministic calculator engine and cover it with regression tests.
4. Add controlled group participation and event/source refresh.
5. Expand the secret POLINA / green-eyes / Omут character-lore Easter egg.
