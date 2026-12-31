#!/usr/bin/env python3
"""Transactional NOCTURNE Core v2 VPS cutover with an automatic service rollback."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pwd
import re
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
PLAYER_QA_HELPER = Path("/usr/local/sbin/nocturne-player-answer-qa")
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

def install_player_qa_helper(release: Path) -> str:
    """Atomically refresh the fixed root-owned QA helper from the tested release."""
    source = release / "ops" / "nocturne_player_answer_qa.py"
    destination = PLAYER_QA_HELPER
    if source.is_symlink() or not source.is_file():
        raise DeployError("The release does not contain a regular NOCTURNE player-answer QA helper.")
    if destination.is_symlink():
        raise DeployError("The installed player-answer QA helper path is a symlink.")
    parent = destination.parent
    if parent.is_symlink() or not parent.is_dir():
        raise DeployError("The player-answer QA helper directory is missing or unsafe.")

    payload = source.read_bytes()
    try:
        compile(payload.decode("utf-8"), str(source), "exec")
    except (UnicodeDecodeError, SyntaxError) as exc:
        raise DeployError("The release player-answer QA helper failed Python compilation.") from exc

    fd, temporary_name = tempfile.mkstemp(
        prefix=".nocturne-player-answer-qa-", dir=str(parent)
    )
    temporary = Path(temporary_name)
    try:
        os.fchmod(fd, 0o755)
        os.fchown(fd, 0, 0)
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        self_test = run(
            [str(PYTHON), str(temporary), "--self-test"],
            timeout=15,
            label="validate staged player-answer QA helper",
        )
        if self_test != "NOCTURNE_PLAYER_QA_HELPER=ready":
            raise DeployError("The staged player-answer QA helper self-test returned an unexpected result.")
        os.replace(temporary, destination)
        os.chown(destination, 0, 0)
        os.chmod(destination, 0o755)
        directory_fd = os.open(parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        temporary.unlink(missing_ok=True)
    return hashlib.sha256(payload).hexdigest()


def systemd_properties() -> dict[str, str]:
    output = run([
        "/usr/bin/systemctl", "show", SERVICE, "--no-pager",
        "--property=ActiveState", "--property=SubState", "--property=MainPID",
        "--property=User", "--property=ExecStart", "--property=NRestarts",
        "--property=WorkingDirectory", "--property=EnvironmentFiles",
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
    """Render one clean service unit, normalizing legacy ReadWritePaths entries."""
    lines = original.splitlines()
    section = None
    output = []
    found_service = False
    found_workdir = found_exec = found_restart = found_env = False
    readwrite_inserted = False
    readwrite_paths = [str(APP_ROOT / "data"), str(ASSETS_DIR), str(runtime_env.parent)]
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            # Put the canonical writable-path directive in [Service], before leaving it.
            if section == "[Service]" and not readwrite_inserted:
                output.append("ReadWritePaths=" + " ".join(readwrite_paths))
                readwrite_inserted = True
            section = stripped
            if section == "[Service]":
                found_service = True
            output.append(line)
            continue
        # Remove every legacy occurrence, including the incorrectly accumulated
        # directives under [Install] and duplicate directives under [Service].
        if stripped.startswith("ReadWritePaths="):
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
                configured = stripped.split("=", 1)[1].strip()
                configured_path = configured.lstrip("-")
                if configured_path.startswith(str(RUNTIME_DATA_ROOT) + "/"):
                    if not found_env:
                        output.append("EnvironmentFile=" + str(runtime_env))
                        found_env = True
                    continue
                output.append(line)
                if not found_env:
                    output.append("EnvironmentFile=" + str(runtime_env))
                    found_env = True
                continue
        output.append(line)
    if section == "[Service]" and not readwrite_inserted:
        output.append("ReadWritePaths=" + " ".join(readwrite_paths))
        readwrite_inserted = True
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


def quarantine_incomplete_release(release: Path) -> Path:
    """Move an incomplete, inactive release aside instead of deleting or overwriting it."""
    if release.is_symlink() or not release.is_dir():
        raise DeployError("Existing release target is not a regular directory; refusing to replace it.")
    active_working = Path(systemd_properties().get("WorkingDirectory", ""))
    try:
        if active_working.resolve(strict=True) == release.resolve(strict=True):
            raise DeployError("Refusing to quarantine the currently active NOCTURNE release.")
    except FileNotFoundError:
        pass
    metadata = release.stat()
    if metadata.st_uid != 0 or stat.S_IMODE(metadata.st_mode) & 0o022:
        raise DeployError("Incomplete release target is not safely root-owned.")
    destination = RELEASES_ROOT / (
        ".incomplete-" + RELEASE_COMMIT + "-" + now_stamp() + "-" + str(os.getpid())
    )
    if destination.exists() or destination.is_symlink():
        raise DeployError("Incomplete release quarantine destination already exists.")
    os.replace(release, destination)
    os.chown(destination, 0, 0)
    os.chmod(destination, 0o700)
    print("INCOMPLETE_RELEASE_QUARANTINED=" + str(destination))
    return destination


def install_release(service_gid: int) -> Path:
    if not GIT.is_file() or not PYTHON.is_file():
        raise DeployError("Required system Git/Python 3.12 executable is unavailable.")
    ensure_service_group_access(RELEASES_ROOT, service_gid)
    release = RELEASES_ROOT / RELEASE_COMMIT

    required_relative = (
        Path("nocturne_bot.py"),
        Path("requirements.txt"),
        Path("nocturne/core_v2/__main__.py"),
        Path("nocturne/data/knowledge_base/manifest.json"),
        Path("nocturne/data/knowledge_base/facts.json"),
        Path("ops/nocturne_player_answer_qa.py"),
        Path(".venv/bin/python"),
    )

    def complete_existing_release() -> bool:
        if release.is_symlink() or not release.is_dir():
            return False
        try:
            validate_release_checkout(release, RELEASE_COMMIT)
        except DeployError:
            return False
        return all(
            (release / relative).is_file() and not (release / relative).is_symlink()
            for relative in required_relative
        ) and os.access(release / ".venv" / "bin" / "python", os.X_OK)

    if release.exists() or release.is_symlink():
        if complete_existing_release():
            print("EXISTING_RELEASE_REUSED=true")
            return release
        quarantine_incomplete_release(release)

    staging = RELEASES_ROOT / (".staging-" + RELEASE_COMMIT + "-" + str(os.getpid()))
    if staging.exists() or staging.is_symlink():
        if staging.is_symlink() or not staging.is_dir():
            raise DeployError("Release staging target is unsafe.")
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
        for relative in required_relative[:-1]:
            if not (staging / relative).is_file():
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
                continue
            if path.is_dir():
                os.chmod(path, 0o755)
            elif path.is_file():
                current_mode = stat.S_IMODE(path.stat().st_mode)
                os.chmod(path, 0o755 if current_mode & 0o111 else 0o644)
            os.chown(path, 0, 0, follow_symlinks=False)
        try:
            os.replace(staging, release)
        except OSError:
            # Another deploy may have completed the same immutable SHA after our
            # first existence check. Reuse it only if the checkout is fully valid.
            if complete_existing_release():
                shutil.rmtree(staging, ignore_errors=True)
                print("EXISTING_RELEASE_REUSED_AFTER_RACE=true")
                return release
            if release.exists() or release.is_symlink():
                quarantine_incomplete_release(release)
            os.replace(staging, release)
        return release
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def smoke_test_runtime(
    release: Path,
    runtime_data: Path,
    service_uid: int,
    service_gid: int,
    database_snapshot: Path,
) -> dict:
    """Exercise the new runtime on a disposable copy, never on the live database."""
    assets = ASSETS_DIR
    assets.mkdir(parents=True, exist_ok=True)
    os.chown(assets, service_uid, service_gid)
    if database_snapshot.is_symlink() or not database_snapshot.is_file():
        raise DeployError("Pre-deploy database snapshot is missing or unsafe.")

    # SQLiteStore enables WAL and runs CREATE TABLE IF NOT EXISTS during construction.
    # Give it a disposable, service-owned copy of the pre-deploy backup instead of LIVE_DB.
    with tempfile.TemporaryDirectory(prefix=".nocturne-smoke-", dir=LIVE_DB.parent) as temp_dir:
        smoke_root = Path(temp_dir)
        os.chown(smoke_root, service_uid, service_gid)
        os.chmod(smoke_root, 0o700)
        smoke_database = smoke_root / "nocturne-smoke.sqlite3"
        shutil.copy2(database_snapshot, smoke_database)
        os.chown(smoke_database, service_uid, service_gid)
        os.chmod(smoke_database, 0o600)

        program = r'''
import json, sqlite3, sys
from pathlib import Path
from nocturne.store import SQLiteStore
from nocturne.knowledge import GameKnowledge
from nocturne.game.calculator import GameCalculator
from nocturne.core_v2 import CoreKnowledgeAdapter, installed_schema_version
db, data, assets, release = map(Path, sys.argv[1:5])
store = SQLiteStore(db)
try:
    version = installed_schema_version(store.connection)
    if version != 7:
        raise SystemExit("Core v2 schema version is not 7")
    knowledge = GameKnowledge(data, assets, store)
    user_guides = knowledge.ingest_guides(data / "guides", source_namespace="user_guides")
    bundled_guides = knowledge.ingest_guides(release / "nocturne" / "guides", source_namespace="bundled_guides")
    wiki_guides = knowledge.ingest_guides(data / "knowledge_base", source_namespace="wiki_synthesis")
    research_guides = knowledge.ingest_guides(release / "knowledge", source_namespace="research_corpus")
    title_docs = knowledge.search_guides("Леденящий маркграф", limit=8)
    def source_found(expected_source, search_results=()):
        return any(
            expected_source in str(item.get("source") or "")
            for item in search_results
        ) or store.connection.execute(
            "SELECT 1 FROM knowledge_documents WHERE category='guide' AND source=? LIMIT 1",
            (expected_source,),
        ).fetchone() is not None
    title_guide_found = source_found(
        "bundled_guides:community/ru_42_conclave_standards_and_rank_titles.md",
        title_docs,
    )
    academy_archive_guide_found = source_found(
        "bundled_guides:community/ru_43_academy_vampires_archive_2023_2026.md"
    )
    academy_archive_deep_dive_found = source_found(
        "bundled_guides:community/ru_44_academy_archive_deep_dive_2024_2026.md"
    )
    archive_arena_guide_found = source_found(
        "bundled_guides:community/ru_45_archive_arena_fishing_and_flags.md"
    )
    archive_guild_guide_found = source_found(
        "bundled_guides:community/ru_46_archive_guild_economy_bloodtide_and_war.md"
    )
    archive_pets_guide_found = source_found(
        "bundled_guides:community/ru_47_archive_pets_roster_and_progression.md"
    )
    archive_conclave_guide_found = source_found(
        "bundled_guides:community/ru_48_archive_conclave_titles_and_rank_planning.md"
    )
    if bundled_guides <= 0 or not all((
        title_guide_found,
        academy_archive_guide_found,
        academy_archive_deep_dive_found,
        archive_arena_guide_found,
        archive_guild_guide_found,
        archive_pets_guide_found,
        archive_conclave_guide_found,
    )):
        raise SystemExit("Packaged guide ingestion smoke test did not find all required Conclave and archive guides")
    calculator = GameCalculator(data, knowledge)
    adapter = CoreKnowledgeAdapter(store.connection)
    facts, relations = adapter.evidence_bundle("рыбалка")
    print(json.dumps({
        "schema_version": version,
        "wardens": len(knowledge._data.get("wardens", [])),
        "lovers": len(knowledge._data.get("lovers", [])),
        "items": len(knowledge._data.get("items", [])),
        "wiki_facts_loaded": len(knowledge._wiki_facts),
        "guide_files_indexed": {
            "user_guides": user_guides,
            "bundled_guides": bundled_guides,
            "wiki_synthesis": wiki_guides,
            "research_corpus": research_guides,
        },
        "conclave_title_guide_found": title_guide_found,
        "academy_archive_guide_found": academy_archive_guide_found,
        "academy_archive_deep_dive_found": academy_archive_deep_dive_found,
        "archive_arena_guide_found": archive_arena_guide_found,
        "archive_guild_guide_found": archive_guild_guide_found,
        "archive_pets_guide_found": archive_pets_guide_found,
        "archive_conclave_guide_found": archive_conclave_guide_found,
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
            str(smoke_database), str(runtime_data), str(assets), str(release),
        ], timeout=360, env=env, label="new runtime and guide-ingestion smoke test on isolated database copy")
        try:
            report = json.loads(output.splitlines()[-1])
        except (json.JSONDecodeError, IndexError) as exc:
            raise DeployError("Runtime smoke test did not return valid JSON.") from exc
        if (
            report.get("schema_version") != 7
            or not report.get("core_v2_query_ok")
            or not report.get("conclave_title_guide_found")
            or not report.get("academy_archive_guide_found")
            or not report.get("academy_archive_deep_dive_found")
            or not report.get("archive_arena_guide_found")
            or not report.get("archive_guild_guide_found")
            or not report.get("archive_pets_guide_found")
            or not report.get("archive_conclave_guide_found")
            or int(report.get("guide_files_indexed", {}).get("bundled_guides", 0)) <= 0
        ):
            raise DeployError("New runtime or packaged guide-ingestion smoke test failed acceptance criteria.")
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
    last_mismatch = ""
    mismatch_since: float | None = None
    while time.monotonic() < deadline:
        props = systemd_properties()
        last_state = props.get("ActiveState", "unknown") + "/" + props.get("SubState", "unknown")
        pid = props.get("MainPID", "0")
        if props.get("ActiveState") == "active" and pid.isdigit() and int(pid) > 1:
            try:
                argv = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
            except OSError:
                argv = ""
            unit_exec = str(props.get("ExecStart") or "")
            process_matches = expected_entrypoint in argv
            unit_matches = expected_entrypoint in unit_exec
            logs = subprocess.run(
                ["/usr/bin/journalctl", "-u", SERVICE, "--since", started_at,
                 "--no-pager", "-o", "cat", "-n", "150"],
                capture_output=True, text=True, check=False, timeout=15, errors="replace",
            ).stdout
            if (process_matches or unit_matches) and "NOCTURNE ready." in logs:
                for diagnostic in logs.splitlines():
                    if (
                        "NOCTURNE_STICKERS catalog=" in diagnostic
                        or "NOCTURNE_STICKERS catalogue is missing" in diagnostic
                    ):
                        # Expose only the non-secret startup asset diagnostic in the
                        # deployment report so a healthy process cannot hide a missing pack.
                        print("NOCTURNE_STARTUP_DIAGNOSTIC=" + diagnostic[-1000:])
                return True, props.get("NRestarts", "0")
            if argv and not process_matches and not unit_matches:
                last_mismatch = (
                    "wrong entrypoint; expected=" + expected_entrypoint
                    + "; process=" + argv[:500]
                    + "; systemd=" + unit_exec[:500]
                )
                if mismatch_since is None:
                    mismatch_since = time.monotonic()
                elif time.monotonic() - mismatch_since >= 10:
                    return False, last_mismatch
            else:
                mismatch_since = None
        time.sleep(2)
    return False, last_mismatch or last_state


def rollback_unit(unit_backup: Path, expected_entrypoint: str = OLD_ENTRYPOINT) -> bool:
    try:
        shutil.copy2(unit_backup, UNIT_PATH)
        os.chown(UNIT_PATH, 0, 0)
        os.chmod(UNIT_PATH, 0o644)
        run(["/usr/bin/systemctl", "daemon-reload"], label="reload original systemd unit")
        run(["/usr/bin/systemctl", "reset-failed", SERVICE], label="reset failed service state")
        started_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        run(["/usr/bin/systemctl", "start", SERVICE], timeout=60, label="restart previous NOCTURNE runtime")
        ok, state = wait_for_service(expected_entrypoint, started_at, 60)
        print("ROLLBACK_OLD_RUNTIME=" + ("active" if ok else "not-confirmed"))
        print("ROLLBACK_SERVICE_STATE=" + state)
        return ok
    except Exception as exc:
        print("ROLLBACK_ERROR=" + type(exc).__name__)
        return False



def validate_release_checkout(working: Path, expected_commit: str) -> None:
    """Accept only an immutable root-owned release from the expected repository."""
    if not re.fullmatch(r"[0-9a-f]{40}", expected_commit):
        raise DeployError("Active release directory name is not a full Git commit SHA.")
    if working.is_symlink() or not working.is_dir():
        raise DeployError("Active release directory is missing or unsafe.")
    metadata = working.stat()
    if metadata.st_uid != 0 or stat.S_IMODE(metadata.st_mode) & 0o022:
        raise DeployError("Active release must be root-owned and not group/world-writable.")
    git_dir = working / ".git"
    if git_dir.is_symlink() or not git_dir.is_dir():
        raise DeployError("Active release is not a regular Git checkout.")
    origin = run(
        [str(GIT), "-C", str(working), "remote", "get-url", "origin"],
        label="verify active release Git origin",
    )
    if origin not in {REPO_URL, "git@github.com:Lixoy1/optimist-bot.git"}:
        raise DeployError("Active release Git origin is not the audited NOCTURNE repository.")
    current_revision = run(
        [str(GIT), "-C", str(working), "rev-parse", "HEAD"],
        label="verify active release Git revision",
    )
    if current_revision != expected_commit:
        raise DeployError("Active release directory does not match its Git revision.")


def validate_active_core_v2_runtime(
    props: dict[str, str], process_argv: str, unit_text: str
) -> tuple[Path, Path, str, dict[str, str]]:
    """Recognize the active immutable Core v2 release by path, ownership and Git identity."""
    working = Path(props.get("WorkingDirectory", ""))
    if not working.is_absolute() or working.is_symlink() or not working.is_dir():
        raise DeployError("Active Core v2 working directory is missing or unsafe.")
    try:
        working.resolve(strict=True).relative_to(RELEASES_ROOT.resolve(strict=True))
    except (OSError, ValueError) as exc:
        raise DeployError("Active runtime is not inside the audited NOCTURNE releases directory.") from exc

    previous_commit = working.name
    validate_release_checkout(working, previous_commit)
    current_entrypoint = str(working / "nocturne_bot.py")
    if current_entrypoint not in process_argv or current_entrypoint not in unit_text:
        raise DeployError("Active Core v2 process and systemd entrypoint do not match.")
    if not (working / "nocturne_bot.py").is_file() or not (working / ".venv" / "bin" / "python").is_file():
        raise DeployError("Active Core v2 release runtime is incomplete.")

    runtime_data = RUNTIME_DATA_ROOT / previous_commit
    if runtime_data.is_symlink() or not runtime_data.is_dir():
        raise DeployError("Active Core v2 runtime-data directory is missing or unsafe.")
    marker_path = runtime_data / ".nocturne-release.json"
    if marker_path.is_symlink() or not marker_path.is_file():
        raise DeployError("Active Core v2 runtime-data marker is missing or unsafe.")
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DeployError("Active Core v2 runtime-data marker is invalid.") from exc
    if not isinstance(marker, dict) or marker.get("commit") != previous_commit:
        raise DeployError("Active Core v2 runtime-data marker does not match the active release.")

    runtime_env = runtime_data / "runtime-overrides.env"
    if runtime_env.is_symlink() or not runtime_env.is_file():
        raise DeployError("Active Core v2 runtime environment file is missing or unsafe.")
    metadata = runtime_env.stat()
    service_account = pwd.getpwnam(SERVICE_USER)
    if (
        metadata.st_uid != 0
        or metadata.st_gid != service_account.pw_gid
        or stat.S_IMODE(metadata.st_mode) != 0o640
    ):
        raise DeployError("Active Core v2 runtime environment ownership or permissions are unsafe.")
    if str(runtime_env) not in props.get("EnvironmentFiles", "") or str(runtime_env) not in unit_text:
        raise DeployError("Systemd is not loading the audited active Core v2 environment file.")

    config = parse_env_file(runtime_env)
    expected = {
        "NOCTURNE_ROOT": str(working),
        "NOCTURNE_DATA_DIR": str(runtime_data),
        "NOCTURNE_DATABASE_PATH": str(LIVE_DB),
        "NOCTURNE_CORE_V2_ENABLED": "true",
        "NOCTURNE_CORE_V2_AUTO_MIGRATE": "false",
        "NOCTURNE_PURGE_INACTIVE_GROUP_HISTORY_ON_START": "false",
    }
    for key, value in expected.items():
        if config.get(key) != value:
            raise DeployError("Active Core v2 environment differs from the audited runtime layout.")
    if not LIVE_DB.is_file() or LIVE_DB.is_symlink():
        raise DeployError("Active Core v2 database is missing or unsafe.")
    return working, runtime_data, current_entrypoint, config


def _assert_plain_runtime_tree(root: Path) -> None:
    if root.is_symlink() or not root.is_dir():
        raise DeployError("Existing runtime-data tree is missing or unsafe.")
    for current, dirs, filenames in os.walk(root, topdown=True, followlinks=False):
        base = Path(current)
        for name in list(dirs):
            candidate = base / name
            if candidate.is_symlink() or not candidate.is_dir():
                raise DeployError("Existing runtime-data tree contains an unsafe directory entry.")
        for name in filenames:
            candidate = base / name
            if candidate.is_symlink() or not candidate.is_file():
                raise DeployError("Existing runtime-data tree contains an unsafe file entry.")
            if name == ".env" or candidate.suffix.lower() in {".sqlite3", ".db", ".bak"}:
                raise DeployError("Runtime-data tree unexpectedly contains an environment or database file.")


def _assert_plain_guide_tree(root: Path) -> None:
    """Reject links and special entries before replacing the packaged guide corpus."""
    if root.is_symlink():
        raise DeployError("Guide data tree contains a symlink.")
    if not root.exists():
        return
    if not root.is_dir():
        raise DeployError("Guide data path is not a regular directory.")
    for current, dirs, filenames in os.walk(root, topdown=True, followlinks=False):
        base = Path(current)
        for name in dirs:
            candidate = base / name
            if candidate.is_symlink() or not candidate.is_dir():
                raise DeployError("Guide data tree contains an unsafe directory entry.")
        for name in filenames:
            candidate = base / name
            if candidate.is_symlink() or not candidate.is_file():
                raise DeployError("Guide data tree contains an unsafe file entry.")


def _assert_release_data_matches_runtime(release_data: Path, previous_runtime_data: Path) -> None:
    """Require immutable game/catalogue data to match; packaged guides have a safe sync path."""
    if release_data.is_symlink() or not release_data.is_dir():
        raise DeployError("New release data directory is missing or unsafe.")
    _assert_plain_guide_tree(release_data / "guides")
    for source in release_data.rglob("*"):
        if source.is_symlink():
            raise DeployError("New release data directory contains a symlink.")
        if not source.is_file():
            continue
        relative = source.relative_to(release_data)
        if relative.parts and relative.parts[0] == "guides":
            continue
        existing = previous_runtime_data / relative
        if existing.is_symlink() or not existing.is_file():
            raise DeployError("New release changes the runtime data layout; a data migration is required.")
        if hashlib.sha256(source.read_bytes()).digest() != hashlib.sha256(existing.read_bytes()).digest():
            raise DeployError("New release changes game catalogue or knowledge data outside guides; a separate data migration is required.")


def _sync_packaged_guides(release_data: Path, staging: Path) -> int:
    """Merge curated guide files into the runtime guide root without deleting user additions."""
    source = release_data / "guides"
    if not source.exists():
        return 0
    _assert_plain_guide_tree(source)
    target = staging / "guides"
    if target.is_symlink():
        raise DeployError("Existing runtime guide path is a symlink.")
    if target.exists():
        _assert_plain_guide_tree(target)
    else:
        target.mkdir(mode=0o750)
    synced = 0
    for source_file in sorted(source.rglob("*")):
        if not source_file.is_file():
            continue
        relative = source_file.relative_to(source)
        destination = target / relative
        parent = destination.parent
        parent.mkdir(parents=True, exist_ok=True)
        if destination.is_symlink():
            raise DeployError("Packaged guide destination is a symlink.")
        if destination.exists() and not destination.is_file():
            raise DeployError("Packaged guide destination is not a regular file.")
        shutil.copy2(source_file, destination)
        synced += 1
    _assert_plain_guide_tree(target)
    return synced


def quarantine_failed_runtime_data(runtime_data: Path, timestamp: str) -> Path | None:
    """Preserve a failed release's copied private data without reusing a stale snapshot."""
    if not runtime_data.exists() and not runtime_data.is_symlink():
        return None
    if runtime_data.is_symlink() or not runtime_data.is_dir():
        raise DeployError("Failed runtime-data path is not a safe directory.")
    marker_path = runtime_data / ".nocturne-release.json"
    if marker_path.is_symlink() or not marker_path.is_file():
        raise DeployError("Failed runtime-data marker is missing or unsafe.")
    try:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DeployError("Failed runtime-data marker is invalid.") from exc
    if not isinstance(marker, dict) or marker.get("commit") != RELEASE_COMMIT:
        raise DeployError("Refusing to quarantine runtime data owned by another release.")

    destination = runtime_data.parent / f".failed-{RELEASE_COMMIT}-{timestamp}"
    if destination.exists() or destination.is_symlink():
        raise DeployError("Failed runtime-data quarantine destination already exists.")
    for current, dirs, filenames in os.walk(runtime_data, topdown=True, followlinks=False):
        base = Path(current)
        for name in dirs:
            if (base / name).is_symlink():
                raise DeployError("Failed runtime-data contains a symlinked directory.")
        for name in filenames:
            if (base / name).is_symlink():
                raise DeployError("Failed runtime-data contains a symlinked file.")
    os.replace(runtime_data, destination)
    for current, dirs, filenames in os.walk(destination, topdown=True, followlinks=False):
        base = Path(current)
        os.chown(base, 0, 0)
        os.chmod(base, 0o700)
        for name in filenames:
            candidate = base / name
            os.chown(candidate, 0, 0, follow_symlinks=False)
            os.chmod(candidate, 0o600)
    return destination


