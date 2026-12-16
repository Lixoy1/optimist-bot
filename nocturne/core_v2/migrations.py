"""Additive, versioned schema installation for the NOCTURNE Core v2 store.

The migration never renames, drops, or rewrites legacy tables. Core v2 uses
knowledge_candidates_v2 because the legacy bot already owns knowledge_candidates.
"""
from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION = 1
MIGRATION_TABLE = "nocturne_core_schema_migrations"


class MigrationError(RuntimeError):
    """Raised when the installed Core v2 schema cannot be upgraded safely."""


@dataclass(frozen=True)
class MigrationResult:
    version: int
    applied: bool
    schema_sha256: str
    backup_path: str | None = None


def _schema_statements(schema: str) -> Iterable[str]:
    """Split SQLite SQL without breaking multi-line statements or quoted text."""
    buffer = ""
    for line in schema.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            statement = buffer.strip()
            buffer = ""
            if statement:
                yield statement
    if buffer.strip():
        raise MigrationError("Incomplete SQL statement at end of Core v2 schema")


def backup_connection(connection: sqlite3.Connection, destination: str | Path) -> Path:
    """Create a consistent SQLite backup using SQLite's backup API (WAL-safe)."""
    target = Path(destination).expanduser().resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite an existing backup: {target}")
    backup = sqlite3.connect(str(target))
    try:
        connection.backup(backup)
        backup.commit()
        integrity = backup.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise MigrationError(f"Backup integrity check failed: {integrity}")
    except Exception:
        backup.close()
        target.unlink(missing_ok=True)
        raise
    backup.close()
    return target


def _installed_version(connection: sqlite3.Connection) -> tuple[int, str | None]:
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (MIGRATION_TABLE,),
    ).fetchone()
    if not exists:
        return 0, None
    row = connection.execute(
        f"SELECT version, schema_sha256 FROM {MIGRATION_TABLE} ORDER BY version DESC LIMIT 1"
    ).fetchone()
    return (int(row[0]), str(row[1])) if row else (0, None)


def apply_core_schema(
    connection: sqlite3.Connection,
    *,
    backup_path: str | Path | None = None,
) -> MigrationResult:
    """Install Core v2 schema on the existing SQLite connection.

    If backup_path is supplied, a full consistent backup is created before the
    first migration. Re-running the same migration is a no-op. A changed schema
    at the same version is rejected rather than silently drifting.
    """
    if connection.in_transaction:
        raise MigrationError("Apply Core v2 migrations only outside an active transaction")
    connection.execute("PRAGMA foreign_keys=ON")
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    digest = hashlib.sha256(schema.encode("utf-8")).hexdigest()
    installed, installed_digest = _installed_version(connection)

    if installed > SCHEMA_VERSION:
        raise MigrationError(
            f"Database Core v2 schema version {installed} is newer than supported {SCHEMA_VERSION}"
        )
    if installed == SCHEMA_VERSION:
        if installed_digest != digest:
            raise MigrationError(
                "Core v2 schema checksum differs from installed version; "
                "add a new numbered migration instead of editing version 1"
            )
        return MigrationResult(SCHEMA_VERSION, False, digest)

    created_backup: Path | None = None
    if backup_path is not None:
        created_backup = backup_connection(connection, backup_path)

    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            f"""CREATE TABLE IF NOT EXISTS {MIGRATION_TABLE} (
                version INTEGER PRIMARY KEY,
                schema_sha256 TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )"""
        )
        for statement in _schema_statements(schema):
            if statement.lstrip().upper().startswith("PRAGMA FOREIGN_KEYS"):
                continue
            connection.execute(statement)
        connection.execute(
            f"INSERT INTO {MIGRATION_TABLE}(version,schema_sha256,applied_at) "
            "VALUES(?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))",
            (SCHEMA_VERSION, digest),
        )
        connection.commit()
    except Exception as exc:
        connection.rollback()
        raise MigrationError(f"Core v2 schema migration failed: {exc}") from exc

    violations = connection.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise MigrationError(
            f"Core v2 migration completed but foreign_key_check found {len(violations)} violations"
        )
    return MigrationResult(
        SCHEMA_VERSION,
        True,
        digest,
        str(created_backup) if created_backup else None,
    )
