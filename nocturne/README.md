# NOCTURNE — Голос Новолуния

Standalone game assistant built on the useful parts of Optimist: conversational context,
a consistent personality, AI provider fallback and a persistent memory layer.

**Character rule:** in spirit, NOCTURNE is still Optimist. The vampire atmosphere is restrained:
mostly normal modern Russian, a little humour, and occasional New Moon flavour.

## AI routing

- **StarIMG gateway** is the primary OpenAI-compatible endpoint (`https://ai.starimg.ru/v1`).
- **DeepSeek V4.1 Flash 1214** (`deepseek-v4.1-flash-1214`) is the default chat model.
- **DeepSeek V4 Pro 0813** (`deepseek-v4-pro-0813`) is used for difficult text-only strategy and optimization questions.
- **DeepSeek V4.1 Flash 1214** is provisionally configured for image input, but Vision support through the reseller gateway must be confirmed with a real request before it is treated as working.
- **OpenRouter** is the first fallback. Configure its text and vision model IDs explicitly from the current model catalogue. Image requests are never silently converted to text-only requests.
- **Groq** remains an optional legacy text-only fallback.

Configuration is documented in `.env.nocturne.example`. Never commit real API keys or Telegram bot tokens.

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

The command menu is intentionally small:

- /start — welcome and main menu.
- /help — short user-facing help.
- /settings — personal delivery preferences: profanity, manner, answer length and humour.
- /reminders — switch game reminders on/off and view their schedule.
- /bag — browse the archived inventory; /bag books and /bag scrolls filter categories.
- /guide topic — search indexed player guides.
- /learn — show community feed connection and pending-review status.

You can also write normally or send a game screenshot. There is no need to use character IDs, calculator syntax or developer commands in ordinary conversations.

### Group use

When added to a group, NOCTURNE introduces itself automatically. Promote it to group administrator with minimal rights, warn participants about contextual processing, then have a group admin run /nocturne on. It does not retain group context until that explicit opt-in. The companion mode is selective and keeps each forum topic separate.

### Administrator tools

Developer and knowledge-review commands remain available by name but are intentionally hidden from the normal command menu: /myid, /sync, /review, /approve ID, /reject ID, /updates, /groupstatus, /status, and /webstatus. Use them only when operating the bot or reviewing its knowledge queue.

### Personal presentation preferences

/settings stores separate preferences for each Telegram user: profanity (off/adaptive/open), tone (calm/classic/banter), answer length (short/normal/detailed) and humour (low/normal/high). These are presentation overlays only. They do not rewrite personality.py, Polina's public canon, the private chronicle or another group member's preferences.

## Automatic guide updates

NOCTURNE polls only the explicitly enabled HTTPS sources in data/sources.json. It checks
robots.txt, uses ETag/Last-Modified and SHA-256, applies per-source intervals, and stages
changed pages for administrator review. Approved versions enter the FTS5 knowledge index;
older versions remain in a version history. No AI tokens are spent during ordinary polling.
See docs/GUIDE_SYNC.md. Configure NOCTURNE_ADMIN_USER_IDS after running /myid.

## Live Telegram community feeds

NOCTURNE can receive future posts from these allowlisted channels when the bot is added as an administrator:
- @academyvam — player guides, answers, event notes and forecasts.
- @dampirology — player guides, game news and ranking/event forecasts.
- @gov_announcements — official community announcements.

Use /learn to see which sources are connected. New and edited posts are filtered for game relevance, summarized in Russian with publication date and source link, then placed in the existing /review queue. Only a human administrator's /approve ID adds a candidate to the searchable guide index. Forecasts remain community forecasts; no live event is inferred from a prediction.

To connect a channel, its owner/admin must add NOCTURNE as a channel administrator with the minimum permissions Telegram requires, without granting post/edit/delete permissions. This is a forward-only feed: it receives new posts after the bot is added. Older posts require a Telegram Desktop export and a separate review/import workflow. Protected posts are summarized rather than mirrored in full. Image-only channel posts are not yet included in this text-first ingestion path.

## Live web discovery

Configure NOCTURNE_TAVILY_API_KEY and NOCTURNE_WEB_SEARCH_ENABLED=true to enable
search during eligible game questions. Search sends only the current game question and,
when needed, a locally resolved character name; it does not send the player's stored
profile or full chat history. Results are immediately available as untrusted evidence
for the current answer, while new short extracts wait in the administrator review queue.
Use /webstatus, /websearch, /review and /approve. Full setup, source grading,
privacy boundaries and limitations are documented in
docs/WEB_DISCOVERY.md.

## Private player memory

Players may optionally record a few manually supplied game facts or strategy notes in private chat. Clear facts can be suggested for memory, but are never saved without `/save ID`. This layer is not an account importer and is not required for normal use. Use `/discard ID`, `/memory` and `/forget ID` to control these records. Personal context is isolated by chat/user ID and is never injected into group replies. See docs/PLAYER_MEMORY.md.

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
passwords, cookies or social-login tokens and does not automate gameplay. Optional personal facts are entered in plain language or with `/setprofile`; there is no file-import workflow.

## Release and launch status

The integrated release now includes the live conversational expert route, Core v2 evidence layer, hybrid guide retrieval, and optional live web discovery. The L1–L6 validator is connected to substantive game answers; casual dialogue stays plain-text. It is a deterministic reference/numeric/status validator, not an independent semantic judge.

NOCTURNE is a standalone long-polling Telegram bot. Use a separate BotFather token and run `python nocturne_bot.py`; do not reuse the Optimist token or change the Optimist service's entrypoint. A persistent volume is required for SQLite memory and cached assets. A serverless-only host needs a webhook adapter, which is not implemented yet.

For exact environment variables, persistent paths, Core v2 import order, host requirements and first-run checks, see [the launch runbook](../docs/NOCTURNE_LAUNCH_RUNBOOK.md).
