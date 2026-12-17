"""Manual maintenance commands for NOCTURNE Core v2; never run on bot startup."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

from .catalog_ingest import import_local_catalog
from .db import connect
from .events import event_stats, import_event_catalog
from .fact_store import knowledge_stats
from .migrations import apply_core_schema


def _default_data_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "data"


def _backup_path(database: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return database.with_name(f"{database.name}.pre-core-v2-{stamp}.bak")


def _open_and_migrate(database: Path) -> sqlite3.Connection:
    database.parent.mkdir(parents=True, exist_ok=True)
    existed = database.exists() and database.stat().st_size > 0
    conn = connect(database)
    result = apply_core_schema(conn, backup_path=_backup_path(database) if existed else None)
    print(json.dumps({
        "migration": "applied" if result.applied else "already_current",
        "schema_version": result.version,
        "backup_path": result.backup_path,
    }, ensure_ascii=False))
    return conn


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NOCTURNE Core v2 database tools")
    parser.add_argument("--database", required=True, type=Path)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    importer = sub.add_parser("import-dampir")
    importer.add_argument("--data-dir", type=Path, default=_default_data_dir())
    event_importer = sub.add_parser("import-events")
    event_importer.add_argument(
        "--input", type=Path, default=_default_data_dir() / "events.json"
    )
    sub.add_parser("verify")
    args = parser.parse_args(argv)
    try:
        if args.command == "migrate":
            conn = _open_and_migrate(args.database)
            conn.close()
            return 0
        if args.command == "import-dampir":
            conn = _open_and_migrate(args.database)
            report = import_local_catalog(conn, args.data_dir)
            report["database"] = str(args.database.resolve())
            print(json.dumps(report, ensure_ascii=False, indent=2))
            conn.close()
            return 0
        if args.command == "import-events":
            conn = _open_and_migrate(args.database)
            payload = json.loads(args.input.read_text(encoding="utf-8"))
            report = import_event_catalog(conn, payload)
            report["database"] = str(args.database.resolve())
            report["input"] = str(args.input.resolve())
            report["event_stats"] = event_stats(conn)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            conn.close()
            return 0
        if args.command == "verify":
            if not args.database.exists():
                raise FileNotFoundError(args.database)
            conn = connect(args.database)
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            fk = conn.execute("PRAGMA foreign_key_check").fetchall()
            version = conn.execute(
                "SELECT version FROM nocturne_core_schema_migrations ORDER BY version DESC LIMIT 1"
            ).fetchone()
            schema_version = int(version[0]) if version else None
            report = {
                "integrity_check": integrity,
                "foreign_key_violations": len(fk),
                "schema_version": schema_version,
                "knowledge": knowledge_stats(conn) if schema_version else None,
                "events": event_stats(conn) if schema_version and schema_version >= 2 else None,
            }
            print(json.dumps(report, ensure_ascii=False, indent=2))
            conn.close()
            return 0 if integrity == "ok" and not fk and schema_version else 2
    except Exception as exc:
        print(f"NOCTURNE Core v2 error: {exc}", file=sys.stderr)
        return 2
    return 2
