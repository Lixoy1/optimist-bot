"""SQLite persistence for NOCTURNE: chat context, private profiles and guide index."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from pathlib import Path
from typing import Any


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
            """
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
        """Purge stored Telegram group/supergroup history while preserving private chats."""
        with self.connection:
            cursor = self.connection.execute("DELETE FROM messages WHERE chat_id < 0")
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
            self._mirror_external_candidate_to_core_v2(candidate, status)
            return candidate


    def _mirror_external_candidate_to_core_v2(
        self, candidate: dict[str, Any], status: str
    ) -> None:
        """Mirror reviewed web material into Core v2 provenance without promoting claims to facts."""
        exists = self.connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='knowledge_candidates_v2'"
        ).fetchone()
        if not exists:
            return

        import hashlib
        from datetime import datetime, timezone
        from urllib.parse import urlsplit

        from .core_v2.fact_store import add_evidence_snapshot, register_source

        source_id = str(candidate["source_id"])
        source_url = str(candidate["source_url"])
        source_type = str(candidate.get("source_type") or "unverified_web")
        fetched_at = float(candidate.get("fetched_at") or time.time())
        captured_at = datetime.fromtimestamp(
            fetched_at, tz=timezone.utc
        ).isoformat(timespec="seconds")
        digest = str(candidate["content_hash"])
        stable_key = hashlib.sha256(
            f"{source_id}:{digest}".encode("utf-8")
        ).hexdigest()
        evidence_id = "ev_web_" + stable_key[:24]
        core_candidate_id = "cand_web_" + stable_key[:24]
        host = (urlsplit(source_url).hostname or "").casefold()

        register_source(self.connection, {
            "source_id": source_id,
            "source_type": source_type,
            "title": str(candidate.get("title") or source_id),
            "url": source_url,
            "publisher": host or None,
            "url_status": "search_snippet_only",
            "access_status": "unknown",
            "retrieved_at": captured_at,
            "notes": "Источник найден автоматическим поиском NOCTURNE; поисковая выдержка не равна полной проверке страницы.",
            "metadata": {
                "trust": str(candidate.get("trust") or "unknown"),
                "published_at": candidate.get("published_at"),
                "legacy_candidate_id": int(candidate["id"]),
            },
        })
        add_evidence_snapshot(self.connection, {
            "evidence_id": evidence_id,
            "source_id": source_id,
            "source_url": source_url,
            "page_title": str(candidate.get("title") or source_id),
            "content_hash": digest,
            "captured_at": captured_at,
            "published_at": candidate.get("published_at"),
            "evidence_kind": "search_snippet",
            "excerpt": str(candidate.get("body") or "")[:3200],
            "locator": {"legacy_candidate_id": int(candidate["id"])},
            "review_status": "unreviewed",
            "notes": (
                "Human review controls inclusion in the searchable guide library. "
                "The search extract itself remains unreviewed as primary evidence."
            ),
        })
        payload = {
            "kind": "external_search_source",
            "legacy_candidate_id": int(candidate["id"]),
            "title": str(candidate.get("title") or ""),
            "url": source_url,
            "source_type": source_type,
            "trust": str(candidate.get("trust") or "unknown"),
            "published_at": candidate.get("published_at"),
            "content_hash": digest,
            "excerpt": str(candidate.get("body") or "")[:3200],
            "human_review": status,
            "fact_extraction": "not_performed",
        }
        self.connection.execute(
            """INSERT OR IGNORE INTO knowledge_candidates_v2(
                candidate_id,candidate_type,source_id,evidence_id,payload_json,
                status,submitted_at,reviewed_at,reviewer,review_note
            ) VALUES(?,'source_update',?,?,?,?,?,?,?,?)""",
            (
                core_candidate_id, source_id, evidence_id,
                json.dumps(payload, ensure_ascii=False, sort_keys=True),
                status, captured_at, captured_at, "legacy_admin_review",
                "Mirrored from the approved/rejected web-source review queue; no game fact auto-promoted.",
            ),
        )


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
