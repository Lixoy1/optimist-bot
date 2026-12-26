"""SQLite storage foundation for Optimist v3.

The module is standalone and is not connected to the production bot yet.
Legacy JSON imports are non-destructive and can be repeated safely.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping


SCHEMA_VERSION = 1
_ALLOWED_MEMORY_SCOPES = {
    "conversation_local",
    "group_shared",
    "user_private",
    "owner_creative",
}


class StorageError(RuntimeError):
    """Raised for storage and migration failures."""


class LegacyImportError(StorageError):
    """Raised when a legacy settings file cannot be imported safely."""


@dataclass(frozen=True, slots=True)
class MigrationReport:
    chat_settings: int
    chat_stats: int
    message_events: int
    sticker_assets: int


def _json_dump(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise StorageError(f"Value cannot be serialized as JSON: {type(exc).__name__}") from exc


def _json_load(value: str, *, fallback: Any = None) -> Any:
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return fallback


class SQLiteStore:
    """Thread-safe SQLite repository with explicit transactions and WAL mode."""

    def __init__(self, path: str | Path, *, timeout_seconds: float = 15.0):
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        try:
            self._connection = sqlite3.connect(
                str(self.path),
                timeout=timeout_seconds,
                isolation_level=None,
                check_same_thread=False,
            )
            self._connection.row_factory = sqlite3.Row
            self._connection.execute("PRAGMA journal_mode=WAL")
            self._connection.execute("PRAGMA synchronous=FULL")
            self._connection.execute("PRAGMA foreign_keys=ON")
            self._connection.execute("PRAGMA busy_timeout=15000")
            self._create_schema()
        except sqlite3.Error as exc:
            raise StorageError(f"Could not initialize SQLite storage: {type(exc).__name__}") from exc

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                self._connection.execute("BEGIN IMMEDIATE")
                yield self._connection
                self._connection.execute("COMMIT")
            except Exception:
                try:
                    self._connection.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise

    def _create_schema(self) -> None:
        statements = (
            """
            CREATE TABLE IF NOT EXISTS schema_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS chat_settings (
                chat_id TEXT PRIMARY KEY,
                settings_json TEXT NOT NULL,
                updated_at REAL NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS chat_stats (
                chat_id TEXT PRIMARY KEY,
                stats_json TEXT NOT NULL,
                updated_at REAL NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS message_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT NOT NULL,
                ts REAL NOT NULL,
                user_id INTEGER,
                payload_json TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_message_events_chat_ts
            ON message_events(chat_id, ts DESC, id DESC)
            """,
            """
            CREATE TABLE IF NOT EXISTS sticker_assets (
                chat_id TEXT NOT NULL,
                file_id TEXT NOT NULL,
                emoji TEXT NOT NULL DEFAULT '',
                set_name TEXT NOT NULL DEFAULT '',
                position INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(chat_id, file_id)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                settings_json TEXT NOT NULL,
                updated_at REAL NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS memory_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL,
                user_id INTEGER,
                owner_user_id INTEGER,
                chat_id TEXT,
                source TEXT NOT NULL DEFAULT '',
                text TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                CHECK(scope IN ('conversation_local', 'group_shared', 'user_private', 'owner_creative'))
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_memory_scope_user_chat
            ON memory_items(scope, user_id, chat_id, updated_at DESC)
            """,
            """
            CREATE TABLE IF NOT EXISTS creative_assets (
                id TEXT PRIMARY KEY,
                owner_user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                project TEXT NOT NULL DEFAULT '',
                kind TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                original_text TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 1,
                tags_json TEXT NOT NULL DEFAULT '[]',
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_creative_owner_updated
            ON creative_assets(owner_user_id, updated_at DESC)
            """,
            """
            CREATE TABLE IF NOT EXISTS scheduled_jobs (
                id TEXT PRIMARY KEY,
                chat_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                config_json TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                next_run_at REAL,
                updated_at REAL NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS usage_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at REAL NOT NULL,
                scope TEXT NOT NULL,
                user_id INTEGER,
                chat_id TEXT,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'unknown',
                request_id TEXT
            )
            """,
        )
        with self._transaction() as connection:
            for statement in statements:
                connection.execute(statement)
            row = connection.execute(
                "SELECT value FROM schema_meta WHERE key = 'schema_version'"
            ).fetchone()
            if row is None:
                connection.execute(
                    "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?)",
                    (str(SCHEMA_VERSION),),
                )
            elif int(row["value"]) > SCHEMA_VERSION:
                raise StorageError(
                    f"Database schema {row['value']} is newer than supported {SCHEMA_VERSION}"
                )

    @property
    def schema_version(self) -> int:
        with self._lock:
            row = self._connection.execute(
                "SELECT value FROM schema_meta WHERE key = 'schema_version'"
            ).fetchone()
            return int(row["value"]) if row else 0

    def save_chat_settings(self, chat_id: int | str, settings: Mapping[str, Any]) -> None:
        payload = _json_dump(dict(settings))
        now = time.time()
        with self._transaction() as connection:
            connection.execute(
                """
                INSERT INTO chat_settings(chat_id, settings_json, updated_at)
                VALUES(?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    settings_json=excluded.settings_json,
                    updated_at=excluded.updated_at
                """,
                (str(chat_id), payload, now),
            )

    def get_chat_settings(self, chat_id: int | str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT settings_json FROM chat_settings WHERE chat_id=?",
                (str(chat_id),),
            ).fetchone()
        if row is None:
            return None
        value = _json_load(row["settings_json"])
        return value if isinstance(value, dict) else None

    def save_chat_stats(self, chat_id: int | str, stats: Mapping[str, Any]) -> None:
        normalized = dict(stats)
        participants = normalized.get("participants")
        if isinstance(participants, set):
            normalized["participants"] = sorted(participants)
        payload = _json_dump(normalized)
        now = time.time()
        with self._transaction() as connection:
            connection.execute(
                """
                INSERT INTO chat_stats(chat_id, stats_json, updated_at)
                VALUES(?, ?, ?)
                ON CONFLICT(chat_id) DO UPDATE SET
                    stats_json=excluded.stats_json,
                    updated_at=excluded.updated_at
                """,
                (str(chat_id), payload, now),
            )

    def get_chat_stats(self, chat_id: int | str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT stats_json FROM chat_stats WHERE chat_id=?",
                (str(chat_id),),
            ).fetchone()
        if row is None:
            return None
        value = _json_load(row["stats_json"])
        return value if isinstance(value, dict) else None

    def replace_stickers(self, chat_id: int | str, stickers: list[Mapping[str, Any]]) -> None:
        with self._transaction() as connection:
            connection.execute("DELETE FROM sticker_assets WHERE chat_id=?", (str(chat_id),))
            for index, sticker in enumerate(stickers):
                file_id = str(sticker.get("file_id") or "").strip()
                if not file_id:
                    continue
                connection.execute(
                    """
                    INSERT INTO sticker_assets(chat_id, file_id, emoji, set_name, position)
                    VALUES(?, ?, ?, ?, ?)
                    """,
                    (
                        str(chat_id),
                        file_id,
                        str(sticker.get("emoji") or ""),
                        str(sticker.get("set_name") or ""),
                        index,
                    ),
                )

    def get_stickers(self, chat_id: int | str) -> list[dict[str, str]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT file_id, emoji, set_name
                FROM sticker_assets
                WHERE chat_id=?
                ORDER BY position ASC
                """,
                (str(chat_id),),
            ).fetchall()
        return [
            {
                "file_id": row["file_id"],
                "emoji": row["emoji"],
                "set_name": row["set_name"],
            }
            for row in rows
        ]

    def append_message(self, chat_id: int | str, message: Mapping[str, Any]) -> int:
        payload = dict(message)
        try:
            timestamp = float(payload.get("ts", time.time()))
        except (TypeError, ValueError):
            timestamp = time.time()
        user_id = payload.get("user_id")
        try:
            normalized_user_id = int(user_id) if user_id is not None else None
        except (TypeError, ValueError):
            normalized_user_id = None
        with self._transaction() as connection:
            cursor = connection.execute(
                """
                INSERT INTO message_events(chat_id, ts, user_id, payload_json)
                VALUES(?, ?, ?, ?)
                """,
                (str(chat_id), timestamp, normalized_user_id, _json_dump(payload)),
            )
            return int(cursor.lastrowid)

    def get_recent_messages(
        self,
        chat_id: int | str,
        *,
        limit: int = 100,
        since_ts: float | None = None,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 5000))
        with self._lock:
            if since_ts is None:
                rows = self._connection.execute(
                    """
                    SELECT payload_json FROM message_events
                    WHERE chat_id=?
                    ORDER BY ts DESC, id DESC LIMIT ?
                    """,
                    (str(chat_id), safe_limit),
                ).fetchall()
            else:
                rows = self._connection.execute(
                    """
                    SELECT payload_json FROM message_events
                    WHERE chat_id=? AND ts>=?
                    ORDER BY ts DESC, id DESC LIMIT ?
                    """,
                    (str(chat_id), float(since_ts), safe_limit),
                ).fetchall()
        messages = [_json_load(row["payload_json"], fallback={}) for row in rows]
        return [item for item in reversed(messages) if isinstance(item, dict)]

    def import_legacy_json(self, path: str | Path) -> MigrationReport:
        """Import old bot_settings_complete_final.json without changing the source."""
        source_path = Path(path)
        try:
            raw = source_path.read_text(encoding="utf-8")
            data = json.loads(raw)
        except FileNotFoundError as exc:
            raise LegacyImportError("Legacy settings file does not exist") from exc
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise LegacyImportError(
                f"Legacy settings file could not be read: {type(exc).__name__}"
            ) from exc

        if not isinstance(data, dict):
            raise LegacyImportError("Legacy settings root must be a JSON object")

        settings = data.get("chat_settings", {})
        stats = data.get("chat_stats", {})
        stickers = data.get("chat_stickers", {})
        if not all(isinstance(item, dict) for item in (settings, stats, stickers)):
            raise LegacyImportError("Legacy settings sections must be JSON objects")

        now = time.time()
        message_count = 0
        sticker_count = 0

        try:
            with self._transaction() as connection:
                for chat_id, item in settings.items():
                    if not isinstance(item, dict):
                        raise LegacyImportError("A chat_settings entry is not an object")
                    connection.execute(
                        """
                        INSERT INTO chat_settings(chat_id, settings_json, updated_at)
                        VALUES(?, ?, ?)
                        ON CONFLICT(chat_id) DO UPDATE SET
                            settings_json=excluded.settings_json,
                            updated_at=excluded.updated_at
                        """,
                        (str(chat_id), _json_dump(item), now),
                    )

                for chat_id, item in stats.items():
                    if not isinstance(item, dict):
                        raise LegacyImportError("A chat_stats entry is not an object")
                    connection.execute(
                        """
                        INSERT INTO chat_stats(chat_id, stats_json, updated_at)
                        VALUES(?, ?, ?)
                        ON CONFLICT(chat_id) DO UPDATE SET
                            stats_json=excluded.stats_json,
                            updated_at=excluded.updated_at
                        """,
                        (str(chat_id), _json_dump(item), now),
                    )
                    messages = item.get("messages", [])
                    if not isinstance(messages, list):
                        raise LegacyImportError("A chat message history is not a list")
                    connection.execute(
                        "DELETE FROM message_events WHERE chat_id=?",
                        (str(chat_id),),
                    )
                    for message in messages:
                        if not isinstance(message, dict):
                            continue
                        try:
                            timestamp = float(message.get("ts", now))
                        except (TypeError, ValueError):
                            timestamp = now
                        user_id = message.get("user_id")
                        try:
                            normalized_user_id = int(user_id) if user_id is not None else None
                        except (TypeError, ValueError):
                            normalized_user_id = None
                        connection.execute(
                            """
                            INSERT INTO message_events(chat_id, ts, user_id, payload_json)
                            VALUES(?, ?, ?, ?)
                            """,
                            (
                                str(chat_id),
                                timestamp,
                                normalized_user_id,
                                _json_dump(message),
                            ),
                        )
                        message_count += 1

                for chat_id, items in stickers.items():
                    if not isinstance(items, list):
                        continue
                    connection.execute(
                        "DELETE FROM sticker_assets WHERE chat_id=?",
                        (str(chat_id),),
                    )
                    for position, sticker in enumerate(items):
                        if not isinstance(sticker, dict):
                            continue
                        file_id = str(sticker.get("file_id") or "").strip()
                        if not file_id:
                            continue
                        connection.execute(
                            """
                            INSERT INTO sticker_assets(chat_id, file_id, emoji, set_name, position)
                            VALUES(?, ?, ?, ?, ?)
                            ON CONFLICT(chat_id, file_id) DO UPDATE SET
                                emoji=excluded.emoji,
                                set_name=excluded.set_name,
                                position=excluded.position
                            """,
                            (
                                str(chat_id),
                                file_id,
                                str(sticker.get("emoji") or ""),
                                str(sticker.get("set_name") or ""),
                                position,
                            ),
                        )
                        sticker_count += 1
        except LegacyImportError:
            raise
        except (sqlite3.Error, StorageError) as exc:
            raise LegacyImportError(
                f"Legacy import transaction failed: {type(exc).__name__}"
            ) from exc

        return MigrationReport(
            chat_settings=len(settings),
            chat_stats=len(stats),
            message_events=message_count,
            sticker_assets=sticker_count,
        )

    def row_counts(self) -> dict[str, int]:
        tables = (
            "chat_settings",
            "chat_stats",
            "message_events",
            "sticker_assets",
            "user_settings",
            "memory_items",
            "creative_assets",
            "scheduled_jobs",
            "usage_ledger",
        )
        with self._lock:
            result = {}
            for table in tables:
                row = self._connection.execute(
                    f"SELECT COUNT(*) AS count FROM {table}"
                ).fetchone()
                result[table] = int(row["count"])
        return result

    def backup_to(self, destination: str | Path) -> Path:
        """Create a consistent SQLite backup using SQLite's online backup API."""
        target = Path(destination).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        if target == self.path:
            raise ValueError("Backup destination must differ from the live database")
        try:
            with self._lock:
                backup_connection = sqlite3.connect(str(target))
                try:
                    self._connection.backup(backup_connection)
                finally:
                    backup_connection.close()
        except sqlite3.Error as exc:
            raise StorageError(f"Database backup failed: {type(exc).__name__}") from exc
        return target
