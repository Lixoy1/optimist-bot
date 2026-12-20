#!/usr/bin/env python3
"""Rehearse the full NOCTURNE Core v2 import pipeline on a disposable DB copy."""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote


def table_snapshot(connection: sqlite3.Connection) -> tuple[dict[str, str | None], dict[str, int]]:
    rows = connection.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    schema = {str(row[0]): row[1] for row in rows}
    counts: dict[str, int] = {}
    for name in schema:
        quoted = '"' + name.replace('"', '""') + '"'
        counts[name] = int(connection.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])
    return schema, counts

def group_settings_snapshot(connection: sqlite3.Connection) -> tuple[tuple, ...]:
    """Capture saved group enablement/modes without printing identifiers or values."""
    rows = connection.execute(
        "SELECT chat_id,enabled,mode,updated_by,updated_at "
        "FROM group_chat_settings ORDER BY chat_id"
    ).fetchall()
    return tuple(tuple(row) for row in rows)



def parse_last_json(output: str, label: str) -> dict:
    """Parse the last top-level JSON document emitted by the Core v2 CLI."""
    decoder = json.JSONDecoder()
    documents = []
    offset = 0
    for line in output.splitlines(keepends=True):
        if line.startswith("{"):
            try:
                value, _ = decoder.raw_decode(output[offset:])
            except json.JSONDecodeError:
                value = None
            if isinstance(value, dict):
                documents.append(value)
        offset += len(line)
    if not documents:
        raise RuntimeError(f"{label}: command did not emit a top-level JSON object")
    return documents[-1]

