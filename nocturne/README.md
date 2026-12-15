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

- /warden Lorenzo — character card with the original portrait.
- /lover Michael female — partner card; choose male/female portrait.
- /item 4176 — game item card with icon.
- /calc guild days=3 4005=1 4002=2 4821=5 — Guild EXP.
- /calc intimacy 4211=5 4230=2 — intimacy range.
- /calc attraction 4221=5 4235=1 — attraction range.
- /calc blood level=350 — exact HAR observation or historical estimate, clearly labelled.
- /calc talent warden=10010 cap=40 exp=20000 — bounded talent EXP points.
- /guide inspiration — full-text local guide search.
- /sources — curated source links and locally indexed material.
- /profile — inspect your private player profile and saved game facts.
- /setprofile — update selected profile fields without replacing other fields.
- /exportprofile — download a safe JSON copy of the game profile; private notes are excluded.
- Send a JSON profile export in private chat to import your roster and resources.
- /status — provider, catalogue, calculator and image-cache health.
- /groupstatus — check Telegram Privacy Mode prerequisites and forum-topic access.
- /myid — show your Telegram numeric ID for administrator setup.
- /sync — manually check enabled sources (administrator).
- /review [id] — inspect pending guide updates and their diff (administrator).
- /approve id / /reject id — review a guide candidate (administrator).
- /updates — latest approved knowledge versions.
- /profile / /setprofile — manage your private game profile.
- /plan — inspect your saved Warden roster against the archive and estimate the next blood transition.
- /remember / /memory / /save id / /discard id / /forget id — opt-in private player memory.

The same archive facts and known costs are injected into normal dialogue when an entity or
specific level is detected. Group replies retain participant labels so the model can tell
who said what. Group history retention is OFF by default; enable
NOCTURNE_LISTEN_GROUP_HISTORY only after informing group members. The bot still replies
when mentioned or when a relevant Easter Egg triggers, without retaining every delivered message.

## Automatic guide updates

NOCTURNE polls only the explicitly enabled HTTPS sources in data/sources.json. It checks
robots.txt, uses ETag/Last-Modified and SHA-256, applies per-source intervals, and stages
changed pages for administrator review. Approved versions enter the FTS5 knowledge index;
older versions remain in a version history. No AI tokens are spent during ordinary polling.
See docs/GUIDE_SYNC.md. Configure NOCTURNE_ADMIN_USER_IDS after running /myid.

## Private player memory

Players can explicitly save personal strategic notes and an editable game profile. Clear game
facts in private dialogue can be suggested for memory, but are never saved without `/save ID`.
Use `/discard ID`, `/memory` and `/forget ID` to control these records. Memory is only available
in private bot chats, is isolated by chat/user ID, can be listed and deleted, and is never
injected into group replies. See docs/PLAYER_MEMORY.md.

## Personal player plan

The private `/plan` command compares an imported Warden roster with the archived character
catalogue, totals the catalogue's available talent-star sets by attribute, and checks the next
blood transition when a saved level and blood reserve are present. It labels exact HAR
observations separately from historical workbook estimates. Catalogue talent stars are
potential entries in the archive, not the player's current invested levels or a universal
power ranking. See `player_advisor.py`.

## Character Easter egg

NOCTURNE has a persistent, context-sensitive POLINA memory. It reacts to names, selected
phrases inspired by the user's original song motifs, dreams, emerald eyes, Omут / depth,
playful flirtation, and mentions of its creator Vasiliy / Optimist. It paraphrases a cue
inside a real answer rather than appending a canned line. Per-user cooldowns and serious-topic
suppression keep it from spamming the group. The complete lore and trigger map are in
docs/POLINA_LEGEND.md.

## Data correctness and safe operation

Local JSON is an archived snapshot, not a live game API. The catalogue manifest pins the
source revision. Portraits are fetched lazily from that pinned revision and cached as JPEG.
Every card warns that the live balance may differ.

Source types are explicitly separated: developer, official store, third-party editorial,
community wiki and local archive. Community strategies are never promoted to confirmed
mechanics without in-game corroboration.

The bot is read-only. No official game read API has been confirmed.
For Telegram group/forum setup, see docs/TELEGRAM_GROUPS_AND_TOPICS.md. With group-history listening enabled, new delivered messages are saved separately per topic (up to 500 per topic); tell group members before enabling this mode. It never asks for game
passwords, cookies or social-login tokens and does not automate gameplay. Player profiles
are entered manually or from player-supplied screenshots/local exports.

## Next implementation milestones

1. Finish porting the remaining calculator and optimizer functions into deterministic Python modules.
2. Add player-supplied JSON profile import/export and manual account editing.
3. Add structured screenshot parsing for player-provided account screens.
4. Expand event and guide refresh while preserving source confidence labels.
5. Deploy a separate NOCTURNE runtime and test it in a dedicated Telegram group before broad rollout.
