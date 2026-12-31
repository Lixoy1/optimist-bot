"""SQLite persistence for NOCTURNE: chat context, private profiles and guide index."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Any

from .preferences import normalize_user_preferences, validate_user_preference


class SQLiteStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(str(path))
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA foreign_keys=ON")
        self._create_schema()

    def _create_schema(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                thread_id INTEGER NOT NULL DEFAULT 0,
                user_id INTEGER,
                role TEXT NOT NULL CHECK(role IN ('user','assistant','system')),
                author TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_messages_chat_created
                ON messages(chat_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS group_chat_settings (
                chat_id INTEGER PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 0,
                mode TEXT NOT NULL DEFAULT 'companion'
                    CHECK(mode IN ('quiet','companion','active')),
                reactions_enabled INTEGER NOT NULL DEFAULT 1,
                updated_by INTEGER,
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS group_presentation_settings (
                chat_id INTEGER PRIMARY KEY,
                preferences_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS players (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                display_name TEXT NOT NULL DEFAULT '',
                server TEXT,
                region TEXT,
                level INTEGER,
                profile_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL,
                PRIMARY KEY(chat_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS player_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                memory_type TEXT NOT NULL DEFAULT 'note',
                content TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'user_explicit',
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1
            );
            CREATE INDEX IF NOT EXISTS idx_player_memories_user
                ON player_memories(chat_id, user_id, is_active, updated_at DESC);

            CREATE TABLE IF NOT EXISTS pending_player_memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                memory_type TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','accepted','rejected','expired'))
            );
            CREATE INDEX IF NOT EXISTS idx_pending_player_memories_user
                ON pending_player_memories(chat_id,user_id,status,expires_at DESC);

            CREATE TABLE IF NOT EXISTS easter_egg_state (
                chat_id INTEGER PRIMARY KEY,
                state_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS knowledge_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                source TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'guide',
                updated_at REAL NOT NULL,
                UNIQUE(source, title)
            );
            CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
                title, body, source, category,
                tokenize='unicode61 remove_diacritics 2'
            );

            CREATE TABLE IF NOT EXISTS sync_sources (
                source_id TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                etag TEXT,
                last_modified TEXT,
                last_content_hash TEXT,
                last_checked_at REAL,
                last_status TEXT NOT NULL DEFAULT 'never',
                last_error TEXT,
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS knowledge_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id TEXT NOT NULL,
                source_url TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                content_hash TEXT NOT NULL,
                source_type TEXT NOT NULL,
                trust TEXT NOT NULL,
                published_at TEXT,
                fetched_at REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','approved','rejected')),
                reviewed_by INTEGER,
                reviewed_at REAL,
                UNIQUE(source_id, content_hash)
            );
            CREATE INDEX IF NOT EXISTS idx_candidates_status_fetched
                ON knowledge_candidates(status, fetched_at DESC);

            CREATE TABLE IF NOT EXISTS knowledge_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_id TEXT NOT NULL,
                source_url TEXT NOT NULL,
                title TEXT NOT NULL,
                version_number INTEGER NOT NULL,
                content_hash TEXT NOT NULL,
                body TEXT NOT NULL,
                source_type TEXT NOT NULL,
                trust TEXT NOT NULL,
                published_at TEXT,
                fetched_at REAL NOT NULL,
                approved_at REAL NOT NULL,
                approved_by INTEGER,
                UNIQUE(source_id, version_number),
                UNIQUE(source_id, content_hash)
            );
            CREATE INDEX IF NOT EXISTS idx_knowledge_versions_source
                ON knowledge_versions(source_id, version_number DESC);

            CREATE TABLE IF NOT EXISTS reminder_subscriptions (
                chat_id INTEGER PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1,
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS community_broadcast_subscriptions (
                chat_id INTEGER PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS community_broadcast_deliveries (
                chat_id INTEGER NOT NULL,
                broadcast_key TEXT NOT NULL,
                source_id TEXT NOT NULL,
                source_url TEXT NOT NULL DEFAULT '',
                delivered_at REAL NOT NULL,
                PRIMARY KEY(chat_id, broadcast_key)
            );
            CREATE INDEX IF NOT EXISTS idx_community_broadcast_deliveries_time
                ON community_broadcast_deliveries(delivered_at);

            CREATE TABLE IF NOT EXISTS reminder_overrides (
                chat_id INTEGER NOT NULL,
                event_id TEXT NOT NULL,
                event_time TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY(chat_id, event_id)
            );

            CREATE TABLE IF NOT EXISTS reminder_deliveries (
                chat_id INTEGER NOT NULL,
                event_id TEXT NOT NULL,
                scheduled_date TEXT NOT NULL,
                delivered_at REAL NOT NULL,
                PRIMARY KEY(chat_id, event_id, scheduled_date)
            );

            CREATE TABLE IF NOT EXISTS user_preferences (
                user_id INTEGER PRIMARY KEY,
                preferences_json TEXT NOT NULL DEFAULT '{}',
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS community_feed_channels (
                chat_id INTEGER PRIMARY KEY,
                source_id TEXT NOT NULL,
                username TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL DEFAULT '',
                enabled INTEGER NOT NULL DEFAULT 1,
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS usage_entities (
                chat_type TEXT NOT NULL,
                entity_ref TEXT NOT NULL,
                chat_id INTEGER,
                title TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL DEFAULT '',
                first_seen_at REAL NOT NULL,
                last_seen_at REAL NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                is_admin INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(chat_type, entity_ref)
            );
            CREATE INDEX IF NOT EXISTS idx_usage_entities_last_seen
                ON usage_entities(chat_type, last_seen_at DESC);

            CREATE TABLE IF NOT EXISTS user_registry (
                telegram_user_id INTEGER PRIMARY KEY CHECK(telegram_user_id > 0),
                telegram_username TEXT NOT NULL DEFAULT '',
                first_seen_at REAL NOT NULL,
                last_seen_at REAL NOT NULL,
                private_messages INTEGER NOT NULL DEFAULT 0,
                group_interactions INTEGER NOT NULL DEFAULT 0,
                is_test_account INTEGER NOT NULL DEFAULT 0
                    CHECK(is_test_account IN (0,1))
            );
            CREATE INDEX IF NOT EXISTS idx_user_registry_last_seen
                ON user_registry(last_seen_at DESC);

            CREATE TABLE IF NOT EXISTS broadcast_recipients (
                chat_id INTEGER PRIMARY KEY,
                chat_type TEXT NOT NULL CHECK(chat_type IN ('private','group','supergroup')),
                active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
                source TEXT NOT NULL DEFAULT 'interaction',
                title TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL DEFAULT '',
                first_seen_at REAL NOT NULL,
                last_seen_at REAL NOT NULL,
                inactive_reason TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_broadcast_recipients_active
                ON broadcast_recipients(active,chat_type,last_seen_at DESC);
            CREATE TABLE IF NOT EXISTS broadcast_campaigns (
                campaign_key TEXT PRIMARY KEY,
                scheduled_at REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled'
                    CHECK(status IN ('scheduled','running','completed')),
                created_at REAL NOT NULL,
                started_at REAL,
                targets_prepared_at REAL,
                completed_at REAL
            );
            CREATE TABLE IF NOT EXISTS broadcast_deliveries (
                campaign_key TEXT NOT NULL,
                chat_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','photo_sent','complete','failed')),
                attempts INTEGER NOT NULL DEFAULT 0,
                retry_after REAL NOT NULL DEFAULT 0,
                photo_sent_at REAL,
                completed_at REAL,
                updated_at REAL NOT NULL,
                last_error TEXT,
                PRIMARY KEY(campaign_key,chat_id)
            );
            CREATE INDEX IF NOT EXISTS idx_broadcast_deliveries_due
                ON broadcast_deliveries(campaign_key,status,retry_after);
            CREATE TABLE IF NOT EXISTS private_welcome_deliveries (
                user_ref TEXT PRIMARY KEY,
                status TEXT NOT NULL CHECK(status IN ('legacy','pending','sent')),
                updated_at REAL NOT NULL,
                sent_at REAL
            );
            CREATE TABLE IF NOT EXISTS runtime_feature_migrations (
                migration_key TEXT PRIMARY KEY,
                applied_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS usage_daily (
                day TEXT NOT NULL,
                event TEXT NOT NULL,
                chat_type TEXT NOT NULL,
                entity_ref TEXT NOT NULL,
                chat_id INTEGER,
                title TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL DEFAULT '',
                count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(day, event, chat_type, entity_ref)
            );
            CREATE INDEX IF NOT EXISTS idx_usage_daily_day_event
                ON usage_daily(day, event, chat_type);

            CREATE TABLE IF NOT EXISTS game_calendar_items (
                item_key TEXT PRIMARY KEY,
                source_id TEXT NOT NULL,
                source_url TEXT NOT NULL,
                title TEXT NOT NULL,
                item_type TEXT NOT NULL CHECK(item_type IN ('ranking','event')),
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                confidence TEXT NOT NULL CHECK(confidence IN ('confirmed','forecast','community')),
                published_at TEXT,
                active INTEGER NOT NULL DEFAULT 1,
                updated_at REAL NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_game_calendar_active_start
                ON game_calendar_items(active, starts_at);
            CREATE TABLE IF NOT EXISTS community_feed_posts (
                source_id TEXT NOT NULL,
                post_id INTEGER NOT NULL,
                content_hash TEXT NOT NULL,
                published_at TEXT,
                checked_at REAL NOT NULL,
                PRIMARY KEY(source_id, post_id)
            );

            CREATE TABLE IF NOT EXISTS game_ranking_forecasts (
                source_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                title TEXT NOT NULL,
                source_url TEXT NOT NULL DEFAULT '',
                published_at TEXT,
                active INTEGER NOT NULL DEFAULT 1,
                updated_at REAL NOT NULL,
                PRIMARY KEY(source_id, position)
            );
            CREATE INDEX IF NOT EXISTS idx_game_ranking_forecasts_active
                ON game_ranking_forecasts(active, source_id, position);
            CREATE TABLE IF NOT EXISTS game_event_forecasts (
                source_id TEXT NOT NULL,
                title TEXT NOT NULL,
                expected_date TEXT NOT NULL,
                source_url TEXT NOT NULL DEFAULT '',
                published_at TEXT,
                confidence TEXT NOT NULL CHECK(confidence IN ('confirmed','community')),
                active INTEGER NOT NULL DEFAULT 1,
                updated_at REAL NOT NULL,
                PRIMARY KEY(source_id, title)
            );
            CREATE INDEX IF NOT EXISTS idx_game_event_forecasts_active_date
                ON game_event_forecasts(active, expected_date);

            CREATE TABLE IF NOT EXISTS game_calendar_digest_queue (
                chat_id INTEGER PRIMARY KEY,
                first_queued_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                retry_after REAL NOT NULL DEFAULT 0,
                revision INTEGER NOT NULL DEFAULT 1
            );
            CREATE INDEX IF NOT EXISTS idx_calendar_digest_queue_due
                ON game_calendar_digest_queue(retry_after, updated_at, first_queued_at);

            CREATE TABLE IF NOT EXISTS chat_media_settings (
                chat_id INTEGER PRIMARY KEY,
                stickers_enabled INTEGER NOT NULL DEFAULT 1,
                sticker_chance REAL NOT NULL DEFAULT 0.20,
                updated_at REAL NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_stickers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                file_id TEXT NOT NULL,
                emoji TEXT NOT NULL DEFAULT '',
                set_name TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL,
                UNIQUE(chat_id, file_id)
            );
            CREATE INDEX IF NOT EXISTS idx_chat_stickers_chat_created
                ON chat_stickers(chat_id, created_at DESC);
            """
        )
        # Feed processing used to mark a post as seen before the LLM rewrite.
        # Treat legacy rows as completed by default to avoid re-summarizing the
        # entire 21-day preview window. Re-open only legacy posts from the last
        # 48 hours so recent missed announcements get one safe recovery attempt.
        feed_columns = {
            str(row["name"])
            for row in self.connection.execute("PRAGMA table_info(community_feed_posts)").fetchall()
        }
        feed_status_is_new = "status" not in feed_columns
        feed_migrations = {
            "status": "TEXT NOT NULL DEFAULT 'completed'",
            "lease_until": "REAL NOT NULL DEFAULT 0",
            "attempts": "INTEGER NOT NULL DEFAULT 0",
            "retry_after": "REAL NOT NULL DEFAULT 0",
            "last_error": "TEXT",
            "candidate_json": "TEXT",
        }
        for column, definition in feed_migrations.items():
            if column not in feed_columns:
                self.connection.execute(
                    f"ALTER TABLE community_feed_posts ADD COLUMN {column} {definition}"
                )
        if feed_status_is_new:
            timezone = ZoneInfo("Europe/Moscow")
            now_dt = datetime.now(timezone)
            cutoff_dt = now_dt - timedelta(hours=48)
            with self.connection:
                legacy_rows = self.connection.execute(
                    "SELECT source_id,post_id,published_at FROM community_feed_posts"
                ).fetchall()
                for legacy in legacy_rows:
                    published_text = str(legacy["published_at"] or "").strip()
                    try:
                        published_dt = datetime.fromisoformat(published_text)
                    except (TypeError, ValueError):
                        continue
                    if published_dt.tzinfo is None:
                        published_dt = published_dt.replace(tzinfo=timezone)
                    else:
                        published_dt = published_dt.astimezone(timezone)
                    if cutoff_dt <= published_dt <= now_dt:
                        self.connection.execute(
                            "UPDATE community_feed_posts SET status='pending',retry_after=0 "
                            "WHERE source_id=? AND post_id=?",
                            (str(legacy["source_id"]), int(legacy["post_id"])),
                        )

        group_columns = {
            str(row["name"])
            for row in self.connection.execute("PRAGMA table_info(group_chat_settings)").fetchall()
        }
        if "reactions_enabled" not in group_columns:
            self.connection.execute(
                "ALTER TABLE group_chat_settings ADD COLUMN reactions_enabled INTEGER NOT NULL DEFAULT 1"
            )

        user_registry_columns = {
            str(row["name"])
            for row in self.connection.execute("PRAGMA table_info(user_registry)").fetchall()
        }
        if "telegram_username" not in user_registry_columns:
            self.connection.execute(
                "ALTER TABLE user_registry ADD COLUMN telegram_username TEXT NOT NULL DEFAULT ''"
            )

        # Migrate databases created by earlier NOCTURNE prototypes.
        message_columns = {
            str(row["name"])
            for row in self.connection.execute("PRAGMA table_info(messages)").fetchall()
        }
        if "thread_id" not in message_columns:
            self.connection.execute(
                "ALTER TABLE messages ADD COLUMN thread_id INTEGER NOT NULL DEFAULT 0"
            )
        self.connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_chat_thread_created "
            "ON messages(chat_id, thread_id, created_at DESC)"
        )
        # Enable context reactions for groups that never made an explicit choice.
        # An admin who previously switched reactions off has updated_by set and
        # keeps that preference.
        with self.connection:
            reaction_migration = self.connection.execute(
                "INSERT OR IGNORE INTO runtime_feature_migrations(migration_key,applied_at) "
                "VALUES(?,?)",
                ("context_reactions_default_on_v1", time.time()),
            )
            if reaction_migration.rowcount == 1:
                self.connection.execute(
                    "UPDATE group_chat_settings SET reactions_enabled=1 "
                    "WHERE reactions_enabled=0 AND updated_by IS NULL"
                )

            sticker_migration = self.connection.execute(
                "INSERT OR IGNORE INTO runtime_feature_migrations(migration_key,applied_at) "
                "VALUES(?,?)",
                ("curated_sticker_chance_v2", time.time()),
            )
            if sticker_migration.rowcount == 1:
                self.connection.execute(
                    "UPDATE chat_media_settings SET sticker_chance=0.20 "
                    "WHERE ABS(sticker_chance - 0.05) < 0.000001"
                )

        # Seed existing private users once so this feature does not replay the
        # introduction to people who already used NOCTURNE before this release.
        with self.connection:
            migration = self.connection.execute(
                "INSERT OR IGNORE INTO runtime_feature_migrations(migration_key,applied_at) "
                "VALUES(?,?)",
                ("private_welcome_seed_v1", time.time()),
            )
            if migration.rowcount == 1:
                now = time.time()
                self.connection.execute(
                    """
                    INSERT OR IGNORE INTO private_welcome_deliveries(
                        user_ref,status,updated_at,sent_at
                    )
                    SELECT SUBSTR(entity_ref,6),'legacy',?,NULL
                    FROM usage_entities
                    WHERE chat_type='private'
                      AND entity_ref LIKE 'user:%'
                      AND LENGTH(SUBSTR(entity_ref,6))=16
                    """,
                    (now,),
                )
        self.connection.commit()

    def add_message(
        self,
        chat_id: int,
        role: str,
        content: str,
        *,
        user_id: int | None = None,
        author: str = "",
        thread_id: int | None = None,
        keep: int = 500,
    ) -> None:
        thread = int(thread_id or 0)
        self.connection.execute(
            "INSERT INTO messages(chat_id,thread_id,user_id,role,author,content,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (chat_id, thread, user_id, role, author[:100], content[:6000], time.time()),
        )
        self.connection.execute(
            """
            DELETE FROM messages
            WHERE chat_id=? AND thread_id=? AND id NOT IN (
                SELECT id FROM messages WHERE chat_id=? AND thread_id=?
                ORDER BY created_at DESC, id DESC LIMIT ?
            )
            """,
            (chat_id, thread, chat_id, thread, keep),
        )
        self.connection.commit()

    def clear_group_message_history(self) -> int:
        """Purge all stored Telegram group/supergroup history; private chats are untouched."""
        with self.connection:
            cursor = self.connection.execute("DELETE FROM messages WHERE chat_id < 0")
            return int(cursor.rowcount)

    def get_group_settings(self, chat_id: int) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT chat_id,enabled,mode,reactions_enabled,updated_by,updated_at "
            "FROM group_chat_settings WHERE chat_id=?",
            (int(chat_id),),
        ).fetchone()
        if row is None:
            return {
                "chat_id": int(chat_id),
                "enabled": False,
                "mode": "companion",
                "reactions_enabled": True,
                "updated_by": None,
                "updated_at": None,
            }
        result = dict(row)
        result["enabled"] = bool(result.get("enabled"))
        result["reactions_enabled"] = bool(result.get("reactions_enabled"))
        return result

    def set_group_settings(
        self,
        chat_id: int,
        *,
        enabled: bool | None = None,
        mode: str | None = None,
        reactions_enabled: bool | None = None,
        updated_by: int | None = None,
    ) -> dict[str, Any]:
        """Persist group participation settings; disabling also erases that group's transcript."""
        chat_id = int(chat_id)
        current = self.get_group_settings(chat_id)
        next_enabled = current["enabled"] if enabled is None else bool(enabled)
        next_mode = current["mode"] if mode is None else str(mode).casefold()
        next_reactions = (
            current.get("reactions_enabled", False)
            if reactions_enabled is None else bool(reactions_enabled)
        )
        if next_mode not in {"quiet", "companion", "active"}:
            raise ValueError("Group mode must be quiet, companion or active.")
        self.connection.execute(
            """
            INSERT INTO group_chat_settings(
                chat_id,enabled,mode,reactions_enabled,updated_by,updated_at
            ) VALUES(?,?,?,?,?,?)
            ON CONFLICT(chat_id) DO UPDATE SET
                enabled=excluded.enabled,
                mode=excluded.mode,
                reactions_enabled=excluded.reactions_enabled,
                updated_by=excluded.updated_by,
                updated_at=excluded.updated_at
            """,
            (
                chat_id, int(next_enabled), next_mode, int(next_reactions),
                updated_by, time.time(),
            ),
        )
        if enabled is False:
            self.connection.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
        self.connection.commit()
        return self.get_group_settings(chat_id)

    def get_group_preferences(self, chat_id: int) -> dict[str, str]:
        row = self.connection.execute(
            "SELECT preferences_json FROM group_presentation_settings WHERE chat_id=?",
            (int(chat_id),),
        ).fetchone()
        if not row:
            return dict(normalize_user_preferences({}))
        try:
            value = json.loads(str(row["preferences_json"] or "{}"))
        except (TypeError, ValueError):
            value = {}
        return normalize_user_preferences(value)

    def set_group_preference(self, chat_id: int, key: str, value: str) -> dict[str, str]:
        preference, selected = validate_user_preference(key, value)
        current = self.get_group_preferences(chat_id)
        current[preference] = selected
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO group_presentation_settings(chat_id,preferences_json,updated_at)
                VALUES(?,?,?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    preferences_json=excluded.preferences_json,
                    updated_at=excluded.updated_at
                """,
                (
                    int(chat_id),
                    json.dumps(current, ensure_ascii=False, sort_keys=True),
                    time.time(),
                ),
            )
        return current

    def clear_group_history(self, chat_id: int) -> int:
        """Erase all retained messages for one group, including every forum topic."""
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM messages WHERE chat_id=?",
                (int(chat_id),),
            )
            return int(cursor.rowcount)

    def clear_inactive_group_history(self) -> int:
        """Remove legacy group transcripts unless that group explicitly opted in."""
        with self.connection:
            cursor = self.connection.execute(
                """
                DELETE FROM messages
                WHERE chat_id < 0
                  AND chat_id NOT IN (
                      SELECT chat_id FROM group_chat_settings WHERE enabled=1
                  )
                """
            )
            return int(cursor.rowcount)

    def recent_messages(
        self,
        chat_id: int,
        limit: int = 18,
        *,
        thread_id: int | None = None,
    ) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT role,author,content,created_at,user_id,thread_id FROM messages "
            "WHERE chat_id=? AND thread_id=? ORDER BY created_at DESC,id DESC LIMIT ?",
            (chat_id, int(thread_id or 0), limit),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def get_egg_state(self, chat_id: int) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT state_json FROM easter_egg_state WHERE chat_id=?", (chat_id,)
        ).fetchone()
        if not row:
            return {}
        try:
            value = json.loads(row["state_json"])
            return value if isinstance(value, dict) else {}
        except (ValueError, TypeError):
            return {}

    def save_egg_state(self, chat_id: int, state: dict[str, Any]) -> None:
        self.connection.execute(
            """
            INSERT INTO easter_egg_state(chat_id,state_json,updated_at) VALUES(?,?,?)
            ON CONFLICT(chat_id) DO UPDATE SET
                state_json=excluded.state_json, updated_at=excluded.updated_at
            """,
            (chat_id, json.dumps(state, ensure_ascii=False), time.time()),
        )
        self.connection.commit()

    def save_curated_sticker_state(
        self, chat_id: int, sticker_state: dict[str, Any]
    ) -> None:
        """Atomically update sticker cooldowns without replacing other egg state."""
        with self.connection:
            row = self.connection.execute(
                "SELECT state_json FROM easter_egg_state WHERE chat_id=?",
                (int(chat_id),),
            ).fetchone()
            state: dict[str, Any] = {}
            if row:
                try:
                    current = json.loads(row["state_json"])
                    if isinstance(current, dict):
                        state = current
                except (ValueError, TypeError):
                    state = {}
            state["curated_stickers"] = dict(sticker_state or {})
            self.connection.execute(
                """
                INSERT INTO easter_egg_state(chat_id,state_json,updated_at)
                VALUES(?,?,?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    state_json=excluded.state_json, updated_at=excluded.updated_at
                """,
                (
                    int(chat_id),
                    json.dumps(state, ensure_ascii=False),
                    time.time(),
                ),
            )

    def save_context_reaction_state(
        self, chat_id: int, reaction_state: dict[str, Any]
    ) -> None:
        with self.connection:
            row = self.connection.execute(
                "SELECT state_json FROM easter_egg_state WHERE chat_id=?",
                (int(chat_id),),
            ).fetchone()
            state: dict[str, Any] = {}
            if row:
                try:
                    current = json.loads(row["state_json"])
                    if isinstance(current, dict):
                        state = current
                except (ValueError, TypeError):
                    state = {}
            state["context_reactions"] = dict(reaction_state or {})
            self.connection.execute(
                """
                INSERT INTO easter_egg_state(chat_id,state_json,updated_at)
                VALUES(?,?,?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    state_json=excluded.state_json, updated_at=excluded.updated_at
                """,
                (int(chat_id), json.dumps(state, ensure_ascii=False), time.time()),
            )

    def save_player_profile(
        self,
        chat_id: int,
        user_id: int,
        display_name: str,
        *,
        server: str | None = None,
        region: str | None = None,
        level: int | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        existing = self.get_player_profile(chat_id, user_id)
        merged_extra: dict[str, Any] = {}
        if existing:
            try:
                current_extra = json.loads(existing.get("profile_json") or "{}")
                if isinstance(current_extra, dict):
                    merged_extra.update(current_extra)
            except (ValueError, TypeError):
                pass
        if extra:
            merged_extra.update(extra)
        now = time.time()
        field_updated_at = merged_extra.get("_field_updated_at")
        if not isinstance(field_updated_at, dict):
            field_updated_at = {}
        changed_fields = []
        if server is not None:
            changed_fields.append("server")
        if region is not None:
            changed_fields.append("region")
        if level is not None:
            changed_fields.append("level")
        for key in (extra or {}):
            if key != "_field_updated_at":
                changed_fields.append(str(key))
        for key in changed_fields:
            field_updated_at[key] = now
        if changed_fields:
            merged_extra["_field_updated_at"] = field_updated_at
        self.connection.execute(
            """
            INSERT INTO players(chat_id,user_id,display_name,server,region,level,profile_json,updated_at)
            VALUES(?,?,?,?,?,?,?,?)
            ON CONFLICT(chat_id,user_id) DO UPDATE SET
                display_name=excluded.display_name,
                server=COALESCE(excluded.server,players.server),
                region=COALESCE(excluded.region,players.region),
                level=COALESCE(excluded.level,players.level),
                profile_json=excluded.profile_json,
                updated_at=excluded.updated_at
            """,
            (
                chat_id, user_id, display_name[:100], server, region, level,
                json.dumps(merged_extra, ensure_ascii=False), now,
            ),
        )

        # Keep an already-approved fact in sync when the player edits the same
        # field through /setprofile or imports a newer local JSON export.
        changed_facts: dict[str, str] = {}
        if server is not None:
            changed_facts["server"] = f"Сервер: {server}"
        if level is not None:
            changed_facts["level"] = f"Уровень аккаунта: {level}"
        supplied_extra = extra or {}
        for key, label in (
            ("focus", "Основной фокус"),
            ("warden", "Основной Смотритель"),
            ("goal", "Цель"),
        ):
            if key in supplied_extra and supplied_extra[key] not in (None, ""):
                changed_facts[key] = f"{label}: {str(supplied_extra[key])[:300]}"

        for key, content in changed_facts.items():
            self.connection.execute(
                "UPDATE player_memories SET content=?,source='profile_updated',updated_at=? "
                "WHERE chat_id=? AND user_id=? AND memory_type=? AND is_active=1",
                (content, now, chat_id, user_id, f"suggested_{key}"),
            )
            self.connection.execute(
                "UPDATE pending_player_memories SET status='expired' "
                "WHERE chat_id=? AND user_id=? AND memory_type=? AND status='pending'",
                (chat_id, user_id, key),
            )
        self.connection.commit()

    def get_player_profile(self, chat_id: int, user_id: int) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM players WHERE chat_id=? AND user_id=?", (chat_id, user_id)
        ).fetchone()
        return dict(row) if row else None


    def save_player_memory(
        self,
        chat_id: int,
        user_id: int,
        content: str,
        *,
        memory_type: str = "note",
        source: str = "user_explicit",
        max_memories: int = 50,
    ) -> int:
        value = (content or "").strip()
        if not value:
            raise ValueError("Memory content cannot be empty")
        if len(value) > 1000:
            raise ValueError("Memory is too long (maximum 1000 characters)")
        active_count = self.connection.execute(
            "SELECT COUNT(*) AS count FROM player_memories "
            "WHERE chat_id=? AND user_id=? AND is_active=1",
            (chat_id, user_id),
        ).fetchone()
        if int(active_count["count"]) >= max_memories:
            raise ValueError("Memory limit reached; remove an old memory first")
        now = time.time()
        cursor = self.connection.execute(
            "INSERT INTO player_memories(chat_id,user_id,memory_type,content,source,created_at,updated_at,is_active) "
            "VALUES(?,?,?,?,?,?,?,1)",
            (chat_id, user_id, memory_type[:40], value, source[:40], now, now),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def list_player_memories(
        self, chat_id: int, user_id: int, *, limit: int = 30
    ) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT id,memory_type,content,source,created_at,updated_at "
            "FROM player_memories WHERE chat_id=? AND user_id=? AND is_active=1 "
            "ORDER BY updated_at DESC,id DESC LIMIT ?",
            (chat_id, user_id, max(1, min(int(limit), 50))),
        ).fetchall()
        return [dict(row) for row in rows]

    def delete_player_memory(self, chat_id: int, user_id: int, memory_id: int) -> bool:
        with self.connection:
            row = self.connection.execute(
                "SELECT memory_type,content FROM player_memories "
                "WHERE chat_id=? AND user_id=? AND id=?",
                (chat_id, user_id, memory_id),
            ).fetchone()
            if not row:
                return False
            memory_type = str(row["memory_type"])
            if memory_type.startswith("suggested_"):
                field = memory_type.removeprefix("suggested_")
                value = str(row["content"]).split(":", 1)[-1].strip()
                profile = self.connection.execute(
                    "SELECT server,level,profile_json FROM players WHERE chat_id=? AND user_id=?",
                    (chat_id, user_id),
                ).fetchone()
                if profile:
                    try:
                        extra = json.loads(profile["profile_json"] or "{}")
                    except (ValueError, TypeError):
                        extra = {}
                    if not isinstance(extra, dict):
                        extra = {}
                    timestamps = extra.get("_field_updated_at")
                    if not isinstance(timestamps, dict):
                        timestamps = {}

                    if field == "server" and str(profile["server"] or "") == value:
                        self.connection.execute(
                            "UPDATE players SET server=NULL WHERE chat_id=? AND user_id=?",
                            (chat_id, user_id),
                        )
                        timestamps.pop("server", None)
                    elif field == "level":
                        try:
                            stored_level = int(value)
                        except ValueError:
                            stored_level = None
                        if stored_level is not None and profile["level"] == stored_level:
                            self.connection.execute(
                                "UPDATE players SET level=NULL WHERE chat_id=? AND user_id=?",
                                (chat_id, user_id),
                            )
                            timestamps.pop("level", None)
                    elif field in {"focus", "warden", "goal"}:
                        if str(extra.get(field) or "") == value:
                            extra.pop(field, None)
                            timestamps.pop(field, None)

                    if timestamps:
                        extra["_field_updated_at"] = timestamps
                    else:
                        extra.pop("_field_updated_at", None)
                    self.connection.execute(
                        "UPDATE players SET profile_json=?,updated_at=? "
                        "WHERE chat_id=? AND user_id=?",
                        (json.dumps(extra, ensure_ascii=False), time.time(), chat_id, user_id),
                    )

            cursor = self.connection.execute(
                "DELETE FROM player_memories WHERE chat_id=? AND user_id=? AND id=?",
                (chat_id, user_id, memory_id),
            )
            return cursor.rowcount == 1

    def stage_player_memory_candidate(
        self,
        chat_id: int,
        user_id: int,
        memory_type: str,
        content: str,
        *,
        ttl_seconds: int = 48 * 3600,
    ) -> int | None:
        """Stage a suggested fact; nothing is persisted as player memory before consent."""
        value = (content or "").strip()
        kind = re.sub(r"[^a-z0-9_]+", "_", (memory_type or "").casefold()).strip("_")
        if not value or len(value) > 300 or not kind or len(kind) > 40:
            raise ValueError("Invalid pending memory candidate")
        now = time.time()
        with self.connection:
            self.connection.execute(
                "UPDATE pending_player_memories SET status='expired' "
                "WHERE chat_id=? AND user_id=? AND status='pending' AND expires_at<=?",
                (chat_id, user_id, now),
            )
            active_type = f"suggested_{kind}"[:40]
            duplicate = self.connection.execute(
                "SELECT 1 FROM player_memories WHERE chat_id=? AND user_id=? "
                "AND memory_type=? AND content=? AND is_active=1 LIMIT 1",
                (chat_id, user_id, active_type, value),
            ).fetchone()
            if duplicate:
                return None
            pending = self.connection.execute(
                "SELECT id FROM pending_player_memories WHERE chat_id=? AND user_id=? "
                "AND memory_type=? AND content=? AND status='pending' AND expires_at>? LIMIT 1",
                (chat_id, user_id, kind, value, now),
            ).fetchone()
            if pending:
                return None
            cursor = self.connection.execute(
                "INSERT INTO pending_player_memories("
                "chat_id,user_id,memory_type,content,created_at,expires_at,status"
                ") VALUES(?,?,?,?,?,?, 'pending')",
                (chat_id, user_id, kind, value, now, now + max(300, min(ttl_seconds, 7 * 86400))),
            )
            return int(cursor.lastrowid)

    def list_pending_player_memories(
        self, chat_id: int, user_id: int, *, limit: int = 10
    ) -> list[dict[str, Any]]:
        now = time.time()
        with self.connection:
            self.connection.execute(
                "UPDATE pending_player_memories SET status='expired' "
                "WHERE chat_id=? AND user_id=? AND status='pending' AND expires_at<=?",
                (chat_id, user_id, now),
            )
            rows = self.connection.execute(
                "SELECT id,memory_type,content,created_at,expires_at "
                "FROM pending_player_memories WHERE chat_id=? AND user_id=? "
                "AND status='pending' AND expires_at>? ORDER BY created_at DESC,id DESC LIMIT ?",
                (chat_id, user_id, now, max(1, min(int(limit), 20))),
            ).fetchall()
        return [dict(row) for row in rows]

    def review_player_memory_candidate(
        self,
        chat_id: int,
        user_id: int,
        candidate_id: int,
        *,
        approved: bool,
    ) -> dict[str, Any] | None:
        """Accept or reject only the requesting user's pending item; approval upserts its category."""
        now = time.time()
        with self.connection:
            row = self.connection.execute(
                "SELECT * FROM pending_player_memories WHERE id=? AND chat_id=? AND user_id=?",
                (candidate_id, chat_id, user_id),
            ).fetchone()
            if not row or row["status"] != "pending":
                return None
            candidate = dict(row)
            if float(candidate["expires_at"]) <= now:
                self.connection.execute(
                    "UPDATE pending_player_memories SET status='expired' WHERE id=?",
                    (candidate_id,),
                )
                candidate["status"] = "expired"
                return candidate

            updated = False
            previous_content = None
            if approved:
                memory_type = f"suggested_{candidate['memory_type']}"[:40]
                existing = self.connection.execute(
                    "SELECT id,content FROM player_memories WHERE chat_id=? AND user_id=? "
                    "AND memory_type=? AND is_active=1 ORDER BY updated_at DESC,id DESC LIMIT 1",
                    (chat_id, user_id, memory_type),
                ).fetchone()
                if existing:
                    previous_content = str(existing["content"])
                    updated = previous_content != candidate["content"]
                    if updated:
                        self.connection.execute(
                            "UPDATE player_memories SET content=?,source='user_approved',updated_at=? "
                            "WHERE id=? AND chat_id=? AND user_id=?",
                            (candidate["content"], now, existing["id"], chat_id, user_id),
                        )
                    memory_id = int(existing["id"])
                else:
                    active_count = self.connection.execute(
                        "SELECT COUNT(*) AS count FROM player_memories "
                        "WHERE chat_id=? AND user_id=? AND is_active=1",
                        (chat_id, user_id),
                    ).fetchone()
                    if int(active_count["count"]) >= 50:
                        raise ValueError("Личная память заполнена. Удали старую запись через /forget ID.")
                    cursor = self.connection.execute(
                        "INSERT INTO player_memories("
                        "chat_id,user_id,memory_type,content,source,created_at,updated_at,is_active"
                        ") VALUES(?,?,?,?, 'user_approved',?,?,1)",
                        (
                            chat_id, user_id, memory_type, candidate["content"], now, now,
                        ),
                    )
                    memory_id = int(cursor.lastrowid)
                # Keep the structured profile cache consistent with the newer
                # user-approved fact, while retaining the memory record and its ID.
                profile_field = str(candidate["memory_type"])
                profile_value = str(candidate["content"]).split(":", 1)[-1].strip()
                profile_row = self.connection.execute(
                    "SELECT display_name,server,region,level,profile_json FROM players "
                    "WHERE chat_id=? AND user_id=?",
                    (chat_id, user_id),
                ).fetchone()
                try:
                    profile_extra = json.loads(profile_row["profile_json"] or "{}") if profile_row else {}
                    if not isinstance(profile_extra, dict):
                        profile_extra = {}
                except (ValueError, TypeError):
                    profile_extra = {}
                server_value = profile_row["server"] if profile_row else None
                level_value = profile_row["level"] if profile_row else None
                if profile_field == "server":
                    server_value = profile_value[:100]
                elif profile_field == "level":
                    try:
                        level_value = int(profile_value)
                    except ValueError:
                        pass
                elif profile_field in {"focus", "warden", "goal"}:
                    profile_extra[profile_field] = profile_value[:300]

                field_updated_at = profile_extra.get("_field_updated_at")
                if not isinstance(field_updated_at, dict):
                    field_updated_at = {}
                field_updated_at[profile_field] = now
                profile_extra["_field_updated_at"] = field_updated_at

                display_name = profile_row["display_name"] if profile_row else ""
                region_value = profile_row["region"] if profile_row else None
                profile_json = json.dumps(profile_extra, ensure_ascii=False)
                if profile_row:
                    self.connection.execute(
                        "UPDATE players SET server=?,region=?,level=?,profile_json=?,updated_at=? "
                        "WHERE chat_id=? AND user_id=?",
                        (
                            server_value, region_value, level_value, profile_json,
                            now, chat_id, user_id,
                        ),
                    )
                else:
                    self.connection.execute(
                        "INSERT INTO players("
                        "chat_id,user_id,display_name,server,region,level,profile_json,updated_at"
                        ") VALUES(?,?,?,?,?,?,?,?)",
                        (
                            chat_id, user_id, display_name, server_value, region_value,
                            level_value, profile_json, now,
                        ),
                    )

                self.connection.execute(
                    "UPDATE pending_player_memories SET status='expired' "
                    "WHERE chat_id=? AND user_id=? AND memory_type=? AND status='pending' AND id<>?",
                    (chat_id, user_id, str(candidate["memory_type"]), candidate_id),
                )
                candidate["memory_id"] = memory_id
                candidate["updated"] = updated
                candidate["previous_content"] = previous_content
                new_status = "accepted"
            else:
                new_status = "rejected"

            self.connection.execute(
                "UPDATE pending_player_memories SET status=? WHERE id=?",
                (new_status, candidate_id),
            )
            candidate["status"] = new_status
            return candidate

    def get_user_preferences(self, user_id: int) -> dict[str, str]:
        row = self.connection.execute(
            "SELECT preferences_json FROM user_preferences WHERE user_id=?",
            (int(user_id),),
        ).fetchone()
        if not row:
            return normalize_user_preferences({})
        try:
            value = json.loads(str(row["preferences_json"] or "{}"))
        except (TypeError, ValueError):
            value = {}
        return normalize_user_preferences(value)

    def set_user_preference(self, user_id: int, key: str, value: str) -> dict[str, str]:
        normalized_key, normalized_value = validate_user_preference(key, value)
        preferences = self.get_user_preferences(user_id)
        preferences[normalized_key] = normalized_value
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO user_preferences(user_id,preferences_json,updated_at)
                VALUES(?,?,?)
                ON CONFLICT(user_id) DO UPDATE SET
                    preferences_json=excluded.preferences_json,
                    updated_at=excluded.updated_at
                """,
                (int(user_id), json.dumps(preferences, ensure_ascii=False), time.time()),
            )
        return preferences

    def save_community_feed_channel(
        self,
        chat_id: int,
        source_id: str,
        username: str,
        title: str,
        *,
        enabled: bool = True,
    ) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO community_feed_channels(
                    chat_id,source_id,username,title,enabled,updated_at
                ) VALUES(?,?,?,?,?,?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    source_id=excluded.source_id,
                    username=excluded.username,
                    title=excluded.title,
                    enabled=excluded.enabled,
                    updated_at=excluded.updated_at
                """,
                (
                    int(chat_id), str(source_id)[:100], str(username)[:100],
                    str(title)[:200], int(bool(enabled)), time.time(),
                ),
            )

    def get_community_feed_channel(self, chat_id: int) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM community_feed_channels WHERE chat_id=?",
            (int(chat_id),),
        ).fetchone()
        if not row:
            return None
        result = dict(row)
        result["enabled"] = bool(result.get("enabled"))
        return result

    def list_community_feed_channels(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM community_feed_channels ORDER BY title,chat_id"
        ).fetchall()
        return [dict(row) for row in rows]

    def set_community_broadcast_subscription(self, chat_id: int, enabled: bool) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO community_broadcast_subscriptions(chat_id,enabled,updated_at)
                VALUES(?,?,?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    enabled=excluded.enabled,updated_at=excluded.updated_at
                """,
                (int(chat_id), int(bool(enabled)), time.time()),
            )

    def community_broadcast_subscription_enabled(self, chat_id: int) -> bool:
        row = self.connection.execute(
            "SELECT enabled FROM community_broadcast_subscriptions WHERE chat_id=?",
            (int(chat_id),),
        ).fetchone()
        return bool(row and row["enabled"])

    def list_community_broadcast_subscribers(self) -> list[int]:
        rows = self.connection.execute(
            "SELECT chat_id FROM community_broadcast_subscriptions WHERE enabled=1 ORDER BY chat_id"
        ).fetchall()
        return [int(row["chat_id"]) for row in rows]

    def community_broadcast_delivery_exists(self, chat_id: int, broadcast_key: str) -> bool:
        row = self.connection.execute(
            """
            SELECT 1 FROM community_broadcast_deliveries
            WHERE chat_id=? AND broadcast_key=?
            """,
            (int(chat_id), str(broadcast_key or "").strip()),
        ).fetchone()
        return row is not None

    def release_community_broadcast_delivery(self, chat_id: int, broadcast_key: str) -> None:
        """Release a delivery reservation only when Telegram rejected the send."""
        with self.connection:
            self.connection.execute(
                "DELETE FROM community_broadcast_deliveries WHERE chat_id=? AND broadcast_key=?",
                (int(chat_id), str(broadcast_key or "").strip()),
            )

    def claim_community_broadcast_delivery(
        self, chat_id: int, broadcast_key: str, source_id: str, source_url: str = ""
    ) -> bool:
        key = str(broadcast_key or "").strip()
        if not key:
            return False
        with self.connection:
            cursor = self.connection.execute(
                """
                INSERT OR IGNORE INTO community_broadcast_deliveries(
                    chat_id,broadcast_key,source_id,source_url,delivered_at
                ) VALUES(?,?,?,?,?)
                """,
                (int(chat_id), key, str(source_id or "")[:100], str(source_url or "")[:500], time.time()),
            )
        return cursor.rowcount == 1

    def set_reminder_subscription(self, chat_id: int, enabled: bool) -> None:
        self.connection.execute(
            """
            INSERT INTO reminder_subscriptions(chat_id,enabled,updated_at)
            VALUES(?,?,?)
            ON CONFLICT(chat_id) DO UPDATE SET
                enabled=excluded.enabled, updated_at=excluded.updated_at
            """,
            (int(chat_id), 1 if enabled else 0, time.time()),
        )
        self.connection.commit()

    def reminder_subscription_enabled(self, chat_id: int) -> bool:
        row = self.connection.execute(
            "SELECT enabled FROM reminder_subscriptions WHERE chat_id=?",
            (int(chat_id),),
        ).fetchone()
        return bool(row and row["enabled"])

    def list_reminder_subscribers(self) -> list[int]:
        rows = self.connection.execute(
            "SELECT chat_id FROM reminder_subscriptions WHERE enabled=1 ORDER BY chat_id"
        ).fetchall()
        return [int(row["chat_id"]) for row in rows]

    def queue_game_calendar_digest(self, chat_ids: list[int] | tuple[int, ...]) -> int:
        """Coalesce calendar changes per subscribed chat into one durable digest."""
        targets = sorted({int(chat_id) for chat_id in chat_ids if int(chat_id)})
        if not targets:
            return 0
        now = time.time()
        with self.connection:
            self.connection.executemany(
                """
                INSERT INTO game_calendar_digest_queue(
                    chat_id,first_queued_at,updated_at,retry_after,revision
                ) VALUES(?,?,?,0,1)
                ON CONFLICT(chat_id) DO UPDATE SET
                    updated_at=excluded.updated_at,
                    retry_after=0,
                    revision=game_calendar_digest_queue.revision+1
                """,
                [(chat_id, now, now) for chat_id in targets],
            )
        return len(targets)

    def list_due_game_calendar_digests(
        self,
        *,
        now: float | None = None,
        quiet_seconds: int = 90,
        max_wait_seconds: int = 600,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """Return chats whose update burst has settled, with bounded maximum delay."""
        current = time.time() if now is None else float(now)
        quiet = max(1, min(900, int(quiet_seconds)))
        maximum = max(quiet, min(3600, int(max_wait_seconds)))
        rows = self.connection.execute(
            """
            SELECT chat_id,first_queued_at,updated_at,retry_after,revision
            FROM game_calendar_digest_queue
            WHERE retry_after<=?
              AND (updated_at<=? OR first_queued_at<=?)
            ORDER BY updated_at,chat_id
            LIMIT ?
            """,
            (current, current - quiet, current - maximum, max(1, min(500, int(limit)))),
        ).fetchall()
        return [dict(row) for row in rows]

    def complete_game_calendar_digest(self, chat_id: int, revision: int) -> bool:
        """Remove only the revision actually delivered; newer changes remain queued."""
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM game_calendar_digest_queue WHERE chat_id=? AND revision=?",
                (int(chat_id), int(revision)),
            )
        return cursor.rowcount == 1

    def retry_game_calendar_digest(
        self, chat_id: int, revision: int, *, delay_seconds: int = 120
    ) -> bool:
        """Back off a failed delivery without losing or prematurely flushing the digest."""
        retry_after = time.time() + max(15, min(3600, int(delay_seconds)))
        with self.connection:
            cursor = self.connection.execute(
                """
                UPDATE game_calendar_digest_queue
                SET retry_after=?
                WHERE chat_id=? AND revision=?
                """,
                (retry_after, int(chat_id), int(revision)),
            )
        return cursor.rowcount == 1

    def get_reminder_overrides(self, chat_id: int) -> dict[str, str]:
        rows = self.connection.execute(
            "SELECT event_id,event_time FROM reminder_overrides WHERE chat_id=?",
            (int(chat_id),),
        ).fetchall()
        return {str(row["event_id"]): str(row["event_time"]) for row in rows}

    def set_reminder_override(self, chat_id: int, event_id: str, event_time: str) -> None:
        value = (event_time or "").strip()
        match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", value)
        if not match:
            raise ValueError("Время должно быть в формате ЧЧ:ММ, например 20:00.")
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO reminder_overrides(chat_id,event_id,event_time,updated_at)
                VALUES(?,?,?,?)
                ON CONFLICT(chat_id,event_id) DO UPDATE SET
                    event_time=excluded.event_time, updated_at=excluded.updated_at
                """,
                (int(chat_id), event_id, value, time.time()),
            )

    def claim_reminder_delivery(self, chat_id: int, event_id: str, scheduled_date: str) -> bool:
        """Atomically claim a chat/event/day delivery so restarts do not duplicate it."""
        with self.connection:
            self.connection.execute(
                "DELETE FROM reminder_deliveries WHERE scheduled_date < date('now','-45 days')"
            )
            cursor = self.connection.execute(
                """
                INSERT OR IGNORE INTO reminder_deliveries(
                    chat_id,event_id,scheduled_date,delivered_at
                ) VALUES(?,?,?,?)
                """,
                (int(chat_id), event_id, scheduled_date, time.time()),
            )
            return cursor.rowcount == 1


    def record_usage_event(self, event: str, fields: dict[str, Any]) -> None:
        """Persist aggregate usage metadata and a restricted Telegram user registry.

        HMAC references remain the key for legacy analytics. Telegram IDs and
        current usernames are retained only in user_registry with timestamps and
        aggregate counters.
        """
        chat_type = str(fields.get("chat_type") or "")
        if chat_type == "private":
            user_ref = str(fields.get("user_ref") or "").strip()
            if not user_ref:
                return
            entity_ref = f"user:{user_ref}"
            chat_id = None
            title = ""
            username = ""
        elif chat_type in {"group", "supergroup"}:
            try:
                chat_id = int(fields.get("chat_id") or 0)
            except (TypeError, ValueError):
                return
            if not chat_id:
                return
            entity_ref = f"group:{chat_id}"
            title = str(fields.get("chat_title") or "")[:160]
            username = str(fields.get("chat_username") or "")[:64]
        else:
            return

        now = time.time()
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        active: int | None = 1 if chat_type in {"group", "supergroup"} else None
        is_admin: int | None = None
        if event == "group_membership":
            action = str(fields.get("action") or "")
            active = 0 if action == "removed" else 1
            new_status = str(fields.get("new_status") or "")
            is_admin = 1 if new_status in {"administrator", "creator"} else 0

        with self.connection:
            self.connection.execute(
                """
                INSERT INTO usage_entities(
                    chat_type,entity_ref,chat_id,title,username,first_seen_at,last_seen_at,active,is_admin
                ) VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(chat_type,entity_ref) DO UPDATE SET
                    chat_id=COALESCE(excluded.chat_id,usage_entities.chat_id),
                    title=CASE WHEN excluded.title<>'' THEN excluded.title ELSE usage_entities.title END,
                    username=CASE WHEN excluded.username<>'' THEN excluded.username ELSE usage_entities.username END,
                    last_seen_at=excluded.last_seen_at,
                    active=COALESCE(?,usage_entities.active),
                    is_admin=COALESCE(?,usage_entities.is_admin)
                """,
                (
                    chat_type, entity_ref, chat_id, title, username, now, now,
                    active if active is not None else 1, is_admin if is_admin is not None else 0,
                    active, is_admin,
                ),
            )
            self.connection.execute(
                """
                INSERT INTO usage_daily(day,event,chat_type,entity_ref,chat_id,title,username,count)
                VALUES(?,?,?,?,?,?,?,1)
                ON CONFLICT(day,event,chat_type,entity_ref) DO UPDATE SET
                    count=usage_daily.count+1,
                    chat_id=COALESCE(excluded.chat_id,usage_daily.chat_id),
                    title=CASE WHEN excluded.title<>'' THEN excluded.title ELSE usage_daily.title END,
                    username=CASE WHEN excluded.username<>'' THEN excluded.username ELSE usage_daily.username END
                """,
                (day, str(event)[:64], chat_type, entity_ref, chat_id, title, username),
            )
            telegram_user_id = fields.get("telegram_user_id")
            try:
                telegram_user_id = int(telegram_user_id)
            except (TypeError, ValueError):
                telegram_user_id = 0

            private_increment = int(
                chat_type == "private" and event == "private_message_received"
            )
            group_increment = int(
                chat_type in {"group", "supergroup"}
                and event == "group_interaction_received"
            )
            if telegram_user_id > 0 and (private_increment or group_increment):
                telegram_username = str(fields.get("telegram_username") or "").strip().lstrip("@")[:32]
                self.connection.execute(
                    """
                    INSERT INTO user_registry(
                        telegram_user_id,telegram_username,first_seen_at,last_seen_at,
                        private_messages,group_interactions
                    ) VALUES(?,?,?,?,?,?)
                    ON CONFLICT(telegram_user_id) DO UPDATE SET
                        telegram_username=excluded.telegram_username,
                        last_seen_at=excluded.last_seen_at,
                        private_messages=user_registry.private_messages+excluded.private_messages,
                        group_interactions=user_registry.group_interactions+excluded.group_interactions
                    """,
                    (
                        telegram_user_id, telegram_username, now, now,
                        private_increment, group_increment,
                    ),
                )

            self.connection.execute(
                "DELETE FROM usage_daily WHERE day < date('now','-400 days')"
            )

    def set_user_test_account(self, telegram_user_id: int, is_test_account: bool = True) -> bool:
        """Mark an already registered Telegram user as an internal test account."""
        try:
            user_id = int(telegram_user_id)
        except (TypeError, ValueError):
            return False
        if user_id <= 0:
            return False
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE user_registry SET is_test_account=? WHERE telegram_user_id=?",
                (1 if is_test_account else 0, user_id),
            )
        return cursor.rowcount == 1

    @staticmethod
    def _normalize_private_welcome_ref(user_ref: str) -> str:
        value = str(user_ref or "").strip().casefold()
        return value if re.fullmatch(r"[0-9a-f]{16}", value) else ""

    def claim_private_welcome_delivery(self, user_ref: str) -> bool:
        """Atomically claim the one-time private welcome for a pseudonymous user ref."""
        normalized = self._normalize_private_welcome_ref(user_ref)
        if not normalized:
            return False
        now = time.time()
        with self.connection:
            cursor = self.connection.execute(
                """
                INSERT OR IGNORE INTO private_welcome_deliveries(
                    user_ref,status,updated_at,sent_at
                ) VALUES(?,'pending',?,NULL)
                """,
                (normalized, now),
            )
        return cursor.rowcount == 1

    def complete_private_welcome_delivery(self, user_ref: str) -> bool:
        """Mark a successfully sent first-start video as delivered."""
        normalized = self._normalize_private_welcome_ref(user_ref)
        if not normalized:
            return False
        now = time.time()
        with self.connection:
            cursor = self.connection.execute(
                """
                UPDATE private_welcome_deliveries
                SET status='sent',updated_at=?,sent_at=?
                WHERE user_ref=? AND status='pending'
                """,
                (now, now, normalized),
            )
        return cursor.rowcount == 1

    def release_private_welcome_claim(self, user_ref: str) -> bool:
        """Allow a retry when Telegram could not receive the welcome video."""
        normalized = self._normalize_private_welcome_ref(user_ref)
        if not normalized:
            return False
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM private_welcome_deliveries WHERE user_ref=? AND status='pending'",
                (normalized,),
            )
        return cursor.rowcount == 1

    def register_broadcast_recipient(
        self, chat_id: int, chat_type: str, *, active: bool = True,
        source: str = "interaction", title: str = "", username: str = "",
        inactive_reason: str | None = None,
    ) -> bool:
        """Register a chat that can receive an explicitly scheduled broadcast."""
        try:
            chat_id = int(chat_id)
        except (TypeError, ValueError):
            return False
        chat_type = str(chat_type or "").strip().casefold()
        if chat_type not in {"private", "group", "supergroup"} or chat_id == 0:
            return False
        if chat_type == "private" and chat_id < 0:
            return False
        if chat_type in {"group", "supergroup"} and chat_id > 0:
            return False
        now = time.time()
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO broadcast_recipients(
                    chat_id,chat_type,active,source,title,username,first_seen_at,last_seen_at,inactive_reason
                ) VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    chat_type=excluded.chat_type,active=excluded.active,source=excluded.source,
                    title=CASE WHEN excluded.title<>'' THEN excluded.title ELSE broadcast_recipients.title END,
                    username=CASE WHEN excluded.username<>'' THEN excluded.username ELSE broadcast_recipients.username END,
                    last_seen_at=excluded.last_seen_at,
                    inactive_reason=CASE WHEN excluded.active=1 THEN NULL
                                         ELSE COALESCE(excluded.inactive_reason,broadcast_recipients.inactive_reason) END
                """,
                (chat_id,chat_type,1 if active else 0,str(source or "interaction")[:64],
                 str(title or "")[:160],str(username or "").lstrip("@")[:64],now,now,
                 str(inactive_reason)[:160] if inactive_reason else None),
            )
        return True

    def seed_broadcast_recipients_from_existing_registry(self) -> dict[str, int]:
        """Backfill recipients from previously recorded private users and bot memberships."""
        with self.connection:
            private = self.connection.execute(
                """
                INSERT OR IGNORE INTO broadcast_recipients(
                    chat_id,chat_type,active,source,title,username,first_seen_at,last_seen_at
                )
                SELECT telegram_user_id,'private',1,'legacy_private_registry','',
                       telegram_username,first_seen_at,last_seen_at
                FROM user_registry WHERE telegram_user_id>0 AND private_messages>0
                """
            )
            groups = self.connection.execute(
                """
                INSERT OR IGNORE INTO broadcast_recipients(
                    chat_id,chat_type,active,source,title,username,first_seen_at,last_seen_at,inactive_reason
                )
                SELECT chat_id,chat_type,active,'legacy_membership_registry',title,username,
                       first_seen_at,last_seen_at,
                       CASE WHEN active=0 THEN 'previously_inactive' ELSE NULL END
                FROM usage_entities
                WHERE chat_type IN ('group','supergroup') AND chat_id IS NOT NULL AND chat_id<>0
                """
            )
        return {"private": int(private.rowcount), "groups": int(groups.rowcount)}

    def seed_new_year_broadcast_campaign(self, campaign_key: str, scheduled_at: float) -> bool:
        """Create a durable one-time campaign without resetting existing delivery state."""
        key = str(campaign_key or "").strip()
        if not key:
            raise ValueError("campaign_key is required")
        with self.connection:
            cursor = self.connection.execute(
                """
                INSERT OR IGNORE INTO broadcast_campaigns(campaign_key,scheduled_at,status,created_at)
                VALUES(?,?,'scheduled',?)
                """,
                (key,float(scheduled_at),time.time()),
            )
        return cursor.rowcount == 1

    def get_broadcast_campaign(self, campaign_key: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM broadcast_campaigns WHERE campaign_key=?",(str(campaign_key),)
        ).fetchone()
        return dict(row) if row else None

    def prepare_broadcast_campaign_targets(self, campaign_key: str) -> int:
        """Freeze the active recipient snapshot once so retries cannot duplicate targets."""
        key, now = str(campaign_key), time.time()
        with self.connection:
            campaign = self.connection.execute(
                "SELECT targets_prepared_at FROM broadcast_campaigns WHERE campaign_key=?",(key,)
            ).fetchone()
            if campaign is None:
                raise ValueError("Broadcast campaign has not been seeded")
            if campaign["targets_prepared_at"] is not None:
                return 0
            self.connection.execute(
                """
                INSERT OR IGNORE INTO broadcast_deliveries(campaign_key,chat_id,status,updated_at)
                SELECT ?,chat_id,'pending',? FROM broadcast_recipients
                WHERE active=1 ORDER BY chat_type,chat_id
                """,(key,now)
            )
            self.connection.execute(
                """
                UPDATE broadcast_campaigns
                SET targets_prepared_at=?,status='running',started_at=COALESCE(started_at,?)
                WHERE campaign_key=? AND targets_prepared_at IS NULL
                """,(now,now,key)
            )
            count = self.connection.execute(
                "SELECT COUNT(*) FROM broadcast_deliveries WHERE campaign_key=?",(key,)
            ).fetchone()[0]
        return int(count)

    def list_due_broadcast_deliveries(self, campaign_key: str, *, now: float | None = None) -> list[dict[str, Any]]:
        current = time.time() if now is None else float(now)
        rows = self.connection.execute(
            """
            SELECT d.chat_id,d.status,d.attempts,d.retry_after,r.chat_type,r.title,r.username
            FROM broadcast_deliveries d JOIN broadcast_recipients r ON r.chat_id=d.chat_id
            WHERE d.campaign_key=? AND d.status IN ('pending','photo_sent') AND d.retry_after<=?
            ORDER BY CASE r.chat_type WHEN 'private' THEN 0 ELSE 1 END,d.chat_id
            """,(str(campaign_key),current)
        ).fetchall()
        return [dict(row) for row in rows]

    def get_broadcast_delivery_summary(self, campaign_key: str) -> dict[str, int]:
        rows = self.connection.execute(
            "SELECT status,COUNT(*) AS amount FROM broadcast_deliveries WHERE campaign_key=? GROUP BY status",
            (str(campaign_key),)
        ).fetchall()
        result = {"total":0,"pending":0,"photo_sent":0,"complete":0,"failed":0}
        for row in rows:
            status,amount = str(row["status"]),int(row["amount"])
            result[status] = amount
            result["total"] += amount
        return result

    def mark_broadcast_photo_sent(
        self, campaign_key: str, chat_id: int, *, next_part_delay: float = 0.0
    ) -> None:
        now = time.time()
        retry_after = now + max(0.0, float(next_part_delay))
        with self.connection:
            self.connection.execute(
                """
                UPDATE broadcast_deliveries SET status='photo_sent',photo_sent_at=?,retry_after=?,
                    updated_at=?,last_error=NULL
                WHERE campaign_key=? AND chat_id=? AND status='pending'
                """,(now,retry_after,now,str(campaign_key),int(chat_id))
            )

    def mark_broadcast_delivery_complete(self, campaign_key: str, chat_id: int) -> None:
        now = time.time()
        with self.connection:
            self.connection.execute(
                """
                UPDATE broadcast_deliveries SET status='complete',completed_at=?,retry_after=0,
                    updated_at=?,last_error=NULL
                WHERE campaign_key=? AND chat_id=? AND status IN ('pending','photo_sent')
                """,(now,now,str(campaign_key),int(chat_id))
            )

    def retry_broadcast_delivery(self, campaign_key: str, chat_id: int, *, retry_after: float, error: str) -> None:
        with self.connection:
            self.connection.execute(
                """
                UPDATE broadcast_deliveries SET attempts=attempts+1,retry_after=?,updated_at=?,last_error=?
                WHERE campaign_key=? AND chat_id=? AND status IN ('pending','photo_sent')
                """,(float(retry_after),time.time(),str(error or "temporary_error")[:240],
                     str(campaign_key),int(chat_id))
            )

    def fail_broadcast_delivery(self, campaign_key: str, chat_id: int, *, error: str) -> None:
        with self.connection:
            self.connection.execute(
                """
                UPDATE broadcast_deliveries SET status='failed',attempts=attempts+1,retry_after=0,
                    updated_at=?,last_error=?
                WHERE campaign_key=? AND chat_id=? AND status IN ('pending','photo_sent')
                """,(time.time(),str(error or "delivery_failed")[:240],str(campaign_key),int(chat_id))
            )

    def deactivate_broadcast_recipient(self, chat_id: int, *, reason: str) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE broadcast_recipients SET active=0,inactive_reason=?,last_seen_at=? WHERE chat_id=?",
                (str(reason or "inactive")[:160],time.time(),int(chat_id))
            )

    def complete_broadcast_campaign(self, campaign_key: str) -> None:
        with self.connection:
            self.connection.execute(
                """
                UPDATE broadcast_campaigns SET status='completed',completed_at=?
                WHERE campaign_key=? AND targets_prepared_at IS NOT NULL
                """,(time.time(),str(campaign_key))
            )

    def get_usage_summary(self, days: int = 7) -> dict[str, Any]:
        """Return lifetime and recent totals plus named groups; never expose private IDs."""
        window = max(1, min(90, int(days)))
        since = time.strftime("%Y-%m-%d", time.gmtime(time.time() - window * 86400))

        def totals(where: str = "", params: tuple = ()) -> dict[str, int]:
            rows = self.connection.execute(
                f"""
                SELECT event,chat_type,SUM(count) AS total
                FROM usage_daily {where}
                GROUP BY event,chat_type
                """,
                params,
            ).fetchall()
            values = {
                "private_requests": 0,
                "group_requests": 0,
                "replies": 0,
                "membership_changes": 0,
            }
            for row in rows:
                event = str(row["event"])
                chat_type = str(row["chat_type"])
                count = int(row["total"] or 0)
                if event == "private_message_received" and chat_type == "private":
                    values["private_requests"] += count
                elif event == "group_interaction_received" and chat_type in {"group", "supergroup"}:
                    values["group_requests"] += count
                elif event == "reply_sent":
                    values["replies"] += count
                elif event == "group_membership":
                    values["membership_changes"] += count
            values["requests"] = values["private_requests"] + values["group_requests"]
            return values

        lifetime = totals()
        recent = totals("WHERE day>=?", (since,))
        group_counts = self.connection.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN active=1 THEN 1 ELSE 0 END) AS active,
                SUM(CASE WHEN active=1 AND last_seen_at>=? THEN 1 ELSE 0 END) AS seen_recently
            FROM usage_entities
            WHERE chat_type IN ('group','supergroup')
            """,
            (time.time() - window * 86400,),
        ).fetchone()
        private_users = self.connection.execute(
            "SELECT COUNT(*) AS total FROM usage_entities WHERE chat_type='private'"
        ).fetchone()
        top_groups = self.connection.execute(
            """
            SELECT
                e.chat_id,e.title,e.username,
                SUM(CASE WHEN d.event='group_interaction_received' THEN d.count ELSE 0 END) AS requests,
                SUM(CASE WHEN d.event='reply_sent' THEN d.count ELSE 0 END) AS replies
            FROM usage_entities e
            LEFT JOIN usage_daily d
              ON d.chat_type=e.chat_type AND d.entity_ref=e.entity_ref AND d.day>=?
            WHERE e.chat_type IN ('group','supergroup')
            GROUP BY e.chat_type,e.entity_ref
            HAVING requests>0 OR replies>0
            ORDER BY requests+replies DESC,e.last_seen_at DESC
            LIMIT 10
            """,
            (since,),
        ).fetchall()
        return {
            "days": window,
            "since": since,
            "groups_total": int(group_counts["total"] or 0),
            "groups_active": int(group_counts["active"] or 0),
            "groups_seen_recently": int(group_counts["seen_recently"] or 0),
            "private_users": int(private_users["total"] or 0),
            "lifetime": lifetime,
            "recent": recent,
            "top_groups": [dict(row) for row in top_groups],
        }

    def get_chat_media_settings(self, chat_id: int) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT stickers_enabled,sticker_chance FROM chat_media_settings WHERE chat_id=?",
            (int(chat_id),),
        ).fetchone()
        if not row:
            return {"stickers_enabled": True, "sticker_chance": 0.20}
        return {
            "stickers_enabled": bool(row["stickers_enabled"]),
            "sticker_chance": max(0.0, min(0.25, float(row["sticker_chance"]))),
        }

    def set_chat_media_settings(
        self,
        chat_id: int,
        *,
        stickers_enabled: bool | None = None,
        sticker_chance: float | None = None,
    ) -> dict[str, Any]:
        current = self.get_chat_media_settings(chat_id)
        enabled = current["stickers_enabled"] if stickers_enabled is None else bool(stickers_enabled)
        chance = current["sticker_chance"] if sticker_chance is None else max(0.0, min(0.25, float(sticker_chance)))
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO chat_media_settings(chat_id,stickers_enabled,sticker_chance,updated_at)
                VALUES(?,?,?,?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    stickers_enabled=excluded.stickers_enabled,
                    sticker_chance=excluded.sticker_chance,
                    updated_at=excluded.updated_at
                """,
                (int(chat_id), int(enabled), chance, time.time()),
            )
        return {"stickers_enabled": enabled, "sticker_chance": chance}

    def remember_chat_sticker(
        self,
        chat_id: int,
        file_id: str,
        emoji: str = "",
        set_name: str = "",
        *,
        limit: int = 80,
    ) -> None:
        sticker_id = str(file_id or "").strip()
        if not sticker_id:
            return
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO chat_stickers(chat_id,file_id,emoji,set_name,created_at)
                VALUES(?,?,?,?,?)
                ON CONFLICT(chat_id,file_id) DO UPDATE SET
                    emoji=excluded.emoji,set_name=excluded.set_name,created_at=excluded.created_at
                """,
                (int(chat_id), sticker_id, str(emoji or "")[:16], str(set_name or "")[:100], time.time()),
            )
            self.connection.execute(
                """
                DELETE FROM chat_stickers
                WHERE chat_id=? AND id NOT IN (
                    SELECT id FROM chat_stickers
                    WHERE chat_id=? ORDER BY created_at DESC,id DESC LIMIT ?
                )
                """,
                (int(chat_id), int(chat_id), max(1, min(200, int(limit)))),
            )

    def list_chat_stickers(
        self, chat_id: int, preferred_emojis: tuple[str, ...] | list[str] = ()
    ) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT file_id,emoji,set_name FROM chat_stickers WHERE chat_id=? ORDER BY created_at DESC",
            (int(chat_id),),
        ).fetchall()
        stickers = [dict(row) for row in rows]
        preferred = set(preferred_emojis or ())
        matching = [item for item in stickers if item.get("emoji") in preferred]
        return matching or stickers

    def upsert_game_calendar_item(self, item: dict[str, Any]) -> bool:
        required = ("item_key", "source_id", "title", "item_type", "starts_at", "ends_at", "confidence")
        if any(not str(item.get(key) or "").strip() for key in required):
            raise ValueError("Calendar item is missing required provenance or date fields.")
        if item["item_type"] not in {"ranking", "event"}:
            raise ValueError("Unknown calendar item type.")
        if item["confidence"] not in {"confirmed", "forecast", "community"}:
            raise ValueError("Unknown calendar confidence.")
        now = time.time()
        matching_event = self.connection.execute(
            """
            SELECT item_key,confidence FROM game_calendar_items
            WHERE active=1 AND lower(title)=lower(?) AND starts_at=? AND ends_at=? AND item_type=?
            ORDER BY CASE confidence
                WHEN 'confirmed' THEN 3 WHEN 'forecast' THEN 2 ELSE 1 END DESC
            LIMIT 1
            """,
            (
                str(item["title"]), str(item["starts_at"]), str(item["ends_at"]),
                str(item["item_type"]),
            ),
        ).fetchone()
        if matching_event:
            trust_rank = {"community": 1, "forecast": 2, "confirmed": 3}
            if trust_rank[item["confidence"]] >= trust_rank[str(matching_event["confidence"])]:
                with self.connection:
                    self.connection.execute(
                        """
                        UPDATE game_calendar_items
                        SET source_id=?,source_url=?,confidence=?,published_at=?,updated_at=?
                        WHERE item_key=?
                        """,
                        (
                            str(item["source_id"]), str(item["source_url"]),
                            str(item["confidence"]),
                            str(item.get("published_at") or "") or None,
                            now, str(matching_event["item_key"]),
                        ),
                    )
            return False
        existing = self.connection.execute(
            "SELECT 1 FROM game_calendar_items WHERE item_key=?",
            (str(item["item_key"]),),
        ).fetchone()
        with self.connection:
            self.connection.execute(
                """
                UPDATE game_calendar_items SET active=0,updated_at=?
                WHERE source_id=? AND lower(title)=lower(?) AND active=1 AND item_key<>?
                """,
                (now, str(item["source_id"]), str(item["title"]), str(item["item_key"])),
            )
            self.connection.execute(
                """
                INSERT INTO game_calendar_items(
                    item_key,source_id,source_url,title,item_type,starts_at,ends_at,
                    confidence,published_at,active,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,1,?)
                ON CONFLICT(item_key) DO UPDATE SET
                    source_url=excluded.source_url,
                    title=excluded.title,
                    starts_at=excluded.starts_at,
                    ends_at=excluded.ends_at,
                    confidence=excluded.confidence,
                    published_at=excluded.published_at,
                    active=1,
                    updated_at=excluded.updated_at
                """,
                (
                    str(item["item_key"]),str(item["source_id"]),str(item["source_url"]),
                    str(item["title"])[:180],str(item["item_type"]),str(item["starts_at"]),
                    str(item["ends_at"]),str(item["confidence"]),
                    str(item.get("published_at") or "") or None,now,
                ),
            )
            return existing is None

    def list_game_calendar_items(self, limit: int = 50) -> list[dict[str, Any]]:
        now = datetime.now(ZoneInfo("Europe/Moscow")) - timedelta(minutes=3)
        rows = self.connection.execute(
            """
            SELECT * FROM game_calendar_items
            WHERE active=1 AND ends_at>=?
            ORDER BY starts_at ASC
            LIMIT ?
            """,
            (now.isoformat(), max(1, min(200, int(limit)))),
        ).fetchall()
        return [dict(row) for row in rows]


    def claim_community_feed_post(
        self,
        source_id: str,
        post_id: int,
        content_hash: str,
        published_at: str | None = None,
        *,
        candidate: dict[str, Any] | None = None,
    ) -> bool:
        """Acquire a durable processing lease and retain sanitized input while retries remain."""
        source = str(source_id or "").strip()
        digest = str(content_hash or "").strip()
        if not source or not digest:
            return False
        now = time.time()
        candidate_json = (
            json.dumps(candidate, ensure_ascii=False, separators=(",", ":"))
            if isinstance(candidate, dict) else None
        )
        with self.connection:
            previous = self.connection.execute(
                "SELECT content_hash,status,lease_until,retry_after,attempts "
                "FROM community_feed_posts WHERE source_id=? AND post_id=?",
                (source, int(post_id)),
            ).fetchone()
            same_content = bool(previous and str(previous["content_hash"]) == digest)
            if same_content and str(previous["status"]) == "completed":
                self.connection.execute(
                    "UPDATE community_feed_posts SET checked_at=? WHERE source_id=? AND post_id=?",
                    (now, source, int(post_id)),
                )
                return False
            if same_content and str(previous["status"]) == "processing" and float(previous["lease_until"] or 0) > now:
                return False
            if same_content and float(previous["retry_after"] or 0) > now:
                return False
            attempts = int(previous["attempts"] or 0) + 1 if same_content else 1
            self.connection.execute(
                """
                INSERT INTO community_feed_posts(
                    source_id,post_id,content_hash,published_at,checked_at,
                    status,lease_until,attempts,retry_after,last_error,candidate_json
                ) VALUES(?,?,?,?,?,'processing',?,?,0,NULL,?)
                ON CONFLICT(source_id,post_id) DO UPDATE SET
                    content_hash=excluded.content_hash,
                    published_at=excluded.published_at,
                    checked_at=excluded.checked_at,
                    status='processing',
                    lease_until=excluded.lease_until,
                    attempts=excluded.attempts,
                    retry_after=0,
                    last_error=NULL,
                    candidate_json=COALESCE(excluded.candidate_json,community_feed_posts.candidate_json)
                """,
                (
                    source, int(post_id), digest, str(published_at or "") or None,
                    now, now + 300, attempts, candidate_json,
                ),
            )
        return True

    def complete_community_feed_post(
        self, source_id: str, post_id: int, content_hash: str
    ) -> None:
        with self.connection:
            self.connection.execute(
                """
                UPDATE community_feed_posts
                SET status='completed',lease_until=0,retry_after=0,last_error=NULL,
                    candidate_json=NULL,checked_at=?
                WHERE source_id=? AND post_id=? AND content_hash=? AND status='processing'
                """,
                (time.time(), str(source_id), int(post_id), str(content_hash)),
            )

    def list_due_community_feed_posts(self, *, limit: int = 20) -> list[dict[str, Any]]:
        """Return persisted retry inputs whose backoff expired, oldest failure first."""
        rows = self.connection.execute(
            """
            SELECT source_id,post_id,content_hash,published_at,attempts,last_error,candidate_json
            FROM community_feed_posts
            WHERE status='pending' AND retry_after<=? AND candidate_json IS NOT NULL
            ORDER BY retry_after ASC,checked_at ASC
            LIMIT ?
            """,
            (time.time(), max(1, min(100, int(limit)))),
        ).fetchall()
        results = []
        for raw in rows:
            item = dict(raw)
            try:
                candidate = json.loads(str(item.pop("candidate_json") or ""))
            except (TypeError, ValueError):
                continue
            if not isinstance(candidate, dict):
                continue
            item["candidate"] = candidate
            results.append(item)
        return results

    def fail_community_feed_post(
        self, source_id: str, post_id: int, content_hash: str, *, error: str
    ) -> None:
        with self.connection:
            row = self.connection.execute(
                "SELECT attempts FROM community_feed_posts "
                "WHERE source_id=? AND post_id=? AND content_hash=?",
                (str(source_id), int(post_id), str(content_hash)),
            ).fetchone()
            attempts = int(row["attempts"] or 1) if row else 1
            retry_delay = min(3600, 60 * (2 ** min(6, max(0, attempts - 1))))
            self.connection.execute(
                """
                UPDATE community_feed_posts
                SET status='pending',lease_until=0,retry_after=?,
                    last_error=?,checked_at=?
                WHERE source_id=? AND post_id=? AND content_hash=?
                """,
                (
                    time.time() + retry_delay, str(error or "unknown")[:120], time.time(),
                    str(source_id), int(post_id), str(content_hash),
                ),
            )


    def replace_game_ranking_forecasts(
        self,
        source_id: str,
        source_url: str,
        published_at: str | None,
        forecasts: list[dict[str, Any]],
    ) -> bool:
        """Replace one source's current ordered forecast without inventing event dates."""
        source = str(source_id or "").strip()
        normalized = [
            {
                "position": max(1, min(99, int(item.get("position") or index))),
                "title": str(item.get("title") or "").strip()[:180],
            }
            for index, item in enumerate(forecasts, start=1)
            if str(item.get("title") or "").strip()
        ][:20]
        if not source or not normalized:
            return False
        source_url = str(source_url or "")[:500]
        published = str(published_at or "") or None
        existing = self.list_game_ranking_forecasts(source_id=source, limit=30)
        current_signature = sorted(
            (int(item["position"]), str(item["title"])) for item in existing
        )
        next_signature = sorted(
            (int(item["position"]), str(item["title"])) for item in normalized
        )
        changed = current_signature != next_signature
        now = time.time()
        with self.connection:
            # Even an unchanged rotation refreshes its publication time and source
            # link so it does not expire while the channel keeps reaffirming it.
            self.connection.execute(
                "UPDATE game_ranking_forecasts SET active=0,updated_at=? WHERE source_id=? AND active=1",
                (now, source),
            )
            for item in normalized:
                self.connection.execute(
                    """
                    INSERT INTO game_ranking_forecasts(
                        source_id,position,title,source_url,published_at,active,updated_at
                    ) VALUES(?,?,?,?,?,1,?)
                    ON CONFLICT(source_id,position) DO UPDATE SET
                        title=excluded.title,
                        source_url=excluded.source_url,
                        published_at=excluded.published_at,
                        active=1,
                        updated_at=excluded.updated_at
                    """,
                    (
                        source, item["position"], item["title"], source_url,
                        published, now,
                    ),
                )
        return changed

    def list_game_ranking_forecasts(
        self, *, source_id: str | None = None, limit: int = 40
    ) -> list[dict[str, Any]]:
        from datetime import timedelta
        tz = ZoneInfo("Europe/Moscow")
        cutoff = datetime.now(tz) - timedelta(days=21)
        query = """
            SELECT source_id,position,title,source_url,published_at,updated_at
            FROM game_ranking_forecasts WHERE active=1
        """
        params: list[Any] = []
        if source_id:
            query += " AND source_id=?"
            params.append(str(source_id))
        rows = self.connection.execute(query, tuple(params)).fetchall()
        current: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            try:
                published = datetime.fromisoformat(str(item.get("published_at") or ""))
                if published.tzinfo is None:
                    published = published.replace(tzinfo=tz)
                else:
                    published = published.astimezone(tz)
            except ValueError:
                continue
            if published < cutoff:
                continue
            item["published_at"] = published.isoformat()
            current.append(item)
        current.sort(
            key=lambda item: (str(item["source_id"]), int(item["position"]))
        )
        return current[:max(1, min(200, int(limit)))]


    def replace_game_event_forecasts(
        self,
        source_id: str,
        source_url: str,
        published_at: str | None,
        forecasts: list[dict[str, Any]],
    ) -> bool:
        """Replace one source's current date-only event forecasts."""
        source = str(source_id or "").strip()
        normalized = [
            {
                "title": str(item.get("title") or "").strip()[:180],
                "expected_date": str(item.get("expected_date") or "").strip(),
                "confidence": str(item.get("confidence") or "community"),
            }
            for item in forecasts
            if str(item.get("title") or "").strip()
            and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(item.get("expected_date") or ""))
            and str(item.get("confidence") or "community") in {"confirmed", "community"}
        ][:20]
        if not source or not normalized:
            return False
        now = time.time()
        changed = False
        with self.connection:
            for item in normalized:
                existing = self.connection.execute(
                    """
                    SELECT expected_date,confidence FROM game_event_forecasts
                    WHERE source_id=? AND title=?
                    """,
                    (source, item["title"]),
                ).fetchone()
                same_forecast = bool(
                    existing
                    and str(existing["expected_date"]) == item["expected_date"]
                    and str(existing["confidence"]) == item["confidence"]
                )
                if not same_forecast:
                    changed = True
                self.connection.execute(
                    """
                    INSERT INTO game_event_forecasts(
                        source_id,title,expected_date,source_url,published_at,
                        confidence,active,updated_at
                    ) VALUES(?,?,?,?,?,?,1,?)
                    ON CONFLICT(source_id,title) DO UPDATE SET
                        expected_date=excluded.expected_date,
                        source_url=excluded.source_url,
                        published_at=excluded.published_at,
                        confidence=excluded.confidence,
                        active=1,
                        updated_at=excluded.updated_at
                    """,
                    (
                        source, item["title"], item["expected_date"],
                        str(source_url or "")[:500], str(published_at or "") or None,
                        item["confidence"], now,
                    ),
                )
        return changed

    def list_game_event_forecasts(
        self, *, source_id: str | None = None, limit: int = 40,
        today: str | None = None,
    ) -> list[dict[str, Any]]:
        # Explicit date injection keeps calendar tests deterministic across real days.
        today = str(today or datetime.now(ZoneInfo("Europe/Moscow")).date().isoformat())
        query = """
            SELECT source_id,title,expected_date,source_url,published_at,confidence
            FROM game_event_forecasts
            WHERE active=1 AND expected_date>=?
        """
        params: list[Any] = [today]
        if source_id:
            query += " AND source_id=?"
            params.append(str(source_id))
        query += " ORDER BY expected_date,source_id,title LIMIT ?"
        params.append(max(1, min(200, int(limit))))
        rows = self.connection.execute(query, tuple(params)).fetchall()
        return [dict(row) for row in rows]

    def prune_guide_documents(self, namespace: str, active_sources: set[str]) -> int:
        """Remove stale guide rows for one ingestion root, never touching other sources."""
        prefix = f"{namespace}:"
        rows = self.connection.execute(
            "SELECT id,source FROM knowledge_documents WHERE category='guide'"
        ).fetchall()
        stale_ids = [
            int(row["id"])
            for row in rows
            if str(row["source"] or "").startswith(prefix)
            and str(row["source"] or "") not in active_sources
        ]
        if not stale_ids:
            return 0
        with self.connection:
            for doc_id in stale_ids:
                self.connection.execute("DELETE FROM knowledge_fts WHERE rowid=?", (doc_id,))
                self.connection.execute(
                    "DELETE FROM knowledge_documents WHERE id=? AND category='guide'",
                    (doc_id,),
                )
        return len(stale_ids)

    def index_document(self, title: str, body: str, source: str, category: str = "guide") -> None:
        existing = self.connection.execute(
            "SELECT id FROM knowledge_documents WHERE source=? AND title=?", (source, title)
        ).fetchone()
        if existing:
            doc_id = int(existing["id"])
            self.connection.execute("DELETE FROM knowledge_fts WHERE rowid=?", (doc_id,))
            self.connection.execute(
                "UPDATE knowledge_documents SET body=?,category=?,updated_at=? WHERE id=?",
                (body, category, time.time(), doc_id),
            )
        else:
            cursor = self.connection.execute(
                "INSERT INTO knowledge_documents(title,body,source,category,updated_at) VALUES(?,?,?,?,?)",
                (title, body, source, category, time.time()),
            )
            doc_id = int(cursor.lastrowid)
        self.connection.execute(
            "INSERT INTO knowledge_fts(rowid,title,body,source,category) VALUES(?,?,?,?,?)",
            (doc_id, title, body, source, category),
        )
        self.connection.commit()

    def search_documents(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        import re

        terms = re.findall(r"[\w-]+", query.lower(), flags=re.UNICODE)[:10]
        if not terms:
            return []
        expression = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)
        try:
            rows = self.connection.execute(
                """
                SELECT d.title,d.body,d.source,d.category,d.updated_at
                FROM knowledge_fts f JOIN knowledge_documents d ON d.id=f.rowid
                WHERE knowledge_fts MATCH ?
                ORDER BY bm25(knowledge_fts) LIMIT ?
                """,
                (expression, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
        if rows:
            return [dict(row) for row in rows]
        like = "%" + "%".join(terms[:3]) + "%"
        rows = self.connection.execute(
            "SELECT title,body,source,category,updated_at FROM knowledge_documents "
            "WHERE lower(title || ' ' || body) LIKE ? ORDER BY updated_at DESC LIMIT ?",
            (like, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    def list_sources(self, limit: int = 30) -> list[str]:
        rows = self.connection.execute(
            "SELECT DISTINCT source FROM knowledge_documents ORDER BY source LIMIT ?", (limit,)
        ).fetchall()
        return [str(row["source"]) for row in rows]


    def get_sync_source_state(self, source_id: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM sync_sources WHERE source_id=?", (source_id,)
        ).fetchone()
        return dict(row) if row else None

    def update_sync_source_state(
        self,
        source_id: str,
        url: str,
        *,
        etag: str | None = None,
        last_modified: str | None = None,
        content_hash: str | None = None,
        status: str = "checked",
        error: str | None = None,
        checked_at: float | None = None,
    ) -> None:
        now = time.time() if checked_at is None else float(checked_at)
        self.connection.execute(
            """
            INSERT INTO sync_sources(
                source_id,url,etag,last_modified,last_content_hash,
                last_checked_at,last_status,last_error,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?)
            ON CONFLICT(source_id) DO UPDATE SET
                url=excluded.url,
                etag=COALESCE(excluded.etag,sync_sources.etag),
                last_modified=COALESCE(excluded.last_modified,sync_sources.last_modified),
                last_content_hash=COALESCE(excluded.last_content_hash,sync_sources.last_content_hash),
                last_checked_at=excluded.last_checked_at,
                last_status=excluded.last_status,
                last_error=excluded.last_error,
                updated_at=excluded.updated_at
            """,
            (source_id, url, etag, last_modified, content_hash, now, status, error, now),
        )
        self.connection.commit()

    def stage_knowledge_candidate(
        self,
        *,
        source_id: str,
        source_url: str,
        title: str,
        body: str,
        content_hash: str,
        source_type: str,
        trust: str,
        published_at: str | None = None,
        fetched_at: float | None = None,
    ) -> tuple[int, bool]:
        fetched = time.time() if fetched_at is None else float(fetched_at)
        cursor = self.connection.execute(
            """
            INSERT OR IGNORE INTO knowledge_candidates(
                source_id,source_url,title,body,content_hash,source_type,trust,
                published_at,fetched_at,status
            ) VALUES(?,?,?,?,?,?,?,?,?,'pending')
            """,
            (
                source_id, source_url, title[:300], body[:200_000], content_hash,
                source_type[:80], trust[:80], published_at, fetched,
            ),
        )
        candidate_id = int(cursor.lastrowid or 0)
        created = cursor.rowcount == 1
        if not created:
            row = self.connection.execute(
                "SELECT id FROM knowledge_candidates WHERE source_id=? AND content_hash=?",
                (source_id, content_hash),
            ).fetchone()
            candidate_id = int(row["id"]) if row else 0
        self.connection.commit()
        return candidate_id, created

    def update_pending_knowledge_candidate_body(
        self, candidate_id: int, body: str, *, fetched_at: float | None = None
    ) -> bool:
        """Refresh a pending candidate after a successful retry without touching reviewed rows."""
        with self.connection:
            cursor = self.connection.execute(
                "UPDATE knowledge_candidates SET body=?,fetched_at=? "
                "WHERE id=? AND status='pending'",
                (
                    str(body or "")[:200_000],
                    time.time() if fetched_at is None else float(fetched_at),
                    int(candidate_id),
                ),
            )
            return cursor.rowcount == 1

    def get_knowledge_candidate(self, candidate_id: int) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM knowledge_candidates WHERE id=?", (candidate_id,)
        ).fetchone()
        return dict(row) if row else None

    def list_knowledge_candidates(
        self, *, status: str = "pending", limit: int = 20
    ) -> list[dict[str, Any]]:
        if status not in {"pending", "approved", "rejected"}:
            raise ValueError("Invalid candidate status")
        rows = self.connection.execute(
            "SELECT id,source_id,source_url,title,source_type,trust,published_at,"
            "fetched_at,status FROM knowledge_candidates WHERE status=? "
            "ORDER BY fetched_at DESC,id DESC LIMIT ?",
            (status, max(1, min(int(limit), 100))),
        ).fetchall()
        return [dict(row) for row in rows]

    def review_knowledge_candidate(
        self, candidate_id: int, *, approved: bool, reviewer_id: int
    ) -> dict[str, Any] | None:
        """Atomically approve a candidate, index it and preserve an immutable version."""
        now = time.time()
        status = "approved" if approved else "rejected"
        with self.connection:
            row = self.connection.execute(
                "SELECT * FROM knowledge_candidates WHERE id=?", (candidate_id,)
            ).fetchone()
            if not row or row["status"] != "pending":
                return None
            candidate = dict(row)
            if approved:
                latest = self.connection.execute(
                    "SELECT fetched_at,version_number FROM knowledge_versions "
                    "WHERE source_id=? ORDER BY version_number DESC LIMIT 1",
                    (candidate["source_id"],),
                ).fetchone()
                if latest and float(latest["fetched_at"]) > float(candidate["fetched_at"]):
                    # Never let an older pending page overwrite a newer approved revision.
                    candidate["stale"] = True
                    candidate["latest_version_number"] = int(latest["version_number"])
                    # Close the stale review item so it cannot remain in the
                    # pending queue forever or be retried accidentally.
                    self.connection.execute(
                        "UPDATE knowledge_candidates SET status='rejected',reviewed_by=?,reviewed_at=? "
                        "WHERE id=? AND status='pending'",
                        (reviewer_id, now, candidate_id),
                    )
                    candidate["status"] = "rejected"
                    candidate["reviewed_by"] = reviewer_id
                    candidate["reviewed_at"] = now
                    return candidate
                version_row = self.connection.execute(
                    "SELECT COALESCE(MAX(version_number),0)+1 AS next_version "
                    "FROM knowledge_versions WHERE source_id=?",
                    (candidate["source_id"],),
                ).fetchone()
                version_number = int(version_row["next_version"])
                index_source = f"external:{candidate['source_id']}"
                # One current search document per source. A changed page title must
                # update the existing row rather than leave an obsolete title/body searchable.
                document = self.connection.execute(
                    "SELECT id FROM knowledge_documents WHERE source=? ORDER BY id LIMIT 1",
                    (index_source,),
                ).fetchone()
                category = f"external:{candidate['source_type']}"
                if document:
                    document_id = int(document["id"])
                    self.connection.execute(
                        "DELETE FROM knowledge_fts WHERE rowid=?", (document_id,)
                    )
                    self.connection.execute(
                        "UPDATE knowledge_documents SET title=?,body=?,category=?,updated_at=? WHERE id=?",
                        (candidate["title"], candidate["body"], category, now, document_id),
                    )
                else:
                    cursor = self.connection.execute(
                        "INSERT INTO knowledge_documents(title,body,source,category,updated_at) "
                        "VALUES(?,?,?,?,?)",
                        (
                            candidate["title"], candidate["body"], index_source,
                            category, now,
                        ),
                    )
                    document_id = int(cursor.lastrowid)
                self.connection.execute(
                    "INSERT INTO knowledge_fts(rowid,title,body,source,category) VALUES(?,?,?,?,?)",
                    (
                        document_id, candidate["title"], candidate["body"],
                        index_source, category,
                    ),
                )
                self.connection.execute(
                    """
                    INSERT INTO knowledge_versions(
                        source_id,source_url,title,version_number,content_hash,body,
                        source_type,trust,published_at,fetched_at,approved_at,approved_by
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        candidate["source_id"], candidate["source_url"], candidate["title"],
                        version_number, candidate["content_hash"], candidate["body"],
                        candidate["source_type"], candidate["trust"], candidate["published_at"],
                        candidate["fetched_at"], now, reviewer_id,
                    ),
                )
                self.connection.execute(
                    "UPDATE sync_sources SET last_content_hash=?,updated_at=? WHERE source_id=?",
                    (candidate["content_hash"], now, candidate["source_id"]),
                )
                candidate["version_number"] = version_number
            self.connection.execute(
                "UPDATE knowledge_candidates SET status=?,reviewed_by=?,reviewed_at=? WHERE id=?",
                (status, reviewer_id, now, candidate_id),
            )
            candidate["status"] = status
            candidate["reviewed_by"] = reviewer_id
            candidate["reviewed_at"] = now
            return candidate


    def count_knowledge_candidates(self, status: str | None = None) -> int:
        if status is None:
            row = self.connection.execute(
                "SELECT COUNT(*) AS count FROM knowledge_candidates"
            ).fetchone()
        else:
            if status not in {"pending", "approved", "rejected"}:
                raise ValueError("Invalid candidate status")
            row = self.connection.execute(
                "SELECT COUNT(*) AS count FROM knowledge_candidates WHERE status=?",
                (status,),
            ).fetchone()
        return int(row["count"])


    def get_latest_knowledge_version(self, source_id: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM knowledge_versions WHERE source_id=? "
            "ORDER BY version_number DESC LIMIT 1",
            (source_id,),
        ).fetchone()
        return dict(row) if row else None

    def list_knowledge_versions(self, limit: int = 20) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT id,source_id,source_url,title,version_number,source_type,trust,"
            "published_at,approved_at,approved_by FROM knowledge_versions "
            "ORDER BY approved_at DESC,id DESC LIMIT ?",
            (max(1, min(int(limit), 100)),),
        ).fetchall()
        return [dict(row) for row in rows]

    def close(self) -> None:
        self.connection.close()
