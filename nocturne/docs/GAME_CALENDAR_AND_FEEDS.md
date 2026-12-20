# NOCTURNE live event calendar and public feeds

## Data sources

The calendar combines two different kinds of evidence. They must never be merged into one certainty level.

1. **Observed in-game schedule.** Dated event/ranking cards visible in the game client. The initial seed contains four cards from the user's screenshots dated 20 December 2026: Talent Growth, Bat Spending, Night Museum and Abyssal Desire. Their visible start/end windows are stored exactly as observed.
2. **Official announcements.** The allowlisted public Telegram channel `@gov_announcements`. These messages can confirm publisher announcements and dated event windows, but an update preview is not automatically a live event schedule.
3. **Community forecasts and observations.** The allowlisted public Telegram channels `@academyvam` and `@dampirology`. A numbered ranking list is stored in `game_ranking_forecasts` without start/end dates. It is always labeled as a player forecast.
4. **Date-only upcoming event announcements.** A community or official post saying that a quoted event starts "today", "tomorrow" or "the day after tomorrow" is stored as an expected calendar date with no time window. Official announcements and community forecasts remain separately labeled. Multiple announced events from the same channel coexist; a later post updates only the matching event title.
5. **Publisher version history.** The existing `game_app_store` source monitors Apple App Store release notes through the existing GuideSyncEngine (24-hour interval, human review before knowledge-base approval). Release notes help detect new mechanics and updates; they are not used to invent a live event date.

## Collection

The public feed worker fetches only the allowlisted `https://t.me/s/<channel>` preview pages. It does not use a Telegram user session or require NOCTURNE to be an administrator in source channels. Poll interval: 15 minutes. It has its own `NOCTURNE_COMMUNITY_FEEDS_ENABLED` switch and does not depend on the Wiki/App Store guide-sync switch. It processes only the newest 30 visible posts and ignores publications older than 21 days on first discovery.

Post identity is keyed by source ID and Telegram post ID; a content hash detects edits. Unchanged posts are skipped. The database stores the hash and publication metadata, not a mirrored full post. Game-relevant posts are summarized in the existing review queue. Dated calendar records and forecast names are extracted as short metadata.

## Calendar rules

- An exact start/end window is required for a dated calendar item.
- A ranking forecast list without exact dates is stored separately as an ordered next-rotation forecast.
- A quoted upcoming event announced as "today", "tomorrow" or "the day after tomorrow" is stored separately as a date-only expected event. It never receives fabricated opening/closing times.
- Official announcements, community observations and forecasts keep distinct provenance labels.
- Expired timed calendar entries remain in the database for idempotency/history but are omitted from the active calendar view. Date-only event forecasts disappear after their expected date. Ranking rotation forecasts are hidden after 21 days without a newer source publication.
- Start/end alerts are delivered only to chats that enabled game reminders; delivery claims prevent duplicates after restarts.
- Posts with dates only inside an attached image are not OCR-parsed. Such information requires a text caption or direct in-game observation.
- No schedule is extrapolated from an event's previous rotation.

## Internal usage metrics

There is no user-facing `/usage` command. Aggregate counts remain in the local database and are written to server logs under `NOCTURNE_METRICS_SNAPSHOT` every six hours. Individual Telegram IDs and message contents are not logged or stored by the metrics pipeline.