def prepare_runtime_data_from_previous(
    release: Path,
    previous_runtime_data: Path,
    runtime_data: Path,
    previous_commit: str,
    service_uid: int,
    service_gid: int,
) -> int:
    """Carry private runtime data forward and sync only the packaged guide subtree."""
    ensure_service_group_access(runtime_data.parent, service_gid)
    if runtime_data.exists() or runtime_data.is_symlink():
        raise DeployError(
            "Target runtime-data path already exists; stale upgrade data must be quarantined and recopied."
        )

    _assert_plain_runtime_tree(previous_runtime_data)
    release_data = release / "nocturne" / "data"
    _assert_release_data_matches_runtime(release_data, previous_runtime_data)
    staging = runtime_data.with_name(runtime_data.name + ".staging-" + str(os.getpid()))
    if staging.exists():
        raise DeployError("Runtime-data staging path already exists.")
    try:
        shutil.copytree(previous_runtime_data, staging, symlinks=False)
        synced_guide_files = _sync_packaged_guides(release_data, staging)
        marker_path = staging / ".nocturne-release.json"
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if not isinstance(marker, dict) or marker.get("commit") != previous_commit:
            raise DeployError("Copied runtime-data marker does not match the previous release.")
        marker["previous_commit"] = previous_commit
        marker["commit"] = RELEASE_COMMIT
        marker["runtime_data_carried_forward"] = True
        marker["packaged_guides_synced"] = synced_guide_files
        marker["updated_at"] = datetime.now(timezone.utc).isoformat()
        marker_path.write_text(json.dumps(marker, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        copied = 0
        for path in sorted(staging.rglob("*"), reverse=True):
            if path.is_symlink():
                raise DeployError("Copied runtime-data tree contains a symlink.")
            if path.is_dir():
                mode = 0o700 if "private_data" in path.parts else 0o750
                os.chmod(path, mode)
                os.chown(path, service_uid, service_gid)
            elif path.is_file():
                mode = 0o600 if "private_data" in path.parts else 0o640
                os.chmod(path, mode)
                os.chown(path, service_uid, service_gid)
                copied += 1
        os.chmod(staging, 0o750)
        os.chown(staging, service_uid, service_gid)
        os.replace(staging, runtime_data)
        return copied
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def verify_core_v2_database(release: Path) -> dict:
    python = str(release / ".venv" / "bin" / "python")
    env = {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/sbin:/bin",
        "LC_ALL": "C",
        "PYTHONPATH": str(release),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONNOUSERSITE": "1",
    }
    output = run(
        [python, "-m", "nocturne.core_v2", "--database", str(LIVE_DB), "verify"],
        timeout=300,
        env=env,
        cwd=release,
        label="verify existing Core v2 database",
    )
    report = parse_last_json(output, "Core v2 database verification")
    if (
        int(report.get("schema_version", 0)) != 7
        or report.get("integrity_check") != "ok"
        or int(report.get("foreign_key_violations", -1)) != 0
    ):
        raise DeployError("Existing Core v2 database failed schema/integrity/foreign-key verification.")
    return report


def read_database_snapshot() -> tuple[dict[str, str | None], dict[str, int], tuple]:
    uri = "file:" + quote(str(LIVE_DB.resolve())) + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=30)
    try:
        connection.execute("PRAGMA query_only=ON")
        schema, counts = table_snapshot(connection)
        groups = group_settings_snapshot(connection)
        return schema, counts, groups
    finally:
        connection.close()


def restore_group_settings_from_backup(backup_path: Path, database_path: Path = LIVE_DB) -> None:
    """Restore only group settings, preserving any new messages/knowledge rows."""
    connection = sqlite3.connect(str(database_path), timeout=30)
    try:
        connection.execute("ATTACH DATABASE ? AS rollback_source", (str(backup_path),))
        destination_columns = [
            str(row[1]) for row in connection.execute("PRAGMA main.table_info(group_chat_settings)")
        ]
        source_columns = [
            str(row[1]) for row in connection.execute("PRAGMA rollback_source.table_info(group_chat_settings)")
        ]
        if not destination_columns or destination_columns != source_columns:
            raise DeployError("Cannot safely restore group settings from the pre-deploy backup.")
        column_sql = ", ".join('"' + name.replace('"', '""') + '"' for name in destination_columns)
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("DELETE FROM main.group_chat_settings")
        connection.execute(
            f"INSERT INTO main.group_chat_settings ({column_sql}) "
            f"SELECT {column_sql} FROM rollback_source.group_chat_settings"
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        try:
            connection.execute("DETACH DATABASE rollback_source")
        except sqlite3.Error:
            pass
        connection.close()


def deploy_existing_core_v2_runtime(
    props: dict[str, str], pid_text: str, process_argv: str
) -> int:
    """Safely replace an already deployed Core v2 runtime without rerunning migrations."""
    unit_backup: Path | None = None
    database_backup: Path | None = None
    service_stopped = False
    unit_switched = False
    previous_entrypoint = ""
    previous_groups: tuple | None = None
    timestamp = now_stamp()

    if props.get("ActiveState") != "active" or props.get("User") != SERVICE_USER:
        raise DeployError("Current Core v2 service is not active under the expected service account.")
    working_text = props.get("WorkingDirectory", "")
    if not working_text:
        raise DeployError("Current Core v2 service does not expose a working directory.")
    working, previous_runtime_data, previous_entrypoint, previous_config = validate_active_core_v2_runtime(
        props,
        process_argv,
        UNIT_PATH.read_text(encoding="utf-8"),
    )
    previous_commit = working.name
    if not UNIT_PATH.is_file() or UNIT_PATH.is_symlink():
        raise DeployError("Existing systemd unit is missing or unsafe.")
    original_unit = UNIT_PATH.read_text(encoding="utf-8")
    service_account = pwd.getpwnam(SERVICE_USER)

    # Download/test the new code before stopping the currently healthy service.
    release = install_release(service_account.pw_gid)
    runtime_data = RUNTIME_DATA_ROOT / RELEASE_COMMIT
    stale_runtime_data = quarantine_failed_runtime_data(runtime_data, timestamp)
    if stale_runtime_data:
        print("STALE_RUNTIME_DATA_QUARANTINED=" + str(stale_runtime_data))
    copied_files = 0
    env_override = runtime_data / "runtime-overrides.env"

    unit_backup = BACKUP_DIR / f"nocturne.service.pre-core-v2-upgrade-{timestamp}"
    if unit_backup.exists():
        raise DeployError("A service-unit backup with the same timestamp already exists.")
    shutil.copy2(UNIT_PATH, unit_backup)
    os.chown(unit_backup, 0, 0)
    os.chmod(unit_backup, 0o600)
    database_backup = BACKUP_DIR / f"nocturne-pre-core-v2-upgrade-{timestamp}.sqlite3"
    print("NOCTURNE_DEPLOY_RELEASE=" + RELEASE_COMMIT)
    print("PREVIOUS_CORE_V2_RELEASE=" + previous_commit)
    print("RELEASE_VIRTUALENV=ready")

    try:
        run(["/usr/bin/systemctl", "stop", SERVICE], timeout=60, label="stop previous Core v2 service")
        service_stopped = True
        inactive = systemd_properties()
        if inactive.get("ActiveState") not in {"inactive", "failed"}:
            raise DeployError("Previous Core v2 service did not stop cleanly.")
        backup_sha, backup_bytes = create_backup(LIVE_DB, database_backup)
        print("PRE_DEPLOY_BACKUP=" + str(database_backup))
        print("PRE_DEPLOY_BACKUP_BYTES=" + str(backup_bytes))
        print("PRE_DEPLOY_BACKUP_SHA256=" + backup_sha)

        copied_files = prepare_runtime_data_from_previous(
            release,
            previous_runtime_data,
            runtime_data,
            previous_commit,
            service_account.pw_uid,
            service_account.pw_gid,
        )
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
        print("RUNTIME_DATA_CARRIED_FORWARD=true")
        print("RUNTIME_DATA_FILES_CARRIED=" + str(copied_files))

        old_schema, old_counts, previous_groups = read_database_snapshot()
        before_verify = verify_core_v2_database(release)
        if int(before_verify.get("schema_version", 0)) != 7:
            raise DeployError("Existing Core v2 database schema is not version 7.")
        smoke = smoke_test_runtime(
            release, runtime_data, service_account.pw_uid, service_account.pw_gid, database_backup
        )
        smoke_schema, smoke_counts, smoke_groups = read_database_snapshot()
        if (
            smoke_schema != old_schema
            or smoke_counts != old_counts
            or smoke_groups != previous_groups
        ):
            raise DeployError("Read-only runtime smoke test unexpectedly changed the live database.")

        new_unit = render_service_unit(original_unit, release, env_override, "no")
        write_unit(UNIT_PATH, new_unit)
        unit_switched = True
        run(["/usr/bin/systemctl", "daemon-reload"], label="reload NOCTURNE service unit")
        run(["/usr/bin/systemctl", "reset-failed", SERVICE], label="reset NOCTURNE service state")
        started_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        run(["/usr/bin/systemctl", "start", SERVICE], timeout=60, label="start upgraded Core v2 NOCTURNE service")
        healthy, state = wait_for_service(str(release / "nocturne_bot.py"), started_at, 180)
        if not healthy:
            raise DeployError("Upgraded NOCTURNE runtime did not reach the ready state: " + state)

        # Startup may refresh guide indexes; verify integrity and group settings after it is ready.
        after_verify = verify_core_v2_database(release)
        _, _, after_groups = read_database_snapshot()
        if after_groups != previous_groups:
            restore_group_settings_from_backup(database_backup)
            raise DeployError("Group settings changed during startup; original settings were restored.")
        if (
            after_verify.get("integrity_check") != "ok"
            or int(after_verify.get("foreign_key_violations", -1)) != 0
        ):
            raise DeployError("Upgraded runtime failed post-start database verification.")

        # Restore the original restart policy after the one-shot first-start check.
        old_restart = "always"
        for line in original_unit.splitlines():
            if line.strip().startswith("Restart="):
                old_restart = line.strip().split("=", 1)[1]
                break
        final_unit = render_service_unit(original_unit, release, env_override, old_restart)
        write_unit(UNIT_PATH, final_unit)
        run(["/usr/bin/systemctl", "daemon-reload"], label="restore NOCTURNE restart policy")
        final_props = systemd_properties()
        if final_props.get("ActiveState") != "active":
            raise DeployError("Upgraded NOCTURNE service stopped after the ready check.")
        final_pid = final_props.get("MainPID", "0")
        if not final_pid.isdigit() or int(final_pid) < 2:
            raise DeployError("Upgraded NOCTURNE service has no live main process.")
        final_argv = Path(f"/proc/{final_pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace")
        final_unit_exec = str(final_props.get("ExecStart") or "")
        if (
            str(release / "nocturne_bot.py") not in final_argv
            and str(release / "nocturne_bot.py") not in final_unit_exec
        ):
            raise DeployError(
                "Running NOCTURNE process and systemd ExecStart do not identify the selected release."
            )

        qa_helper_sha256 = install_player_qa_helper(release)
        print("PLAYER_QA_HELPER_UPDATED=true")
        print("PLAYER_QA_HELPER_SHA256=" + qa_helper_sha256)

        report = {
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "release_commit": RELEASE_COMMIT,
            "previous_core_v2_release": previous_commit,
            "database_backup": str(database_backup),
            "database_backup_sha256": backup_sha,
            "schema_version": 7,
            "database_schema_unchanged_before_start": smoke_schema == old_schema,
            "database_row_counts_unchanged_before_start": smoke_counts == old_counts,
            "group_settings_preserved": after_groups == previous_groups,
            "group_settings_rows": len(after_groups),
            "runtime_data_carried_forward": True,
            "service_state": final_props.get("ActiveState"),
            "main_pid": int(final_pid),
            "restart_count": final_props.get("NRestarts", "unknown"),
            "group_history_purge_on_start": False,
            "player_qa_helper_sha256": qa_helper_sha256,
        }
        report_path = BACKUP_DIR / f"nocturne-upgrade-report-{timestamp}.json"
        fd = os.open(report_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as report_file:
            json.dump(report, report_file, ensure_ascii=False, indent=2)
            report_file.write("\n")
        os.chown(report_path, 0, 0)
        print("LIVE_SCHEMA_VERSION=7")
        print("LIVE_GROUP_SETTINGS_PRESERVED=true")
        print("LIVE_GROUP_SETTINGS_ROWS=" + str(len(after_groups)))
        print("LIVE_INTEGRITY_CHECK=ok")
        print("LIVE_FOREIGN_KEY_VIOLATIONS=0")
        print("RUNTIME_SMOKE_TEST=passed")
        print("NOCTURNE_LIVE_DEPLOYMENT=success")
        print("SERVICE_STATE=" + final_props.get("ActiveState", "unknown"))
        print("SERVICE_MAIN_PID=" + str(final_pid))
        print("RUNTIME_ENTRYPOINT=" + str(release / "nocturne_bot.py"))
        print("SERVICE_RESTART_COUNT=" + final_props.get("NRestarts", "unknown"))
        print("DATABASE_BACKUP_RETAINED=true")
        print("OLD_RELEASE_PRESERVED=true")
        print("ROLLBACK_UNIT_BACKUP=" + str(unit_backup))
        print("DEPLOY_REPORT=" + str(report_path))
        return 0
    except Exception as exc:
        if runtime_data.exists() or runtime_data.is_symlink():
            try:
                quarantined = quarantine_failed_runtime_data(runtime_data, timestamp + "-failed")
                if quarantined:
                    print("FAILED_RUNTIME_DATA_QUARANTINED=" + str(quarantined))
            except Exception as quarantine_exc:
                print("FAILED_RUNTIME_DATA_QUARANTINE_ERROR=" + type(quarantine_exc).__name__)
        print("UPGRADE_FAILURE=" + type(exc).__name__)
        print("UPGRADE_ERROR=" + str(exc)[-2500:])
        if unit_switched:
            try:
                run(["/usr/bin/systemctl", "stop", SERVICE], timeout=60, label="stop failed upgraded runtime")
            except Exception:
                pass
            database_restored = False
            if database_backup and database_backup.is_file():
                try:
                    verify_core_v2_database(release)
                except Exception:
                    restore_backup(database_backup, LIVE_DB)
                    database_restored = True
                    print("LIVE_DATABASE_RESTORED_FROM_BACKUP=true")
            if not database_restored and database_backup and database_backup.is_file() and previous_groups is not None:
                try:
                    _, _, current_groups = read_database_snapshot()
                    if current_groups != previous_groups:
                        restore_group_settings_from_backup(database_backup)
                        print("GROUP_SETTINGS_RESTORED_FROM_BACKUP=true")
                except Exception as restore_exc:
                    print("GROUP_SETTINGS_RESTORE_ERROR=" + type(restore_exc).__name__)
            rolled_back = rollback_unit(unit_backup, previous_entrypoint)
            print("AUTOMATIC_SERVICE_ROLLBACK=" + ("completed" if rolled_back else "not_confirmed"))
        elif service_stopped:
            if database_backup and database_backup.is_file():
                try:
                    restore_backup(database_backup, LIVE_DB)
                    print("LIVE_DATABASE_RESTORED_FROM_BACKUP=true")
                except Exception as restore_exc:
                    print("LIVE_DATABASE_RESTORE_ERROR=" + type(restore_exc).__name__)
            try:
                run(["/usr/bin/systemctl", "reset-failed", SERVICE], label="reset previous Core v2 service state")
                started_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
                run(["/usr/bin/systemctl", "start", SERVICE], timeout=60, label="restart previous Core v2 service")
                recovered, state = wait_for_service(previous_entrypoint, started_at, 90)
                print("PREVIOUS_CORE_V2_RECOVERY=" + ("active" if recovered else "not-confirmed"))
                print("PREVIOUS_CORE_V2_STATE=" + state)
            except Exception as restart_exc:
                print("PREVIOUS_CORE_V2_RECOVERY_ERROR=" + type(restart_exc).__name__)
        return 2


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
        return deploy_existing_core_v2_runtime(props, pid_text, argv)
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
