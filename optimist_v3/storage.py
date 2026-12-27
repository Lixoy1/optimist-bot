"""SQLite storage foundation for Optimist v3.

The module is standalone and is not connected to the production bot yet.
Legacy JSON imports are non-destructive and can be repeated safely.
"""
from __future__ import annotations

import json
import hashlib
import os
import sqlite3
import tempfile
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


@dataclass(frozen=True, slots=True)
class BudgetReservationReport:
    allowed: bool
    used_tokens: int
    reserved_tokens: int
    remaining_tokens: int
    reason: str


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

    def __init__(
        self,
        path: str | Path,
        *,
        timeout_seconds: float = 15.0,
        owner_user_id: int | None = None,
    ):
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.owner_user_id = int(owner_user_id) if owner_user_id is not None else None
        if self.owner_user_id is not None and self.owner_user_id <= 0:
            raise ValueError("owner_user_id must be a positive Telegram user ID")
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
            self._secure_database_files()
            self._create_schema()
        except sqlite3.Error as exc:
            raise StorageError(f"Could not initialize SQLite storage: {type(exc).__name__}") from exc

    def _secure_database_files(self) -> None:
        """Restrict the database and SQLite sidecar files to the service user."""
        for candidate in (
            self.path,
            Path(str(self.path) + "-wal"),
            Path(str(self.path) + "-shm"),
        ):
            try:
                if candidate.exists():
                    os.chmod(candidate, 0o600)
            except OSError as exc:
                raise StorageError(
                    f"Could not secure SQLite file permissions: {type(exc).__name__}"
                ) from exc

    def close(self) -> None:
        with self._lock:
            try:
                self._connection.close()
            finally:
                self._secure_database_files()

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
            CREATE TABLE IF NOT EXISTS legacy_imports (
                source_path TEXT PRIMARY KEY,
                sha256 TEXT NOT NULL,
                report_json TEXT NOT NULL,
                imported_at REAL NOT NULL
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
                asset_role TEXT NOT NULL DEFAULT 'original',
                parent_asset_id TEXT,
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
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_usage_ledger_request_id
            ON usage_ledger(request_id)
            WHERE request_id IS NOT NULL
            """,
            """
            CREATE TABLE IF NOT EXISTS usage_reservations (
                request_id TEXT PRIMARY KEY,
                scope TEXT NOT NULL,
                period_start REAL NOT NULL,
                reserved_tokens INTEGER NOT NULL,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_usage_reservations_period
            ON usage_reservations(scope, period_start, expires_at)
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

    def import_legacy_json(
        self,
        path: str | Path,
        *,
        replace_existing: bool = False,
    ) -> MigrationReport:
        """Import old JSON without changing it or overwriting newer DB state.

        Re-importing the same file hash is a no-op. A changed source file is
        rejected after an earlier import unless replace_existing=True is
        explicitly supplied from a reviewed migration procedure.
        """
        source_path = Path(path).expanduser().resolve()
        try:
            raw = source_path.read_text(encoding="utf-8")
            source_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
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
                previous_import = connection.execute(
                    """
                    SELECT sha256, report_json
                    FROM legacy_imports
                    WHERE source_path=?
                    """,
                    (str(source_path),),
                ).fetchone()

                if previous_import is not None:
                    if previous_import["sha256"] == source_hash:
                        saved_report = _json_load(previous_import["report_json"], fallback={})
                        if isinstance(saved_report, dict):
                            return MigrationReport(
                                chat_settings=int(saved_report.get("chat_settings", 0)),
                                chat_stats=int(saved_report.get("chat_stats", 0)),
                                message_events=int(saved_report.get("message_events", 0)),
                                sticker_assets=int(saved_report.get("sticker_assets", 0)),
                            )
                        raise LegacyImportError("Stored migration report is invalid")
                    if not replace_existing:
                        raise LegacyImportError(
                            "Legacy source changed after a previous import; "
                            "use a fresh database or explicitly review replace_existing=True"
                        )
                else:
                    existing_rows = 0
                    for table in (
                        "chat_settings",
                        "chat_stats",
                        "message_events",
                        "sticker_assets",
                    ):
                        row = connection.execute(
                            f"SELECT COUNT(*) AS count FROM {table}"
                        ).fetchone()
                        existing_rows += int(row["count"])
                    if existing_rows and not replace_existing:
                        raise LegacyImportError(
                            "Target database is not empty; refusing to overwrite existing data"
                        )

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

                report_payload = {
                    "chat_settings": len(settings),
                    "chat_stats": len(stats),
                    "message_events": message_count,
                    "sticker_assets": sticker_count,
                }
                connection.execute(
                    """
                    INSERT INTO legacy_imports(source_path, sha256, report_json, imported_at)
                    VALUES(?, ?, ?, ?)
                    ON CONFLICT(source_path) DO UPDATE SET
                        sha256=excluded.sha256,
                        report_json=excluded.report_json,
                        imported_at=excluded.imported_at
                    """,
                    (
                        str(source_path),
                        source_hash,
                        _json_dump(report_payload),
                        now,
                    ),
                )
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

    def save_user_settings(self, user_id: int, settings: Mapping[str, Any]) -> None:
        payload = _json_dump(dict(settings))
        now = time.time()
        with self._transaction() as connection:
            connection.execute(
                """
                INSERT INTO user_settings(user_id, settings_json, updated_at)
                VALUES(?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    settings_json=excluded.settings_json,
                    updated_at=excluded.updated_at
                """,
                (int(user_id), payload, now),
            )

    def get_user_settings(self, user_id: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT settings_json FROM user_settings WHERE user_id=?",
                (int(user_id),),
            ).fetchone()
        if row is None:
            return None
        value = _json_load(row["settings_json"])
        return value if isinstance(value, dict) else None

    def add_memory_item(
        self,
        *,
        scope: str,
        text: str,
        user_id: int | None = None,
        owner_user_id: int | None = None,
        chat_id: int | str | None = None,
        source: str = "",
        actor_user_id: int | None = None,
        actor_chat_id: int | str | None = None,
        actor_chat_type: str | None = None,
    ) -> int:
        normalized_text = (text or "").strip()
        if scope not in _ALLOWED_MEMORY_SCOPES:
            raise ValueError("Unsupported memory scope")
        if not normalized_text:
            raise ValueError("Memory text must not be empty")
        if scope in {"conversation_local", "group_shared"} and chat_id is None:
            raise ValueError("Chat-scoped memory requires chat_id")
        if scope in {"conversation_local", "group_shared"}:
            if actor_chat_id is None or str(actor_chat_id) != str(chat_id):
                raise ValueError("Chat memory must be written from the same verified chat")
        if scope == "group_shared" and actor_chat_type not in {"group", "supergroup"}:
            raise ValueError("Group-shared memory requires a verified group context")
        if scope == "user_private":
            if user_id is None:
                raise ValueError("User-private memory requires user_id")
            if (
                actor_user_id != user_id
                or actor_chat_type != "private"
                or actor_chat_id is None
                or str(actor_chat_id) != str(user_id)
            ):
                raise ValueError("User-private memory can only be written by that user in their private chat")
        if scope == "owner_creative":
            if (
                self.owner_user_id is None
                or owner_user_id != self.owner_user_id
                or user_id != self.owner_user_id
                or actor_user_id != self.owner_user_id
                or actor_chat_type != "private"
                or actor_chat_id is None
                or str(actor_chat_id) != str(self.owner_user_id)
            ):
                raise ValueError("Owner creative memory can only be written by the configured owner in private chat")

        now = time.time()
        with self._transaction() as connection:
            cursor = connection.execute(
                """
                INSERT INTO memory_items(
                    scope, user_id, owner_user_id, chat_id, source, text, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    scope,
                    int(user_id) if user_id is not None else None,
                    int(owner_user_id) if owner_user_id is not None else None,
                    str(chat_id) if chat_id is not None else None,
                    str(source)[:120],
                    normalized_text,
                    now,
                    now,
                ),
            )
            return int(cursor.lastrowid)

    def get_authorized_memory(
        self,
        context: Any,
        *,
        max_chars: int = 6000,
        limit: int = 200,
    ) -> tuple[Any, ...]:
        """Fetch only candidate scopes relevant to this access context, then re-check policy."""
        from .memory_scopes import MemoryAccessContext, MemoryFragment, select_authorized_memory

        if not isinstance(context, MemoryAccessContext):
            raise TypeError("context must be a MemoryAccessContext")

        candidates: list[tuple[str, tuple[Any, ...]]] = []
        if context.chat_type in {"group", "supergroup"}:
            candidates.extend([
                ("scope='conversation_local' AND chat_id=?", (str(context.chat_id),)),
                ("scope='group_shared' AND chat_id=?", (str(context.chat_id),)),
            ])
        else:
            candidates.append(
                ("scope='conversation_local' AND chat_id=?", (str(context.chat_id),))
            )
            candidates.append(
                ("scope='user_private' AND user_id=?", (int(context.user_id),))
            )
            if (
                self.owner_user_id is not None
                and context.allow_owner_creative
                and context.user_id == self.owner_user_id
                and context.owner_user_id == self.owner_user_id
            ):
                candidates.append(
                    (
                        "scope='owner_creative' AND owner_user_id=? AND user_id=?",
                        (int(context.owner_user_id), int(context.user_id)),
                    )
                )

        rows_by_id: dict[int, sqlite3.Row] = {}
        with self._lock:
            for clause, params in candidates:
                rows = self._connection.execute(
                    f"""
                    SELECT id, scope, user_id, chat_id, source, text
                    FROM memory_items
                    WHERE {clause}
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (*params, max(1, min(int(limit), 1000))),
                ).fetchall()
                for row in rows:
                    rows_by_id[int(row["id"])] = row

        fragments = [
            MemoryFragment(
                scope=row["scope"],
                text=row["text"],
                user_id=row["user_id"],
                chat_id=int(row["chat_id"]) if row["chat_id"] is not None and str(row["chat_id"]).lstrip("-").isdigit() else None,
                source=row["source"],
            )
            for row in rows_by_id.values()
        ]
        return select_authorized_memory(fragments, context, max_chars=max_chars)

    def add_creative_asset(
        self,
        *,
        asset_id: str,
        owner_user_id: int,
        title: str,
        kind: str,
        original_text: str,
        project: str = "",
        status: str = "draft",
        asset_role: str = "original",
        parent_asset_id: str | None = None,
        version: int = 1,
        tags: list[str] | None = None,
        actor_user_id: int | None = None,
    ) -> str:
        """Insert an immutable original or a separately stored AI suggestion."""
        if asset_role not in {"original", "ai_suggestion", "user_revision"}:
            raise ValueError("Unsupported creative asset role")
        if (
            self.owner_user_id is None
            or owner_user_id != self.owner_user_id
            or actor_user_id != self.owner_user_id
        ):
            raise ValueError("Creative archive writes are owner-only")
        if not asset_id.strip() or not title.strip() or not original_text:
            raise ValueError("Creative asset requires id, title and text")
        if asset_role == "original" and parent_asset_id is not None:
            raise ValueError("Original assets cannot have a parent")
        if asset_role != "original" and not parent_asset_id:
            raise ValueError("A derived creative asset must reference its parent")

        now = time.time()
        with self._transaction() as connection:
            if parent_asset_id:
                parent = connection.execute(
                    """
                    SELECT owner_user_id FROM creative_assets WHERE id=?
                    """,
                    (parent_asset_id,),
                ).fetchone()
                if parent is None or int(parent["owner_user_id"]) != int(owner_user_id):
                    raise ValueError("Parent asset is missing or belongs to another owner")
            connection.execute(
                """
                INSERT INTO creative_assets(
                    id, owner_user_id, title, project, kind, status, asset_role,
                    parent_asset_id, original_text, version, tags_json, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    asset_id.strip(),
                    int(owner_user_id),
                    title.strip()[:200],
                    project.strip()[:200],
                    kind.strip()[:40],
                    status.strip()[:40],
                    asset_role,
                    parent_asset_id,
                    original_text,
                    max(1, int(version)),
                    _json_dump(tags or []),
                    now,
                    now,
                ),
            )
        return asset_id.strip()

    def get_creative_asset(
        self,
        asset_id: str,
        *,
        actor_user_id: int,
    ) -> dict[str, Any] | None:
        if self.owner_user_id is None or int(actor_user_id) != self.owner_user_id:
            return None
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM creative_assets WHERE id=? AND owner_user_id=?",
                (asset_id, self.owner_user_id),
            ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["tags"] = _json_load(result.pop("tags_json"), fallback=[])
        return result

    def list_creative_assets(
        self,
        *,
        actor_user_id: int,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        if self.owner_user_id is None or int(actor_user_id) != self.owner_user_id:
            return []
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT id, title, project, kind, status, asset_role,
                       parent_asset_id, version, tags_json, created_at, updated_at
                FROM creative_assets
                WHERE owner_user_id=?
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (self.owner_user_id, max(1, min(int(limit), 1000))),
            ).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            item["tags"] = _json_load(item.pop("tags_json"), fallback=[])
            results.append(item)
        return results

    def add_usage_record(
        self,
        *,
        scope: str,
        provider: str,
        model: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int | None = None,
        user_id: int | None = None,
        chat_id: int | str | None = None,
        status: str = "ok",
        request_id: str | None = None,
    ) -> int:
        prompt_count = max(0, int(prompt_tokens))
        completion_count = max(0, int(completion_tokens))
        total_count = (
            max(0, int(total_tokens))
            if total_tokens is not None
            else prompt_count + completion_count
        )
        with self._transaction() as connection:
            cursor = connection.execute(
                """
                INSERT INTO usage_ledger(
                    created_at, scope, user_id, chat_id, provider, model,
                    prompt_tokens, completion_tokens, total_tokens, status, request_id
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    time.time(),
                    str(scope)[:80],
                    int(user_id) if user_id is not None else None,
                    str(chat_id) if chat_id is not None else None,
                    str(provider)[:80],
                    str(model)[:160],
                    prompt_count,
                    completion_count,
                    total_count,
                    str(status)[:40],
                    str(request_id)[:120] if request_id else None,
                ),
            )
            return int(cursor.lastrowid)

    def reserve_usage(
        self,
        *,
        request_id: str,
        scope: str,
        monthly_limit: int,
        reserve_tokens: int,
        period_start: float,
        now: float | None = None,
        expires_after_seconds: int = 600,
    ) -> BudgetReservationReport:
        """Atomically reserve a request's maximum token budget before API spend."""
        request_id = str(request_id).strip()
        scope = str(scope).strip()
        limit = int(monthly_limit)
        reserve = int(reserve_tokens)
        current_time = time.time() if now is None else float(now)
        period = float(period_start)
        ttl = max(30, min(int(expires_after_seconds), 86400))

        if not request_id or len(request_id) > 120:
            raise ValueError("request_id must contain 1-120 characters")
        if not scope or len(scope) > 80:
            raise ValueError("scope must contain 1-80 characters")
        if limit <= 0:
            return BudgetReservationReport(False, 0, 0, 0, "budget_not_configured")
        if reserve <= 0:
            return BudgetReservationReport(False, 0, 0, limit, "invalid_reservation_size")
        if reserve > limit:
            return BudgetReservationReport(
                False,
                0,
                0,
                limit,
                "monthly_budget_exceeded",
            )
        if period > current_time:
            raise ValueError("period_start cannot be in the future")

        with self._transaction() as connection:
            connection.execute(
                "DELETE FROM usage_reservations WHERE expires_at<=?",
                (current_time,),
            )
            settled = connection.execute(
                "SELECT id FROM usage_ledger WHERE request_id=?",
                (request_id,),
            ).fetchone()
            if settled is not None:
                return BudgetReservationReport(
                    False,
                    0,
                    0,
                    limit,
                    "request_already_settled",
                )

            existing = connection.execute(
                """
                SELECT scope, period_start, reserved_tokens
                FROM usage_reservations
                WHERE request_id=?
                """,
                (request_id,),
            ).fetchone()
            if existing is not None:
                if (
                    existing["scope"] != scope
                    or float(existing["period_start"]) != period
                    or int(existing["reserved_tokens"]) != reserve
                ):
                    raise ValueError("request_id is already reserved with different parameters")
                used_row = connection.execute(
                    """
                    SELECT COALESCE(SUM(total_tokens), 0) AS used
                    FROM usage_ledger
                    WHERE scope=? AND created_at>=?
                    """,
                    (scope, period),
                ).fetchone()
                reserved_row = connection.execute(
                    """
                    SELECT COALESCE(SUM(reserved_tokens), 0) AS reserved
                    FROM usage_reservations
                    WHERE scope=? AND period_start=? AND expires_at>?
                    """,
                    (scope, period, current_time),
                ).fetchone()
                used = int(used_row["used"])
                reserved_total = int(reserved_row["reserved"])
                # An active reservation means a request with this ID may
                # already be in flight. Never let a retry send a second paid
                # completion while the first outcome is ambiguous.
                return BudgetReservationReport(
                    False,
                    used,
                    reserved_total,
                    max(0, limit - used - reserved_total),
                    "request_in_progress",
                )

            used_row = connection.execute(
                """
                SELECT COALESCE(SUM(total_tokens), 0) AS used
                FROM usage_ledger
                WHERE scope=? AND created_at>=?
                """,
                (scope, period),
            ).fetchone()
            reserved_row = connection.execute(
                """
                SELECT COALESCE(SUM(reserved_tokens), 0) AS reserved
                FROM usage_reservations
                WHERE scope=? AND period_start=? AND expires_at>?
                """,
                (scope, period, current_time),
            ).fetchone()
            used = int(used_row["used"])
            reserved_total = int(reserved_row["reserved"])
            if used + reserved_total + reserve > limit:
                return BudgetReservationReport(
                    False,
                    used,
                    reserved_total,
                    max(0, limit - used - reserved_total),
                    "monthly_budget_exceeded",
                )

            connection.execute(
                """
                INSERT INTO usage_reservations(
                    request_id, scope, period_start, reserved_tokens, created_at, expires_at
                ) VALUES(?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    scope,
                    period,
                    reserve,
                    current_time,
                    current_time + ttl,
                ),
            )
            return BudgetReservationReport(
                True,
                used,
                reserved_total + reserve,
                max(0, limit - used - reserved_total - reserve),
                "reserved",
            )

    def release_usage_reservation(self, request_id: str) -> bool:
        with self._transaction() as connection:
            cursor = connection.execute(
                "DELETE FROM usage_reservations WHERE request_id=?",
                (str(request_id),),
            )
            return cursor.rowcount > 0

    def record_reserved_usage(
        self,
        *,
        request_id: str,
        provider: str,
        model: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int | None = None,
        user_id: int | None = None,
        chat_id: int | str | None = None,
        status: str = "ok",
        created_at: float | None = None,
    ) -> int:
        """Finalize one reservation and record actual usage in the same transaction."""
        request_id = str(request_id).strip()
        prompt_count = max(0, int(prompt_tokens))
        completion_count = max(0, int(completion_tokens))
        total_count = (
            max(0, int(total_tokens))
            if total_tokens is not None
            else prompt_count + completion_count
        )
        timestamp = time.time() if created_at is None else float(created_at)

        with self._transaction() as connection:
            existing = connection.execute(
                "SELECT id FROM usage_ledger WHERE request_id=?",
                (request_id,),
            ).fetchone()
            if existing is not None:
                connection.execute(
                    "DELETE FROM usage_reservations WHERE request_id=?",
                    (request_id,),
                )
                return int(existing["id"])

            reservation = connection.execute(
                "SELECT scope FROM usage_reservations WHERE request_id=?",
                (request_id,),
            ).fetchone()
            if reservation is None:
                raise StorageError("No active token budget reservation for this request")

            cursor = connection.execute(
                """
                INSERT INTO usage_ledger(
                    created_at, scope, user_id, chat_id, provider, model,
                    prompt_tokens, completion_tokens, total_tokens, status, request_id
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    reservation["scope"],
                    int(user_id) if user_id is not None else None,
                    str(chat_id) if chat_id is not None else None,
                    str(provider)[:80],
                    str(model)[:160],
                    prompt_count,
                    completion_count,
                    total_count,
                    str(status)[:40],
                    request_id,
                ),
            )
            connection.execute(
                "DELETE FROM usage_reservations WHERE request_id=?",
                (request_id,),
            )
            return int(cursor.lastrowid)

    def usage_totals(
        self,
        *,
        since_ts: float = 0.0,
        scope: str | None = None,
    ) -> dict[str, int]:
        query = """
            SELECT
                COALESCE(SUM(prompt_tokens), 0) AS prompt_tokens,
                COALESCE(SUM(completion_tokens), 0) AS completion_tokens,
                COALESCE(SUM(total_tokens), 0) AS total_tokens
            FROM usage_ledger
            WHERE created_at>=?
        """
        params: tuple[Any, ...] = (float(since_ts),)
        if scope is not None:
            query += " AND scope=?"
            params += (str(scope),)
        with self._lock:
            row = self._connection.execute(query, params).fetchone()
        return {
            "prompt_tokens": int(row["prompt_tokens"]),
            "completion_tokens": int(row["completion_tokens"]),
            "total_tokens": int(row["total_tokens"]),
        }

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
            "usage_reservations",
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
        try:
            os.chmod(target, 0o600)
        except OSError as exc:
            raise StorageError(
                f"Could not secure backup permissions: {type(exc).__name__}"
            ) from exc
        return target


    def export_legacy_json(self, destination: str | Path) -> Path:
        """Atomically export a compatibility JSON snapshot for controlled rollback.

        The live SQLite database remains authoritative. This export preserves
        all chat settings/stat fields and projects recent message events into
        the legacy chat_stats.messages field.
        """
        target = Path(destination).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if target == self.path:
            raise ValueError("Export destination must differ from the live database")

        with self._lock:
            settings_rows = self._connection.execute(
                "SELECT chat_id, settings_json FROM chat_settings ORDER BY chat_id"
            ).fetchall()
            stats_rows = self._connection.execute(
                "SELECT chat_id, stats_json FROM chat_stats ORDER BY chat_id"
            ).fetchall()
            message_rows = self._connection.execute(
                """
                SELECT chat_id, payload_json
                FROM message_events
                ORDER BY chat_id, ts ASC, id ASC
                """
            ).fetchall()
            sticker_rows = self._connection.execute(
                """
                SELECT chat_id, file_id, emoji, set_name
                FROM sticker_assets
                ORDER BY chat_id, position ASC
                """
            ).fetchall()

        chat_settings: dict[str, dict[str, Any]] = {}
        for row in settings_rows:
            value = _json_load(row["settings_json"], fallback={})
            if isinstance(value, dict):
                chat_settings[str(row["chat_id"])] = value

        chat_stats: dict[str, dict[str, Any]] = {}
        for row in stats_rows:
            value = _json_load(row["stats_json"], fallback={})
            if isinstance(value, dict):
                chat_stats[str(row["chat_id"])] = value

        messages_by_chat: dict[str, list[dict[str, Any]]] = {}
        for row in message_rows:
            value = _json_load(row["payload_json"], fallback=None)
            if isinstance(value, dict):
                messages_by_chat.setdefault(str(row["chat_id"]), []).append(value)

        for chat_id, messages in messages_by_chat.items():
            stats = chat_stats.setdefault(
                chat_id,
                {
                    "total_messages": len(messages),
                    "participants": [],
                    "daily_messages": {},
                    "weekly_messages": {},
                },
            )
            stats["messages"] = messages

        chat_stickers: dict[str, list[dict[str, str]]] = {}
        for row in sticker_rows:
            chat_stickers.setdefault(str(row["chat_id"]), []).append(
                {
                    "file_id": str(row["file_id"]),
                    "emoji": str(row["emoji"]),
                    "set_name": str(row["set_name"]),
                }
            )

        payload = {
            "chat_settings": chat_settings,
            "chat_stats": chat_stats,
            "chat_stickers": chat_stickers,
        }
        temp_path: str | None = None
        try:
            descriptor, temp_path = tempfile.mkstemp(
                prefix=".optimist-export-",
                suffix=".tmp",
                dir=str(target.parent),
            )
            os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, target)
            temp_path = None
            try:
                directory_fd = os.open(target.parent, os.O_RDONLY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except OSError:
                pass
            os.chmod(target, 0o600)
        except (OSError, TypeError, ValueError) as exc:
            raise StorageError(
                f"Legacy JSON export failed: {type(exc).__name__}"
            ) from exc
        finally:
            if temp_path:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass
        return target
