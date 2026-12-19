"""Additive, versioned schema installation for the NOCTURNE Core v2 store.

Version 1 is immutable. New tables are added through numbered migrations so a
previously migrated local database can be upgraded without checksum drift.
The migration never renames, drops, or rewrites legacy tables.
"""
from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
MIGRATIONS_DIR = Path(__file__).with_name("migrations")
MIGRATION_FILES = (
    (1, SCHEMA_PATH),
    (2, MIGRATIONS_DIR / "002_event_evidence.sql"),
    (3, MIGRATIONS_DIR / "003_game_domain_ontology.sql"),
    (4, MIGRATIONS_DIR / "004_dark_lake_temple_hierarchy.sql"),
    (5, MIGRATIONS_DIR / "005_events_and_rankings_domains.sql"),
    (6, MIGRATIONS_DIR / "006_distinct_stat_metric_domains.sql"),
    (7, MIGRATIONS_DIR / "007_dominance_components.sql"),
)
SCHEMA_VERSION = MIGRATION_FILES[-1][0]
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
        raise MigrationError("Incomplete SQL statement at end of Core v2 migration")


def _migration_digest(path: Path) -> str:
    if not path.is_file():
        raise MigrationError(f"Missing Core v2 migration file: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def _installed_migrations(connection: sqlite3.Connection) -> dict[int, str]:
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (MIGRATION_TABLE,),
    ).fetchone()
    if not exists:
        return {}
    rows = connection.execute(
        f"SELECT version, schema_sha256 FROM {MIGRATION_TABLE} ORDER BY version"
    ).fetchall()
    return {int(row[0]): str(row[1]) for row in rows}


def installed_schema_version(connection: sqlite3.Connection) -> int:
    """Return the installed Core v2 schema version after checksum validation.

    This function is read-only. It is safe to call during bot startup because it
    never creates tables, writes migration history, or modifies the database.
    """
    installed = _installed_migrations(connection)
    installed_version = max(installed, default=0)
    if installed_version > SCHEMA_VERSION:
        raise MigrationError(
            f"Database Core v2 schema version {installed_version} is newer than supported {SCHEMA_VERSION}"
        )
    for expected_version in range(1, installed_version + 1):
        if expected_version not in installed:
            raise MigrationError(
                f"Core v2 migration history is incomplete: version {expected_version} is missing"
            )
    for version, installed_digest in installed.items():
        path = dict(MIGRATION_FILES).get(version)
        if path is None or installed_digest != _migration_digest(path):
            raise MigrationError(
                f"Core v2 migration {version} checksum differs from the installed version"
            )
    return installed_version


def apply_core_schema(
    connection: sqlite3.Connection,
    *,
    backup_path: str | Path | None = None,
) -> MigrationResult:
    """Apply all numbered Core v2 migrations to an existing SQLite connection.

    A supplied backup path is used before the first unapplied migration. Existing
    backups are never overwritten. Every installed migration is checksum-checked;
    changing an old migration requires a new numbered migration instead.
    """
    if connection.in_transaction:
        raise MigrationError("Apply Core v2 migrations only outside an active transaction")
    connection.execute("PRAGMA foreign_keys=ON")

    installed = _installed_migrations(connection)
    installed_version = max(installed, default=0)
    if installed_version > SCHEMA_VERSION:
        raise MigrationError(
            f"Database Core v2 schema version {installed_version} is newer than supported {SCHEMA_VERSION}"
        )
    for expected_version in range(1, installed_version + 1):
        if expected_version not in installed:
            raise MigrationError(
                f"Core v2 migration history is incomplete: version {expected_version} is missing"
            )

    digests = {version: _migration_digest(path) for version, path in MIGRATION_FILES}
    for version, installed_digest in installed.items():
        expected_digest = digests.get(version)
        if expected_digest is None or installed_digest != expected_digest:
            raise MigrationError(
                f"Core v2 migration {version} checksum differs from the installed version; "
                "add a new numbered migration instead of editing an applied migration"
            )

    pending = [(version, path) for version, path in MIGRATION_FILES if version not in installed]
    if not pending:
        return MigrationResult(SCHEMA_VERSION, False, digests[SCHEMA_VERSION])

    created_backup: Path | None = None
    if backup_path is not None:
        created_backup = backup_connection(connection, backup_path)

    applied_any = False
    for version, path in pending:
        if version != max(installed, default=0) + 1:
            raise MigrationError(f"Core v2 migration sequence is not contiguous at version {version}")
        digest = digests[version]
        schema = path.read_text(encoding="utf-8")
        try:
            connection.execute("BEGIN IMMEDIATE")
            if version == 1:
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
                (version, digest),
            )
            violations = connection.execute("PRAGMA foreign_key_check").fetchall()
            if violations:
                raise MigrationError(
                    f"Migration {version} would create {len(violations)} foreign-key violations"
                )
            connection.commit()
        except Exception as exc:
            connection.rollback()
            if isinstance(exc, MigrationError):
                raise
            raise MigrationError(f"Core v2 migration {version} failed: {exc}") from exc
        installed[version] = digest
        applied_any = True

    return MigrationResult(
        SCHEMA_VERSION,
        applied_any,
        digests[SCHEMA_VERSION],
        str(created_backup) if created_backup else None,
    )
