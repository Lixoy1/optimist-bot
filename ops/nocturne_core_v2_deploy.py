#!/usr/bin/env python3
"""Transactional NOCTURNE Core v2 VPS cutover with an automatic service rollback."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pwd
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

REPO_URL = "https://github.com/Lixoy1/optimist-bot.git"
REPO_BRANCH = "integration/nocturne-unified-20261220"
RELEASE_COMMIT = ""

APP_ROOT = Path("/opt/nocturne")
RELEASES_ROOT = APP_ROOT / "releases"
LIVE_ENV = APP_ROOT / ".env"
LIVE_DB = APP_ROOT / "data" / "nocturne.sqlite3"
LEGACY_REPO_ROOT = Path("/opt/optimist/repo")
LEGACY_ROOT = LEGACY_REPO_ROOT / "nocturne" / "data"
ASSETS_DIR = APP_ROOT / "assets"
RUNTIME_DATA_ROOT = APP_ROOT / "runtime-data"
BACKUP_DIR = Path("/var/backups/nocturne")
UNIT_PATH = Path("/etc/systemd/system/nocturne.service")
SERVICE = "nocturne"
SERVICE_USER = "optimist"
OLD_ENTRYPOINT = "/opt/optimist/repo/nocturne_bot.py"
PYTHON = Path("/usr/bin/python3.12")
GIT = Path("/usr/bin/git")
RUNUSER = Path("/usr/sbin/runuser")

class DeployError(RuntimeError):
    pass


def now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def run(command: list[str], *, timeout: int = 300, env: dict[str, str] | None = None,
        cwd: Path | None = None, label: str = "command") -> str:
    try:
        result = subprocess.run(
            command, check=False, capture_output=True, text=True, timeout=timeout,
            errors="replace", env=env, cwd=str(cwd) if cwd else None,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise DeployError(f"{label}: {type(exc).__name__}") from exc
    if result.returncode:
        detail = (result.stderr or result.stdout).strip()[-3500:]
        raise DeployError(f"{label}: exit={result.returncode}; {detail}")
    return result.stdout.strip()


def systemd_properties() -> dict[str, str]:
    output = run([
        "/usr/bin/systemctl", "show", SERVICE, "--no-pager",
        "--property=ActiveState", "--property=SubState", "--property=MainPID",
        "--property=User", "--property=ExecStart", "--property=NRestarts",
    ], label="read current service state")
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def parse_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if value.startswith(("'", '"')) and value.endswith(value[:1]):
            value = value[1:-1]
        values[key] = value
    return values


def create_backup(source_path: Path, destination: Path) -> tuple[str, int]:
    if destination.exists():
        raise DeployError("Refusing to overwrite an existing deployment backup.")
    source_uri = "file:" + quote(str(source_path.resolve())) + "?mode=ro"
    source = sqlite3.connect(source_uri, uri=True, timeout=30)
    fd, temp_name = tempfile.mkstemp(prefix=".nocturne-backup-", suffix=".sqlite3", dir=destination.parent)
    os.close(fd)
    temporary = Path(temp_name)
    try:
        os.chmod(temporary, 0o600)
        target = sqlite3.connect(str(temporary), timeout=30)
        try:
            source.backup(target, pages=128, sleep=0.1)
            target.commit()
            integrity = target.execute("PRAGMA integrity_check").fetchone()[0]
            if integrity != "ok":
                raise DeployError("Fresh pre-deploy backup failed integrity_check.")
        finally:
            target.close()
        os.replace(temporary, destination)
        os.chmod(destination, 0o600)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    finally:
        source.close()
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    return digest, destination.stat().st_size


def restore_backup(backup_path: Path, database_path: Path) -> None:
    metadata = database_path.stat()
    source_uri = "file:" + quote(str(backup_path.resolve())) + "?mode=ro"
    source = sqlite3.connect(source_uri, uri=True, timeout=30)
    fd, temp_name = tempfile.mkstemp(prefix=".nocturne-restore-", suffix=".sqlite3", dir=database_path.parent)
    os.close(fd)
    temporary = Path(temp_name)
    try:
        target = sqlite3.connect(str(temporary), timeout=30)
        try:
            source.backup(target, pages=128, sleep=0.1)
            target.commit()
            if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise DeployError("Restored database failed integrity_check.")
        finally:
            target.close()
        os.chown(temporary, metadata.st_uid, metadata.st_gid)
        os.chmod(temporary, stat.S_IMODE(metadata.st_mode))
        os.replace(temporary, database_path)
        Path(str(database_path) + "-wal").unlink(missing_ok=True)
        Path(str(database_path) + "-shm").unlink(missing_ok=True)
    finally:
        source.close()
        temporary.unlink(missing_ok=True)


def table_snapshot(connection: sqlite3.Connection) -> tuple[dict[str, str | None], dict[str, int]]:
    rows = connection.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    schema = {str(row[0]): row[1] for row in rows}
    counts = {}
    for name in schema:
        quoted = '"' + name.replace('"', '""') + '"'
        counts[name] = int(connection.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0])
    return schema, counts

def group_settings_snapshot(connection: sqlite3.Connection) -> tuple[tuple, ...]:
    """Capture persisted group enablement/modes without exposing them in logs."""
    rows = connection.execute(
        "SELECT chat_id,enabled,mode,updated_by,updated_at "
        "FROM group_chat_settings ORDER BY chat_id"
    ).fetchall()
    return tuple(tuple(row) for row in rows)


def parse_last_json(output: str, label: str) -> dict:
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
        raise DeployError(f"{label}: CLI did not emit a top-level JSON report.")
    return documents[-1]


def safe_copy_tree(source: Path, destination: Path, *, allowed_suffixes: set[str] | None = None) -> int:
    """Copy regular files only; never follow symlinks or copy environment/database files."""
    if not source.exists() or source.is_symlink() or not source.is_dir():
        return 0
    copied = 0
    destination.mkdir(parents=True, exist_ok=True)
    for entry in os.scandir(source):
        source_item = Path(entry.path)
        target_item = destination / entry.name
        if entry.is_symlink():
            continue
        if entry.is_dir(follow_symlinks=False):
            copied += safe_copy_tree(source_item, target_item, allowed_suffixes=allowed_suffixes)
        elif entry.is_file(follow_symlinks=False):
            if source_item.name in {".env", "nocturne.sqlite3"} or source_item.suffix in {".sqlite3", ".db", ".bak"}:
                continue
            if allowed_suffixes is not None and source_item.suffix.lower() not in allowed_suffixes:
                continue
            target_item.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_item, target_item)
            copied += 1
    return copied


def ensure_service_group_access(path: Path, service_gid: int) -> None:
    """Ensure a root-owned parent directory can be traversed by the service group."""
    path.mkdir(parents=True, exist_ok=True, mode=0o750)
    os.chown(path, 0, service_gid)
    os.chmod(path, 0o750)


def prepare_runtime_data(release: Path, runtime_data: Path, service_uid: int, service_gid: int) -> int:
    # Parent must be traversable by the service account. Repair it even when a
    # previous failed deployment already created it under the root umask.
    ensure_service_group_access(runtime_data.parent, service_gid)
    if runtime_data.exists():
        marker = runtime_data / ".nocturne-release.json"
        if marker.is_file() and json.loads(marker.read_text(encoding="utf-8")).get("commit") == RELEASE_COMMIT:
            os.chown(runtime_data, service_uid, service_gid)
            os.chmod(runtime_data, 0o750)
            return 0
        raise DeployError(f"Runtime data path already exists and is not owned by this release: {runtime_data}")
    staging = runtime_data.with_name(runtime_data.name + ".staging-" + str(os.getpid()))
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True, mode=0o700)
    try:
        shutil.copytree(release / "nocturne" / "data", staging, dirs_exist_ok=True, symlinks=False)
        try:
            legacy_repo = LEGACY_REPO_ROOT.resolve(strict=True)
            legacy_root = LEGACY_ROOT.resolve(strict=True)
            legacy_root.relative_to(legacy_repo)
        except (OSError, ValueError) as exc:
            raise DeployError("Legacy NOCTURNE data directory is missing or resolves outside its audited checkout.") from exc
        if not legacy_root.is_dir():
            raise DeployError("Legacy NOCTURNE data path is not a directory.")
        old_guides = safe_copy_tree(
            legacy_root / "guides", staging / "guides" / "legacy_user_guides"
        )
        old_wiki = safe_copy_tree(
            legacy_root / "knowledge_base",
            staging / "guides" / "legacy_wiki_synthesis",
            allowed_suffixes={".md", ".txt", ".rst"},
        )
        old_private = safe_copy_tree(legacy_root / "private_data", staging / "private_data")
        marker = {
            "commit": RELEASE_COMMIT,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "legacy_user_guides_copied": old_guides,
            "legacy_wiki_documents_copied": old_wiki,
            "legacy_private_data_files_copied": old_private,
        }
        (staging / ".nocturne-release.json").write_text(
            json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        for path in sorted(staging.rglob("*"), reverse=True):
            if path.is_symlink():
                raise DeployError("Unexpected symlink in staged runtime data.")
            if path.is_dir():
                mode = 0o700 if "private_data" in path.parts else 0o750
                os.chmod(path, mode)
                os.chown(path, service_uid, service_gid)
            elif path.is_file():
                mode = 0o600 if "private_data" in path.parts else 0o640
                os.chmod(path, mode)
                os.chown(path, service_uid, service_gid)
        os.chmod(staging, 0o750)
        os.chown(staging, service_uid, service_gid)
        runtime_data.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staging, runtime_data)
        return old_guides + old_wiki
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def render_service_unit(original: str, release: Path, runtime_env: Path,
                        temporary_restart: str = "no") -> str:
    lines = original.splitlines()
    section = None
    output = []
    found_service = False
    found_workdir = found_exec = found_restart = found_env = False
    readwrite_seen = False
    readwrite_paths = [str(APP_ROOT / "data"), str(ASSETS_DIR), str(runtime_env.parent)]
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped
            if section == "[Service]":
                found_service = True
            output.append(line)
            continue
        if section == "[Service]":
            if stripped.startswith("WorkingDirectory="):
                output.append("WorkingDirectory=" + str(release))
                found_workdir = True
                continue
            if stripped.startswith("ExecStart="):
                output.append(
                    "ExecStart=" + str(release / ".venv" / "bin" / "python")
                    + " -u " + str(release / "nocturne_bot.py")
                )
                found_exec = True
                continue
            if stripped.startswith("Restart="):
                output.append("Restart=" + temporary_restart)
                found_restart = True
                continue
            if stripped.startswith("EnvironmentFile="):
                output.append(line)
                if not found_env:
                    output.append("EnvironmentFile=" + str(runtime_env))
                    found_env = True
                continue
            if stripped.startswith("ReadWritePaths="):
                additions = [path for path in readwrite_paths if path not in stripped]
                output.append(line + ((" " + " ".join(additions)) if additions else ""))
                readwrite_seen = True
                continue
        output.append(line)
    if not found_service or not found_exec or not found_workdir:
        raise DeployError("Existing systemd unit is not in the expected shape; refusing to replace it.")
    if not found_restart:
        install_index = next((i for i, line in enumerate(output) if line.strip() == "[Install]"), len(output))
        output.insert(install_index, "Restart=" + temporary_restart)
    if not found_env:
        insert_at = next((i + 1 for i, line in enumerate(output) if line.strip() == "[Service]"), None)
        if insert_at is None:
            raise DeployError("Could not locate [Service] section for runtime environment.")
        output.insert(insert_at, "EnvironmentFile=" + str(runtime_env))
    if not readwrite_seen:
        output.append("ReadWritePaths=" + " ".join(readwrite_paths))
    return "\n".join(output) + "\n"


def atomic_write(path: Path, content: str, mode: int = 0o644) -> None:
    fd, name = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.chmod(temp, mode)
        os.chown(temp, 0, 0)
        os.replace(temp, path)
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def install_release(service_gid: int) -> Path:
    if not GIT.is_file() or not PYTHON.is_file():
        raise DeployError("Required system Git/Python 3.12 executable is unavailable.")
    # The deploy process runs with umask 077. Explicitly make the release
    # parent traversable by the service group, including on retry after a
    # pre-cutover failure left an existing root-only directory behind.
    ensure_service_group_access(RELEASES_ROOT, service_gid)
    release = RELEASES_ROOT / RELEASE_COMMIT
    if release.exists():
        revision = run([str(GIT), "-C", str(release), "rev-parse", "HEAD"], label="verify existing release")
        if revision != RELEASE_COMMIT:
            raise DeployError("Existing release directory has a different Git commit.")
        if not (release / ".venv" / "bin" / "python").is_file():
            raise DeployError("Existing release is incomplete; refusing to overwrite it.")
        return release

    staging = RELEASES_ROOT / (".staging-" + RELEASE_COMMIT + "-" + str(os.getpid()))
    if staging.exists():
        shutil.rmtree(staging)
    clone_env = {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "LC_ALL": "C", "HOME": "/root", "GIT_TERMINAL_PROMPT": "0",
    }
    try:
        run([
            str(GIT), "clone", "--quiet", "--depth", "1", "--single-branch",
            "--branch", REPO_BRANCH, REPO_URL, str(staging),
        ], timeout=300, env=clone_env, label="download release")
        revision = run([str(GIT), "-C", str(staging), "rev-parse", "HEAD"], label="verify release commit")
        if revision != RELEASE_COMMIT:
            raise DeployError("Downloaded release does not match the pinned commit.")
        for required in (
            staging / "nocturne_bot.py",
            staging / "requirements.txt",
            staging / "nocturne" / "core_v2" / "__main__.py",
            staging / "nocturne" / "data" / "knowledge_base" / "manifest.json",
            staging / "nocturne" / "data" / "knowledge_base" / "facts.json",
        ):
            if not required.is_file():
                raise DeployError("Release is missing a required runtime or knowledge file.")
        run([str(PYTHON), "-m", "venv", str(staging / ".venv")], timeout=120, label="create release virtualenv")
        venv_python = staging / ".venv" / "bin" / "python"
        pip_env = {**clone_env, "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        run([
            str(venv_python), "-m", "pip", "install", "--no-cache-dir",
            "-r", str(staging / "requirements.txt"),
        ], timeout=900, env=pip_env, label="install release dependencies")
        run([
            str(venv_python), "-m", "compileall", "-q",
            str(staging / "nocturne"), str(staging / "nocturne_bot.py"),
        ], timeout=180, env=pip_env, label="compile new runtime")
        run([
            str(venv_python), "-m", "unittest", "discover", "-s", "tests",
            "-p", "test_nocturne_*.py",
        ], timeout=600, env=pip_env | {"PYTHONPATH": str(staging)}, cwd=staging, label="run NOCTURNE unit tests")
        os.chown(staging, 0, 0)
        for path in [staging, *staging.rglob("*")]:
            if path.is_symlink():
                # Do not dereference virtualenv interpreter/activation symlinks.
                continue
            if path.is_dir():
                os.chmod(path, 0o755)
            elif path.is_file():
                current_mode = stat.S_IMODE(path.stat().st_mode)
                os.chmod(path, 0o755 if current_mode & 0o111 else 0o644)
            os.chown(path, 0, 0, follow_symlinks=False)
        os.replace(staging, release)
        return release
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def smoke_test_runtime(release: Path, runtime_data: Path, service_uid: int, service_gid: int) -> dict:
    assets = ASSETS_DIR
    assets.mkdir(parents=True, exist_ok=True)
    os.chown(assets, service_uid, service_gid)
    program = r'''
import json, sqlite3, sys
from pathlib import Path
from nocturne.store import SQLiteStore
from nocturne.knowledge import GameKnowledge
from nocturne.game.calculator import GameCalculator
from nocturne.core_v2 import CoreKnowledgeAdapter, installed_schema_version
db, data, assets = map(Path, sys.argv[1:4])
store = SQLiteStore(db)
try:
    version = installed_schema_version(store.connection)
    if version != 7:
        raise SystemExit("Core v2 schema version is not 7")
    knowledge = GameKnowledge(data, assets, store)
    calculator = GameCalculator(data, knowledge)
    adapter = CoreKnowledgeAdapter(store.connection)
    facts, relations = adapter.evidence_bundle("рыбалка")
    print(json.dumps({
        "schema_version": version,
        "wardens": len(knowledge._data.get("wardens", [])),
        "lovers": len(knowledge._data.get("lovers", [])),
        "items": len(knowledge._data.get("items", [])),
        "wiki_facts_loaded": len(knowledge._wiki_facts),
        "blood_cost_entries": len(calculator.blood_costs.get("exact_api_observations", {})),
        "core_v2_query_ok": isinstance(facts, list) and isinstance(relations, list),
    }, ensure_ascii=False))
finally:
    store.close()
'''
    env = {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "LC_ALL": "C", "PYTHONPATH": str(release), "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
    }
    output = run([
        str(RUNUSER), "-u", SERVICE_USER, "--",
        "/usr/bin/env",
        "PYTHONPATH=" + str(release),
        "PYTHONDONTWRITEBYTECODE=1",
        "PYTHONNOUSERSITE=1",
        str(release / ".venv" / "bin" / "python"), "-c", program,
        str(LIVE_DB), str(runtime_data), str(assets),
    ], timeout=240, env=env, label="new runtime compatibility smoke test")
    try:
        report = json.loads(output.splitlines()[-1])
    except (json.JSONDecodeError, IndexError) as exc:
        raise DeployError("Runtime smoke test did not return valid JSON.") from exc
    if report.get("schema_version") != 7 or not report.get("core_v2_query_ok"):
        raise DeployError("New runtime compatibility smoke test failed acceptance criteria.")
    return report


def run_import_pipeline(release: Path, runtime_data: Path, backup: Path) -> dict:
    python = str(release / ".venv" / "bin" / "python")
    env = {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "LC_ALL": "C", "HOME": "/root", "PYTHONPATH": str(release),
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
    }
    base = [python, "-m", "nocturne.core_v2", "--database", str(LIVE_DB)]
    migration = parse_last_json(run([*base, "migrate"], timeout=600, env=env, label="Core v2 live migration"), "Core v2 migration")
    if migration.get("schema_version") != 7:
        raise DeployError("Live migration did not install Core v2 schema version 7.")
    catalog = parse_last_json(run(
        [*base, "import-dampir", "--data-dir", str(runtime_data)],
        timeout=900, env=env, label="Dampir archive import",
    ), "Dampir archive import")
    if catalog.get("status") != "archive_record_only_not_live_game_confirmation":
        raise DeployError("Dampir archive import did not preserve archive-only status.")
    events = parse_last_json(run(
        [*base, "import-events", "--input", str(runtime_data / "events.json")],
        timeout=600, env=env, label="event catalogue import",
    ), "event catalogue import")
    package_cmd = [
        python, "-m", "nocturne.core_v2.knowledge_package",
        "--package", str(runtime_data / "knowledge_base"), "--database", str(LIVE_DB),
    ]
    dry_run = parse_last_json(run(package_cmd, timeout=300, env=env, label="knowledge package validation"), "knowledge package validation")
    if not dry_run.get("ok"):
        raise DeployError("Curated knowledge package failed validation.")
    imported = parse_last_json(run(
        [*package_cmd, "--apply"], timeout=900, env=env, label="curated knowledge import",
    ), "curated knowledge import")
    verification = json.loads(run([*base, "verify"], timeout=300, env=env, label="Core v2 live verification"))
    if (
        verification.get("integrity_check") != "ok"
        or int(verification.get("foreign_key_violations", -1)) != 0
        or int(verification.get("schema_version", 0)) != 7
    ):
        raise DeployError("Live database verification failed.")
    return {
        "migration": migration,
        "catalogue": {
            "status": catalog.get("status"),
            "catalogue_counts": catalog.get("catalogue_counts"),
        },
        "events": events,
        "knowledge_package": {
            key: dry_run.get(key)
            for key in ("snapshot_date", "sources", "entities", "facts", "relations",
                        "fact_candidates", "relation_candidates")
        },
        "knowledge_import": imported,
        "verification": verification,
    }


def write_unit(path: Path, content: str) -> None:
    atomic_write(path, content, 0o644)


def wait_for_service(expected_entrypoint: str, started_at: str, timeout: int = 100) -> tuple[bool, str]:
    deadline = time.monotonic() + timeout
    last_state = "unknown"
    while time.monotonic() < deadline:
        props = systemd_properties()
        last_state = props.get("ActiveState", "unknown") + "/" + props.get("SubState", "unknown")
        pid = props.get("MainPID", "0")
        if props.get("ActiveState") == "active" and pid.isdigit() and int(pid) > 1:
            try:
                argv = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
            except OSError:
                argv = ""
            logs = subprocess.run(
                ["/usr/bin/journalctl", "-u", SERVICE, "--since", started_at,
                 "--no-pager", "-o", "cat", "-n", "150"],
                capture_output=True, text=True, check=False, timeout=15, errors="replace",
            ).stdout
            if expected_entrypoint in argv and "NOCTURNE ready." in logs:
                return True, props.get("NRestarts", "0")
            if expected_entrypoint not in argv and argv:
                return False, "wrong entrypoint"
        time.sleep(2)
    return False, last_state


def rollback_unit(unit_backup: Path) -> bool:
    try:
        shutil.copy2(unit_backup, UNIT_PATH)
        os.chown(UNIT_PATH, 0, 0)
        os.chmod(UNIT_PATH, 0o644)
        run(["/usr/bin/systemctl", "daemon-reload"], label="reload original systemd unit")
        run(["/usr/bin/systemctl", "reset-failed", SERVICE], label="reset failed service state")
        started_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        run(["/usr/bin/systemctl", "start", SERVICE], timeout=60, label="restart previous NOCTURNE runtime")
        ok, state = wait_for_service(OLD_ENTRYPOINT, started_at, 60)
        print("ROLLBACK_OLD_RUNTIME=" + ("active" if ok else "not-confirmed"))
        print("ROLLBACK_SERVICE_STATE=" + state)
        return ok
    except Exception as exc:
        print("ROLLBACK_ERROR=" + type(exc).__name__)
        return False


def main(argv: list[str] | None = None) -> int:
    os.umask(0o077)
    global RELEASE_COMMIT
    parser = argparse.ArgumentParser(description="Deploy the pinned NOCTURNE Core v2 release.")
    parser.add_argument("--release-commit", required=True, help="Audited 40-character release commit SHA.")
    args = parser.parse_args(argv)
    RELEASE_COMMIT = args.release_commit.strip().lower()
    if len(RELEASE_COMMIT) != 40 or any(ch not in "0123456789abcdef" for ch in RELEASE_COMMIT):
        print("Refusing deployment: release commit must be a full Git SHA.", file=sys.stderr)
        return 2
    if os.geteuid() != 0:
        print("Refusing deployment: run through the root-restricted NOCTURNE operations helper.", file=sys.stderr)
        return 2

    timestamp = now_stamp()
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(BACKUP_DIR, 0o700)
    props = systemd_properties()
    if props.get("ActiveState") != "active" or props.get("User") != SERVICE_USER:
        raise DeployError("Current NOCTURNE service is not active under the expected service account.")
    pid_text = props.get("MainPID", "")
    if not pid_text.isdigit() or int(pid_text) < 2:
        raise DeployError("Current NOCTURNE service has no valid MainPID.")
    try:
        argv = Path(f"/proc/{pid_text}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
    except OSError as exc:
        raise DeployError("Could not validate current NOCTURNE process.") from exc
    if OLD_ENTRYPOINT not in argv:
        raise DeployError("Current process entrypoint differs from the audited legacy runtime.")
    if not LIVE_ENV.is_file() or LIVE_ENV.is_symlink() or not LIVE_DB.is_file() or LIVE_DB.is_symlink():
        raise DeployError("Expected live environment/database files are missing or unsafe.")
    env_stat = LIVE_ENV.stat()
    if stat.S_IMODE(env_stat.st_mode) != 0o600 or env_stat.st_uid != pwd.getpwnam(SERVICE_USER).pw_uid:
        raise DeployError("Existing environment file ownership or permissions differ from the audited state.")
    config = parse_env_file(LIVE_ENV)
    if config.get("NOCTURNE_DATABASE_PATH") != str(LIVE_DB):
        raise DeployError("Live database path differs from the audited active database.")
    if config.get("NOCTURNE_ROOT") != "/opt/optimist/repo":
        raise DeployError("Legacy NOCTURNE_ROOT differs from the audited checkout.")
    if config.get("NOCTURNE_DATA_DIR") != str(LEGACY_ROOT):
        raise DeployError("Legacy NOCTURNE_DATA_DIR differs from the audited data directory.")
    if not UNIT_PATH.is_file() or UNIT_PATH.is_symlink():
        raise DeployError("Existing systemd unit is missing or unsafe.")
    original_unit = UNIT_PATH.read_text(encoding="utf-8")
    if "EnvironmentFile=" not in original_unit or "ExecStart=" not in original_unit:
        raise DeployError("Existing unit lacks the expected environment/entrypoint directives.")

    service_account = pwd.getpwnam(SERVICE_USER)
    release = install_release(service_account.pw_gid)
    runtime_data = RUNTIME_DATA_ROOT / RELEASE_COMMIT
    copied_guides = prepare_runtime_data(release, runtime_data, service_account.pw_uid, service_account.pw_gid)
    env_override = runtime_data / "runtime-overrides.env"
    env_text = (
        f"NOCTURNE_ROOT={release}\n"
        f"NOCTURNE_DATA_DIR={runtime_data}\n"
        f"NOCTURNE_ASSETS_DIR={ASSETS_DIR}\n"
        f"NOCTURNE_DATABASE_PATH={LIVE_DB}\n"
        "NOCTURNE_CORE_V2_ENABLED=true\n"
        "NOCTURNE_CORE_V2_AUTO_MIGRATE=false\n"
        "NOCTURNE_PURGE_INACTIVE_GROUP_HISTORY_ON_START=false\n"
    )
    atomic_write(env_override, env_text, 0o640)
    os.chown(env_override, 0, service_account.pw_gid)

    unit_backup = BACKUP_DIR / f"nocturne.service.pre-core-v2-{timestamp}"
    if unit_backup.exists():
        raise DeployError("A deployment backup with the same timestamp already exists.")
    shutil.copy2(UNIT_PATH, unit_backup)
    os.chown(unit_backup, 0, 0)
    os.chmod(unit_backup, 0o600)
    database_backup = BACKUP_DIR / f"nocturne-pre-core-v2-{timestamp}.sqlite3"
    database_verified = False
    unit_switched = False
    print("NOCTURNE_DEPLOY_RELEASE=" + RELEASE_COMMIT)
    print("RELEASE_VIRTUALENV=ready")
    print("RUNTIME_DATA_FILES=staged")
    print("LEGACY_GUIDE_FILES_COPIED=" + str(copied_guides))

    try:
        run(["/usr/bin/systemctl", "stop", SERVICE], timeout=60, label="stop legacy NOCTURNE service")
        inactive = systemd_properties()
        if inactive.get("ActiveState") not in {"inactive", "failed"}:
            raise DeployError("Legacy service did not stop cleanly.")
        backup_sha, backup_bytes = create_backup(LIVE_DB, database_backup)
        print("PRE_DEPLOY_BACKUP=" + str(database_backup))
        print("PRE_DEPLOY_BACKUP_BYTES=" + str(backup_bytes))
        print("PRE_DEPLOY_BACKUP_SHA256=" + backup_sha)

        backup_uri = "file:" + quote(str(database_backup.resolve())) + "?mode=ro"
        original = sqlite3.connect(backup_uri, uri=True)
        try:
            if original.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise DeployError("Fresh backup failed integrity validation.")
            legacy_schema, legacy_counts = table_snapshot(original)
            legacy_group_settings = group_settings_snapshot(original)
        finally:
            original.close()

        result = run_import_pipeline(release, runtime_data, database_backup)
        database_verified = True
        smoke = smoke_test_runtime(release, runtime_data, service_account.pw_uid, service_account.pw_gid)
        staged = sqlite3.connect(str(LIVE_DB))
        try:
            new_schema, new_counts = table_snapshot(staged)
            new_group_settings = group_settings_snapshot(staged)
            integrity = staged.execute("PRAGMA integrity_check").fetchone()[0]
            fk_count = len(staged.execute("PRAGMA foreign_key_check").fetchall())
        finally:
            staged.close()
        names_preserved = set(legacy_schema).issubset(new_schema)
        schema_unchanged = all(new_schema.get(name) == sql for name, sql in legacy_schema.items())
        counts_unchanged = all(new_counts.get(name) == count for name, count in legacy_counts.items())
        group_settings_unchanged = new_group_settings == legacy_group_settings
        if not (
            names_preserved and schema_unchanged and counts_unchanged
            and group_settings_unchanged and integrity == "ok" and fk_count == 0
        ):
            raise DeployError("Post-migration legacy database/group settings preservation checks failed.")
        print("LIVE_SCHEMA_VERSION=7")
        print("LIVE_LEGACY_TABLES_PRESERVED=true")
        print("LIVE_LEGACY_SCHEMA_UNCHANGED=true")
        print("LIVE_LEGACY_ROW_COUNTS_UNCHANGED=true")
        print("LIVE_GROUP_SETTINGS_PRESERVED=true")
        print("LIVE_GROUP_SETTINGS_ROWS=" + str(len(new_group_settings)))
        print("LIVE_INTEGRITY_CHECK=ok")
        print("LIVE_FOREIGN_KEY_VIOLATIONS=0")
        print("LIVE_KNOWLEDGE_COUNTS=" + json.dumps(result["knowledge_package"], sort_keys=True))

        print("RUNTIME_SMOKE_TEST=passed")
        print("RUNTIME_SMOKE_COUNTS=" + json.dumps(smoke, ensure_ascii=False, sort_keys=True))

        new_unit = render_service_unit(original_unit, release, env_override, "no")
        write_unit(UNIT_PATH, new_unit)
        unit_switched = True
        run(["/usr/bin/systemctl", "daemon-reload"], label="reload NOCTURNE service unit")
        run(["/usr/bin/systemctl", "reset-failed", SERVICE], label="reset NOCTURNE service state")
        started_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        run(["/usr/bin/systemctl", "start", SERVICE], timeout=60, label="start Core v2 NOCTURNE service")
        healthy, state = wait_for_service(str(release / "nocturne_bot.py"), started_at, 180)
        if not healthy:
            raise DeployError("New NOCTURNE runtime did not reach the ready state: " + state)

        # Restore the original restart policy after the one-shot first-start check.
        old_restart = "always"
        for line in original_unit.splitlines():
            if line.strip().startswith("Restart="):
                old_restart = line.strip().split("=", 1)[1]
                break
        final_unit = render_service_unit(original_unit, release, env_override, old_restart)
        write_unit(UNIT_PATH, final_unit)
        run(["/usr/bin/systemctl", "daemon-reload"], label="restore NOCTURNE restart policy")
        props = systemd_properties()
        if props.get("ActiveState") != "active":
            raise DeployError("NOCTURNE stopped after the initial ready check.")
        pid = props.get("MainPID", "0")
        if not pid.isdigit() or int(pid) < 2:
            raise DeployError("NOCTURNE does not have a live main process after deployment.")
        argv = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        if str(release / "nocturne_bot.py") not in argv:
            raise DeployError("Running NOCTURNE process is not using the selected release.")

        report = {
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "release_commit": RELEASE_COMMIT,
            "database_backup": str(database_backup),
            "database_backup_sha256": backup_sha,
            "schema_version": 7,
            "legacy_tables": len(legacy_schema),
            "new_tables": len(new_schema) - len(legacy_schema),
            "legacy_schema_unchanged": schema_unchanged,
            "legacy_row_counts_unchanged": counts_unchanged,
            "group_settings_preserved": group_settings_unchanged,
            "group_settings_rows": len(new_group_settings),
            "runtime_smoke": smoke,
            "service_state": props.get("ActiveState"),
            "main_pid": int(pid),
            "restart_count": props.get("NRestarts", "unknown"),
            "group_history_purge_on_start": False,
        }
        report_path = BACKUP_DIR / f"nocturne-deploy-report-{timestamp}.json"
        fd = os.open(report_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(report, file, ensure_ascii=False, indent=2)
            file.write("\n")
        os.chown(report_path, 0, 0)
        print("NOCTURNE_LIVE_DEPLOYMENT=success")
        print("SERVICE_STATE=" + props.get("ActiveState", "unknown"))
        print("SERVICE_MAIN_PID=" + str(pid))
        print("RUNTIME_ENTRYPOINT=" + str(release / "nocturne_bot.py"))
        print("SERVICE_RESTART_COUNT=" + props.get("NRestarts", "unknown"))
        print("DATABASE_BACKUP_RETAINED=true")
        print("OLD_RELEASE_PRESERVED=true")
        print("ROLLBACK_UNIT_BACKUP=" + str(unit_backup))
        print("DEPLOY_REPORT=" + str(report_path))
        return 0
    except Exception as exc:
        print("DEPLOY_FAILURE=" + type(exc).__name__)
        print("DEPLOY_ERROR=" + str(exc)[-2500:])
        if unit_switched:
            try:
                run(["/usr/bin/systemctl", "stop", SERVICE], timeout=60, label="stop failed new runtime")
            except Exception:
                pass
            rolled_back = rollback_unit(unit_backup)
            if rolled_back:
                print("AUTOMATIC_SERVICE_ROLLBACK=completed")
            else:
                print("AUTOMATIC_SERVICE_ROLLBACK=not_confirmed")
        else:
            if database_backup.exists():
                try:
                    restore_backup(database_backup, LIVE_DB)
                    print("LIVE_DATABASE_RESTORED_FROM_BACKUP=true")
                except Exception as restore_exc:
                    print("LIVE_DATABASE_RESTORE_ERROR=" + type(restore_exc).__name__)
            try:
                run(["/usr/bin/systemctl", "reset-failed", SERVICE], label="reset legacy service state")
                started_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
                run(["/usr/bin/systemctl", "start", SERVICE], timeout=60, label="restart legacy NOCTURNE service")
                recovered, state = wait_for_service(OLD_ENTRYPOINT, started_at, 60)
                print("LEGACY_SERVICE_RECOVERY=" + ("active" if recovered else "not-confirmed"))
                print("LEGACY_SERVICE_STATE=" + state)
            except Exception as restart_exc:
                print("LEGACY_SERVICE_RECOVERY_ERROR=" + type(restart_exc).__name__)
        return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except DeployError as exc:
        print("NOCTURNE_DEPLOY_REFUSED=" + str(exc), file=sys.stderr)
        raise SystemExit(2)
