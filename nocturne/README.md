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

- /warden Lorenzo — character card with the original portrait.
- /lover Michael female — partner card; choose male/female portrait.
- /item 4176 — game item card with icon.
- /bag — browse the archived inventory catalogue; /bag books and /bag scrolls filter books and talent materials.
- /nocturne on — opt a group into contextual companion mode (group administrator only).
- /nocturne mode quiet|companion|active — choose how often NOCTURNE joins group conversations.
- /nocturne status / /nocturne clear / /nocturne off — inspect, erase or disable group context.
- /calc guild days=3 4005=1 4002=2 4821=5 — Guild EXP.
- /calc intimacy 4211=5 4230=2 — intimacy range.
- /calc attraction 4221=5 4235=1 — attraction range.
- /calc blood level=350 — exact HAR observation or historical estimate, clearly labelled.
- /calc talent warden=10010 cap=40 exp=20000 — bounded talent EXP points.
- /guide inspiration — full-text local guide search.
- Automatic live web discovery for game comparisons, current rankings/events and topics missing locally (optional Tavily key).
- /webstatus — live-search configuration, provider state and cache.
- /websearch query — admin-only manual search; new extracts enter the review queue.
- /sources — curated source links and locally indexed material.
- /profile — inspect optional facts you have told NOCTURNE in private chat.
- /setprofile — manually record a few facts such as server, level, focus or current blood; entirely optional.
- /remember / /memory / /save id / /discard id / /forget id — optional private notes you control.
- /status — provider, catalogue, calculator and image-cache health.
- /groupstatus — check Telegram Privacy Mode prerequisites and forum-topic access.
- /myid — show your Telegram numeric ID for administrator setup.
- /sync — manually check enabled sources (administrator).
- /review [id] — inspect pending guide updates and their diff (administrator).
- /approve id / /reject id — review a guide candidate (administrator).
- /updates — latest approved knowledge versions.

No player export, account dump or JSON file is required. Ask questions normally, use the calculators
with values from the game screen, or send a screenshot. Personal facts are optional and only improve
answers when the question actually depends on them.

The same archive facts and known costs are injected into normal dialogue when an entity or
specific level is detected. For groups, add NOCTURNE as an administrator with no moderation
rights, then have a group administrator run `/nocturne on`. Telegram delivers all new group
messages to bot administrators; NOCTURNE stores only the groups that explicitly opted in,
and keeps each forum topic separate. Its default `companion` mode joins open questions,
game discussions and clear human moments without replying to every line. Use
`/nocturne mode quiet|companion|active` to change this, `/nocturne clear` to erase a group's
history, or `/nocturne off` to stop listening and delete that group's stored transcript.
Tell participants what is enabled before opting in. The private Polina chronicle and private
player notes are never injected into group replies.

The archived bag catalogue contains 237 item records, including 39 books and 13 talent materials.
Use `/bag books` or `/bag scrolls` to browse names and IDs, then `/item ID` to retrieve
the individual card and its cached icon. Item catalogue records do not represent a player's
actual inventory or item quantities. Inventory screenshots can be cross-checked against the
localized book/talent reference list; uncertain icons and quantities must remain unconfirmed.

## Automatic guide updates

NOCTURNE polls only the explicitly enabled HTTPS sources in data/sources.json. It checks
robots.txt, uses ETag/Last-Modified and SHA-256, applies per-source intervals, and stages
changed pages for administrator review. Approved versions enter the FTS5 knowledge index;
older versions remain in a version history. No AI tokens are spent during ordinary polling.
See docs/GUIDE_SYNC.md. Configure NOCTURNE_ADMIN_USER_IDS after running /myid.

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
