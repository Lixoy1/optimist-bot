"""Durable SQLite snapshot storage for Optimist's legacy runtime state."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


log = logging.getLogger(__name__)
SCHEMA_VERSION = 1


def serialize_legacy_state(app: Any) -> dict[str, Any]:
    """Serialize the exact legacy settings shape, including sets/defaultdicts."""
    max_messages = int(getattr(app, "SUMMARY_MAX_MESSAGES", 3000))
    max_stickers = int(getattr(app, "STICKERS_MAX_PER_CHAT", 80))
    chat_settings = getattr(app, "chat_settings", {})
    chat_stats = getattr(app, "chat_stats", {})
    chat_stickers = getattr(app, "chat_stickers", {})

    return {
        "chat_settings": {
            str(key): dict(value)
            for key, value in chat_settings.items()
        },
        "chat_stats": {
            str(key): {
                "total_messages": value.get("total_messages", 0),
                "participants": list(value.get("participants", set())),
                "messages": value.get("messages", [])[-max_messages:],
                "daily_messages": dict(value.get("daily_messages", {})),
                "weekly_messages": dict(value.get("weekly_messages", {})),
            }
            for key, value in chat_stats.items()
        },
        "chat_stickers": {
            str(key): value[-max_stickers:]
            for key, value in chat_stickers.items()
        },
    }


class StateRepository:
    """Small transactional SQLite store with safe online backups."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser().resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.connection = sqlite3.connect(
            str(self.path),
            timeout=30,
            check_same_thread=False,
        )
        self.connection.row_factory = sqlite3.Row
        with self._lock:
            self.connection.execute("PRAGMA journal_mode=WAL")
            self.connection.execute("PRAGMA synchronous=NORMAL")
            self.connection.execute("PRAGMA foreign_keys=ON")
            self.connection.execute("PRAGMA busy_timeout=5000")
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS optimist_runtime_state (
                    state_key TEXT PRIMARY KEY,
                    schema_version INTEGER NOT NULL,
                    payload_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS optimist_runtime_meta (
                    meta_key TEXT PRIMARY KEY,
                    meta_value TEXT NOT NULL
                )
                """
            )
            self.connection.execute(
                """
                INSERT INTO optimist_runtime_meta(meta_key, meta_value)
                VALUES('schema_version', ?)
                ON CONFLICT(meta_key) DO UPDATE SET meta_value=excluded.meta_value
                """,
                (str(SCHEMA_VERSION),),
            )
            self.connection.commit()
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            log.warning("Could not tighten SQLite file permissions")

    def load(self) -> dict[str, Any] | None:
        with self._lock:
            row = self.connection.execute(
                """
                SELECT payload_json FROM optimist_runtime_state
                WHERE state_key='legacy_settings'
                """
            ).fetchone()
        if row is None:
            return None
        try:
            value = json.loads(row["payload_json"])
        except (json.JSONDecodeError, TypeError) as exc:
            raise RuntimeError("Stored Optimist state is invalid JSON") from exc
        if not isinstance(value, dict):
            raise RuntimeError("Stored Optimist state has an invalid root type")
        return value

    def save(self, payload: Mapping[str, Any]) -> None:
        serialized = json.dumps(
            dict(payload),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        updated_at = datetime.now(timezone.utc).isoformat()
        with self._lock:
            with self.connection:
                self.connection.execute(
                    """
                    INSERT INTO optimist_runtime_state(
                        state_key, schema_version, payload_json, updated_at
                    ) VALUES('legacy_settings', ?, ?, ?)
                    ON CONFLICT(state_key) DO UPDATE SET
                        schema_version=excluded.schema_version,
                        payload_json=excluded.payload_json,
                        updated_at=excluded.updated_at
                    """,
                    (SCHEMA_VERSION, serialized, updated_at),
                )

    def backup(self, backup_dir: str | Path, *, keep: int = 14) -> Path:
        """Create a consistent SQLite online backup and prune old snapshots."""
        directory = Path(backup_dir).expanduser().resolve()
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = directory / f"optimist-state-{stamp}.sqlite3"
        if destination.exists():
            raise FileExistsError("Refusing to overwrite an existing backup")

        target = sqlite3.connect(str(destination))
        try:
            with self._lock:
                self.connection.backup(target)
            integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise RuntimeError("SQLite backup integrity_check failed")
        finally:
            target.close()

        os.chmod(destination, 0o600)
        backups = sorted(
            directory.glob("optimist-state-*.sqlite3"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
        for stale in backups[max(1, keep):]:
            try:
                stale.unlink()
            except OSError:
                log.warning("Could not prune old Optimist backup: %s", stale.name)
        return destination

    def close(self) -> None:
        with self._lock:
            self.connection.close()


def _write_json_atomic(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=str(path.parent),
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(dict(payload), handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def install_state_storage(app: Any, data_dir: str | Path) -> StateRepository | None:
    """Patch legacy load/save calls to keep SQLite authoritative.

    The human-readable JSON file remains an atomic compatibility/export mirror;
    SQLite is the durable source of truth when it exists.
    """
    if getattr(app, "_optimist_v3_state_repository", None) is not None:
        return app._optimist_v3_state_repository

    root = Path(data_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    database_path = Path(
        os.getenv("OPTIMIST_V3_DB_PATH", str(root / "optimist_v3.sqlite3"))
    ).expanduser()
    if not database_path.is_absolute():
        database_path = root / database_path

    try:
        repository = StateRepository(database_path)
    except (OSError, sqlite3.Error) as exc:
        log.error("Optimist SQLite storage unavailable (%s); keeping legacy JSON storage", type(exc).__name__)
        return None

    json_path = Path(app.SETTINGS_FILE).expanduser()
    original_load = app.load_settings

    def load_settings_v3() -> None:
        try:
            stored = repository.load()
        except Exception as exc:
            log.error("Optimist SQLite state could not be read (%s); trying JSON mirror", type(exc).__name__)
            stored = None
        if stored is not None:
            _write_json_atomic(json_path, stored)
            original_load()
            log.info("Optimist state restored from SQLite (%s)", repository.path.name)
            return

        # First run or upgrade: preserve a pre-existing legacy JSON state.
        original_load()
        try:
            if json_path.is_file():
                with json_path.open("r", encoding="utf-8") as handle:
                    legacy = json.load(handle)
                if isinstance(legacy, dict):
                    repository.save(legacy)
                    _write_json_atomic(json_path, legacy)
                    log.info("Legacy Optimist JSON migrated into SQLite")
            else:
                repository.save(serialize_legacy_state(app))
                _write_json_atomic(json_path, serialize_legacy_state(app))
                log.info("Initialized empty Optimist SQLite state")
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            log.exception("Could not migrate legacy Optimist JSON into SQLite")

    def save_settings_v3() -> None:
        payload = serialize_legacy_state(app)
        # SQLite is primary. Keep attempting the compatibility mirror if the
        # database becomes unavailable so the currently running bot can recover.
        try:
            repository.save(payload)
        except Exception as exc:
            log.error("Optimist SQLite save failed (%s); writing JSON mirror", type(exc).__name__)
        try:
            _write_json_atomic(json_path, payload)
        except OSError:
            log.exception("Could not write Optimist JSON compatibility mirror")

    app.load_settings = load_settings_v3
    app.save_settings = save_settings_v3
    app._optimist_v3_state_repository = repository
    app.OPTIMIST_V3_DB_PATH = str(repository.path)
    return repository


async def run_backup_loop(
    repository: StateRepository,
    backup_dir: str | Path,
    logger: logging.Logger,
    *,
    interval_hours: int = 24,
) -> None:
    """Run a privacy-sensitive local backup on a restrained daily cadence."""
    interval_seconds = max(6, min(int(interval_hours), 168)) * 3600
    while True:
        await asyncio.sleep(interval_seconds)
        try:
            backup = await asyncio.to_thread(repository.backup, backup_dir)
            logger.info("Optimist SQLite backup completed: %s", backup.name)
        except Exception as exc:
            logger.error("Optimist SQLite backup failed: %s", type(exc).__name__)
