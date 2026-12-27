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
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.path.parent, 0o700)
        except OSError as exc:
            raise RuntimeError("Optimist SQLite directory permissions could not be restricted") from exc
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

    def load_record(self) -> tuple[dict[str, Any] | None, str | None]:
        """Load the payload and its commit timestamp from one SQLite snapshot."""
        with self._lock:
            row = self.connection.execute(
                """
                SELECT payload_json, updated_at FROM optimist_runtime_state
                WHERE state_key='legacy_settings'
                """
            ).fetchone()
        if row is None:
            return None, None
        try:
            value = json.loads(row["payload_json"])
        except (json.JSONDecodeError, TypeError) as exc:
            raise RuntimeError("Stored Optimist state is invalid JSON") from exc
        if not isinstance(value, dict):
            raise RuntimeError("Stored Optimist state has an invalid root type")
        return value, str(row["updated_at"])

    def load(self) -> dict[str, Any] | None:
        return self.load_record()[0]

    def save(self, payload: Mapping[str, Any]) -> str:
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
        return updated_at

    def backup(self, backup_dir: str | Path, *, keep: int = 14) -> Path:
        """Create a consistent SQLite online backup and prune old snapshots."""
        directory = Path(backup_dir).expanduser().resolve()
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(directory, 0o700)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        destination = directory / f"optimist-state-{stamp}.sqlite3"
        if destination.exists():
            raise FileExistsError("Refusing to overwrite an existing backup")

        fd, temporary_name = tempfile.mkstemp(
            prefix=".optimist-state-backup-",
            suffix=".tmp",
            dir=str(directory),
        )
        os.close(fd)
        temporary = Path(temporary_name)
        target = None
        try:
            target = sqlite3.connect(str(temporary))
            with self._lock:
                self.connection.backup(target)
            integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise RuntimeError("SQLite backup integrity_check failed")
            target.close()
            target = None
            os.chmod(temporary, 0o600)
            # Publish only a fully verified snapshot. A failed backup leaves
            # no final-looking .sqlite3 file that could be picked on next boot.
            os.replace(temporary, destination)
        except Exception:
            if target is not None:
                target.close()
            temporary.unlink(missing_ok=True)
            raise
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



def _timestamp_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _read_recovery_journal(path: Path) -> tuple[dict[str, Any], str] | None:
    if not path.is_file():
        return None
    try:
        with path.open("r", encoding="utf-8") as handle:
            envelope = json.load(handle)
        payload = envelope.get("payload")
        updated_at = str(envelope.get("updated_at") or "")
        if not isinstance(payload, dict) or not updated_at:
            raise ValueError("invalid recovery journal shape")
        _timestamp_utc(updated_at)
        return payload, updated_at
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        log.error("Optimist state recovery journal is invalid (%s)", type(exc).__name__)
        return None

def install_state_storage(app: Any, data_dir: str | Path) -> StateRepository | None:
    """Patch legacy load/save calls to keep SQLite authoritative.

    The human-readable JSON file remains an atomic compatibility/export mirror;
    SQLite is the durable source of truth when it exists.
    """
    if getattr(app, "_optimist_v3_state_repository", None) is not None:
        return app._optimist_v3_state_repository

    root = Path(data_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    configured_database_path = os.getenv("OPTIMIST_V3_DB_PATH", "").strip()
    database_path = (
        Path(configured_database_path).expanduser()
        if configured_database_path
        else root / "optimist_v3.sqlite3"
    )
    if not database_path.is_absolute():
        database_path = root / database_path
    database_path = database_path.resolve()
    try:
        database_path.relative_to(root)
    except ValueError as exc:
        raise ValueError("OPTIMIST_V3_DB_PATH must stay inside DATA_DIR") from exc

    try:
        repository = StateRepository(database_path)
    except (OSError, sqlite3.Error) as exc:
        log.error("Optimist SQLite storage unavailable (%s); keeping legacy JSON storage", type(exc).__name__)
        return None

    json_path = Path(app.SETTINGS_FILE).expanduser()
    recovery_path = root / "optimist_state_recovery.json"
    original_load = app.load_settings

    def _remove_recovery_journal() -> None:
        try:
            recovery_path.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("Could not remove stale Optimist recovery journal (%s)", type(exc).__name__)

    def load_settings_v3() -> None:
        try:
            stored, stored_at = repository.load_record()
        except Exception as exc:
            log.error("Optimist SQLite state could not be read (%s); checking recovery files", type(exc).__name__)
            stored, stored_at = None, None

        recovery = _read_recovery_journal(recovery_path)
        if recovery is not None:
            recovery_payload, recovery_at = recovery
            database_is_older = (
                stored is None
                or stored_at is None
                or _timestamp_utc(recovery_at) > _timestamp_utc(stored_at)
            )
            if database_is_older:
                try:
                    repository.save(recovery_payload)
                    stored = recovery_payload
                    _remove_recovery_journal()
                    log.warning("Recovered newer Optimist state journal into SQLite")
                except Exception as exc:
                    log.critical(
                        "Optimist SQLite recovery is still unavailable (%s); restoring the durable JSON mirror",
                        type(exc).__name__,
                    )
                    try:
                        _write_json_atomic(json_path, recovery_payload)
                    except OSError:
                        log.exception("Could not restore the Optimist JSON mirror from recovery journal")
                    original_load()
                    return
            else:
                # A later SQLite commit supersedes this old failed-write journal.
                _remove_recovery_journal()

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
                empty_state = serialize_legacy_state(app)
                repository.save(empty_state)
                _write_json_atomic(json_path, empty_state)
                log.info("Initialized empty Optimist SQLite state")
        except (OSError, json.JSONDecodeError, TypeError, ValueError, sqlite3.Error):
            log.exception("Could not migrate legacy Optimist JSON into SQLite")

    def save_settings_v3() -> None:
        payload = serialize_legacy_state(app)
        try:
            repository.save(payload)
        except Exception as exc:
            # Write the journal before the compatibility mirror. It includes the
            # payload itself, so a failed mirror write cannot destroy the only copy.
            journal = {
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "payload": payload,
            }
            try:
                _write_json_atomic(recovery_path, journal)
            except OSError:
                log.critical("Could not write Optimist state recovery journal", exc_info=True)
            try:
                _write_json_atomic(json_path, payload)
            except OSError:
                log.exception("Could not write Optimist JSON compatibility mirror")
            log.error("Optimist SQLite save failed (%s); recovery journal retained", type(exc).__name__)
            return

        # A successful DB write includes the complete current state and therefore
        # supersedes any previous journal left by a failed commit.
        _remove_recovery_journal()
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