def run_step(label: str, command: list[str], cwd: Path, env: dict[str, str], timeout: int = 300) -> str:
    try:
        result = subprocess.run(
            command, cwd=str(cwd), env=env, capture_output=True, text=True,
            check=False, timeout=timeout, errors="replace",
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"{label}: {type(exc).__name__}") from exc
    if result.returncode != 0:
        details = result.stderr.strip()[-2500:] or result.stdout.strip()[-2500:]
        raise RuntimeError(f"{label}: exit={result.returncode}; {details}")
    return result.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--repo", required=True, type=Path)
    args = parser.parse_args()

    backup = args.backup
    repo = args.repo.resolve()
    try:
        metadata = backup.lstat()
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != 0
            or stat.S_IMODE(metadata.st_mode) != 0o600
        ):
            raise RuntimeError("Backup file is not a protected root-owned regular file.")
        required = (
            repo / "nocturne" / "core_v2" / "__main__.py",
            repo / "nocturne" / "core_v2" / "migrations.py",
            repo / "nocturne" / "data" / "catalogue_manifest.json",
            repo / "nocturne" / "data" / "events.json",
            repo / "nocturne" / "data" / "knowledge_base" / "manifest.json",
        )
        if any(not item.is_file() for item in required):
            raise RuntimeError("Release checkout is missing required migration or knowledge files.")

        backup_uri = "file:" + quote(str(backup.resolve())) + "?mode=ro"
        original = sqlite3.connect(backup_uri, uri=True)
        try:
            integrity = str(original.execute("PRAGMA integrity_check").fetchone()[0])
            quick = str(original.execute("PRAGMA quick_check").fetchone()[0])
            if integrity != "ok" or quick != "ok":
                raise RuntimeError("Verified source backup failed SQLite integrity validation.")
            legacy_schema, legacy_counts = table_snapshot(original)
            legacy_group_settings = group_settings_snapshot(original)
        finally:
            original.close()

        with tempfile.TemporaryDirectory(prefix="nocturne-core-v2-stage-", dir="/var/tmp") as tmp:
            root = Path(tmp)
            os.chmod(root, 0o700)
            staged_db = root / "nocturne-rehearsal.sqlite3"

            source = sqlite3.connect(backup_uri, uri=True)
            target = sqlite3.connect(str(staged_db))
            try:
                source.backup(target)
                target.commit()
                if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("Disposable SQLite copy failed integrity_check.")
            finally:
                target.close()
                source.close()
            os.chmod(staged_db, 0o600)

            env = {
                "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "LC_ALL": "C",
                "HOME": str(root),
                "PYTHONPATH": str(repo),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONNOUSERSITE": "1",
            }
            python = sys.executable
            base = [python, "-m", "nocturne.core_v2", "--database", str(staged_db)]
            data = repo / "nocturne" / "data"

            migration = parse_last_json(run_step("schema migration", [*base, "migrate"], repo, env), "schema migration")
            if migration.get("schema_version") != 7 or migration.get("migration") not in {"applied", "already_current"}:
                raise RuntimeError("Core v2 migration did not install schema version 7.")

            catalog = parse_last_json(run_step(
                "Dampir archive import",
                [*base, "import-dampir", "--data-dir", str(data)],
                repo, env, timeout=600,
            ), "Dampir archive import")
            if catalog.get("status") != "archive_record_only_not_live_game_confirmation":
                raise RuntimeError("Dampir catalogue import did not preserve archive-only status.")

            events = parse_last_json(run_step(
                "event catalogue import",
                [*base, "import-events", "--input", str(data / "events.json")],
                repo, env, timeout=600,
            ), "event catalogue import")

            package = data / "knowledge_base"
            package_cmd = [
                python, "-m", "nocturne.core_v2.knowledge_package",
                "--package", str(package), "--database", str(staged_db),
            ]
            dry_run = parse_last_json(run_step("knowledge package dry-run", package_cmd, repo, env, timeout=300), "knowledge package dry-run")
            if not dry_run.get("ok"):
                raise RuntimeError("Curated knowledge package validation failed.")
            imported = parse_last_json(run_step(
                "curated knowledge import", [*package_cmd, "--apply"], repo, env, timeout=600,
            ), "curated knowledge import")

            verification = json.loads(run_step("Core v2 verification", [*base, "verify"], repo, env, timeout=300))
            if (
                verification.get("integrity_check") != "ok"
                or int(verification.get("foreign_key_violations", -1)) != 0
                or int(verification.get("schema_version", 0)) != 7
            ):
                raise RuntimeError("Core v2 verification acceptance criteria failed.")

            staged = sqlite3.connect("file:" + quote(str(staged_db)) + "?mode=ro", uri=True)
            try:
                new_schema, new_counts = table_snapshot(staged)
                new_group_settings = group_settings_snapshot(staged)
            finally:
                staged.close()

            schema_unchanged = all(new_schema.get(name) == sql for name, sql in legacy_schema.items())
            counts_unchanged = all(new_counts.get(name) == count for name, count in legacy_counts.items())
            names_preserved = set(legacy_schema).issubset(new_schema)
            group_settings_unchanged = new_group_settings == legacy_group_settings
            if not (schema_unchanged and counts_unchanged and names_preserved and group_settings_unchanged):
                raise RuntimeError(
                    "Legacy database/group settings preservation failed: "
                    f"schema_unchanged={schema_unchanged}, "
                    f"row_counts_unchanged={counts_unchanged}, "
                    f"tables_preserved={names_preserved}, "
                    f"group_settings_unchanged={group_settings_unchanged}"
                )

            print("NOCTURNE Core v2 rehearsal completed.")
            print("source_backup_integrity=ok")
            print("schema_migration=passed")
            print("schema_version=7")
            print("dampir_archive_import=passed")
            print("event_catalogue_import=passed")
            print("knowledge_package_dry_run=passed")
            print("curated_knowledge_import=passed")
            print("integrity_check=ok")
            print("foreign_key_violations=0")
            print("legacy_tables_preserved=true")
            print("legacy_schema_unchanged=true")
            print("legacy_row_counts_unchanged=true")
            print("group_settings_unchanged=true")
            print("group_settings_rows=" + str(len(new_group_settings)))
            print("legacy_table_count=" + str(len(legacy_schema)))
            print("new_table_count=" + str(len(new_schema) - len(legacy_schema)))
            print("knowledge_package_counts=" + json.dumps({
                key: dry_run.get(key)
                for key in ("snapshot_date", "sources", "entities", "facts", "relations",
                            "fact_candidates", "relation_candidates")
            }, sort_keys=True))
            print("knowledge_verification=" + json.dumps(verification.get("knowledge") or {}, sort_keys=True))
            print("event_verification=" + json.dumps(verification.get("events") or {}, sort_keys=True))
            print("staging_copy_removed=true")
            print("live_database_touched=false")
            print("live_service_touched=false")
            return 0
    except Exception as exc:
        print("NOCTURNE Core v2 rehearsal failed: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
