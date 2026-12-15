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
3. The compact Warden and Partner catalogue is bundled in nocturne/data/archive/ and loads automatically.
   Add optional full JSON overrides in nocturne/data/ (wardens.json, lovers.json, items.json,
   warden_promotes.json, conclave_levels.json, courtyard_levels.json,
   lover_presence_levels.json, names_ru.json).
4. Put original images in nocturne/assets/ using the relative folders from icon_path in the JSON
   (nocturne/assets/wardens/, nocturne/assets/lovers/, nocturne/assets/items/, nocturne/assets/skins/).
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
