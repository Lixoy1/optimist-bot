#!/usr/bin/env python3
"""Read-only, allowlisted diagnostics for the NOCTURNE VPS SSH forced command."""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import shlex
import sqlite3
import stat
import subprocess
import sys
import tempfile
from urllib.parse import quote
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

SERVICE = "nocturne"
REHEARSAL_REPO = "https://github.com/Lixoy1/optimist-bot.git"
REHEARSAL_BRANCH = "integration/nocturne-unified-20261220"
REHEARSAL_COMMIT = "3f928821b7e382c1a9e913002ba4c2e1c9c6bb7a"
DEPLOY_BRANCH = "integration/nocturne-unified-20261220"
DEPLOY_COMMIT = "3f928821b7e382c1a9e913002ba4c2e1c9c6bb7a"
APP_DIR = Path("/opt/nocturne")
PYTHON = APP_DIR / "venv" / "bin" / "python"
JOURNAL_LIMIT = 500

_EXCEPTION_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]*(?:Error|Exception))\b")
_LOCATION_RE = re.compile(r'File "([^"\n]+)", line ([0-9]+)')
_TIME_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}[T ][^ ]+)")
_SIGNATURES = (
    ("invalid_json", re.compile(r"invalid_json", re.I)),
    ("bad_gateway", re.compile(r"bad gateway|\b502\b", re.I)),
    ("rate_limited", re.compile(r"too many requests|\b429\b", re.I)),
    ("timeouts", re.compile(r"timed? out|TimeoutError", re.I)),
    ("connection_errors", re.compile(r"ConnectionError|NetworkError|connection reset", re.I)),
    ("safe_fallbacks", re.compile(r"safe fallback", re.I)),
    ("telegram_server_errors", re.compile(r"TelegramServerError", re.I)),
)
_HASH_EXTENSIONS = {".py", ".json", ".md", ".toml", ".yaml", ".yml", ".txt", ".csv", ".tsv"}
_EXCLUDED_DIRS = {"venv", ".venv", ".git", "__pycache__", ".cache", "backups", "logs"}
_MAX_HASH_FILE_BYTES = 10 * 1024 * 1024


def run_command(args: Sequence[str], timeout: int = 10) -> subprocess.CompletedProcess[str] | None:
    """Run one fixed, allowlisted command without a shell; never expose stderr."""
    try:
        return subprocess.run(
            list(args), check=False, capture_output=True, text=True,
            timeout=timeout, errors="replace",
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def summarize_journal(text: str) -> str:
    """Summarize warnings and metadata-only usage events without exposing message content."""
    counts: collections.Counter[str] = collections.Counter()
    priorities: collections.Counter[str] = collections.Counter()
    events: list[tuple[str, str, str, str]] = []
    records: list[tuple[str, str | None]] = []
    usage_counts: collections.Counter[str] = collections.Counter()
    private_users: set[str] = set()
    groups: dict[str, dict[str, object]] = {}

    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except (json.JSONDecodeError, TypeError):
            time_match = _TIME_RE.match(line)
            timestamp = time_match.group(1) if time_match else "time-unavailable"
            records.append((line, timestamp))
            continue

        if not isinstance(entry, dict):
            continue
        message = entry.get("MESSAGE", "")
        if isinstance(message, list):
            message = "".join(str(part) for part in message)
        elif not isinstance(message, str):
            message = str(message)

        timestamp = "time-unavailable"
        raw_timestamp = entry.get("__REALTIME_TIMESTAMP")
        if raw_timestamp is not None:
            try:
                instant = datetime.fromtimestamp(int(raw_timestamp) / 1_000_000, timezone.utc)
                timestamp = instant.strftime("%Y-%m-%dT%H:%M:%SZ")
            except (TypeError, ValueError, OverflowError, OSError):
                pass

        raw_priority = entry.get("PRIORITY")
        if raw_priority is not None:
            try:
                priority = int(raw_priority)
                if 0 <= priority <= 3:
                    priorities["error_or_worse"] += 1
                elif priority == 4:
                    priorities["warning"] += 1
                elif 5 <= priority <= 7:
                    priorities["notice_info_debug"] += 1
            except (TypeError, ValueError):
                pass
        records.append((message, timestamp))

    for message, timestamp in records:
        usage_payload = None
        marker = "NOCTURNE_USAGE "
        if marker in message:
            raw_payload = message.split(marker, 1)[1].strip()
            try:
                candidate = json.loads(raw_payload)
                if isinstance(candidate, dict):
                    usage_payload = candidate
            except (json.JSONDecodeError, TypeError):
                usage_payload = None

        if usage_payload is not None:
            event_name = str(usage_payload.get("event") or "")
            if event_name in {
                "private_message_received", "reply_sent",
                "group_interaction_received", "group_membership",
            }:
                usage_counts[event_name] += 1

            if event_name == "private_message_received":
                user_ref = str(usage_payload.get("user_ref") or "")
                if re.fullmatch(r"[0-9a-f]{16}", user_ref):
                    private_users.add(user_ref)

            chat_id = str(usage_payload.get("chat_id") or "")
            if (
                usage_payload.get("chat_type") in {"group", "supergroup"}
                and re.fullmatch(r"-?\\d{1,20}", chat_id)
            ):
                group = groups.setdefault(chat_id, {
                    "title": "", "username": "", "interactions": 0,
                    "replies": 0, "membership": "unknown", "last_seen": timestamp,
                })
                title = str(usage_payload.get("chat_title") or "")
                title = "".join(char for char in title if char.isprintable()).strip()[:100]
                username = str(usage_payload.get("chat_username") or "")
                username = username.lstrip("@")
                if re.fullmatch(r"[A-Za-z0-9_]{0,64}", username):
                    group["username"] = username
                if title:
                    group["title"] = title
                if event_name == "group_interaction_received":
                    group["interactions"] = int(group["interactions"]) + 1
                elif event_name == "reply_sent":
                    group["replies"] = int(group["replies"]) + 1
                elif event_name == "group_membership":
                    action = str(usage_payload.get("action") or "")
                    if action in {"added", "removed", "admin_granted", "admin_removed", "status_changed"}:
                        group["membership"] = action
                group["last_seen"] = timestamp

        tags = [name for name, pattern in _SIGNATURES if pattern.search(message)]
        exception_match = _EXCEPTION_RE.search(message)
        location_match = _LOCATION_RE.search(message)
        if exception_match:
            counts["exceptions"] += 1
            counts["exception:" + exception_match.group(1)] += 1
        for tag in tags:
            counts[tag] += 1
        if tags or exception_match or location_match:
            location = (
                Path(location_match.group(1)).name + ":" + location_match.group(2)
                if location_match else "-"
            )
            kind = ",".join(tags) if tags else "traceback"
            exception = exception_match.group(1) if exception_match else "-"
            events.append((timestamp, kind, exception, location))

    output = [f"Journal entries scanned: {len(records)}"]
    if priorities:
        output.append("Priority counts:")
        for name in sorted(priorities):
            output.append(f"  {name}={priorities[name]}")
    if usage_counts:
        output.append("Usage telemetry (metadata only; message bodies omitted):")
        for name in sorted(usage_counts):
            output.append(f"  {name}={usage_counts[name]}")
        output.append(f"  private_unique_users={len(private_users)}")
        output.append(f"  group_chats_seen={len(groups)}")
        if groups:
            output.append("Groups:")
            for chat_id, group in sorted(groups.items(), key=lambda item: str(item[1]["title"]).casefold()):
                title = str(group["title"] or "без названия")
                username = str(group["username"] or "")
                label = f"{title} (@{username})" if username else title
                output.append(
                    f"  {label} | chat_id={chat_id} | "
                    f"interactions={group['interactions']} | replies={group['replies']} | "
                    f"membership={group['membership']} | last_seen={group['last_seen']}"
                )
    if counts:
        output.append("Signature counts:")
        for name in sorted(counts):
            output.append(f"  {name}={counts[name]}")
    else:
        output.append("No recognized warning/error signatures found in this window.")
    if events:
        output.append("Recent sanitized events (raw messages omitted):")
        output.extend("  %s | %s | %s | %s" % event for event in events[-12:])
    return "\\n".join(output)

def code_file_inventory(
    root: Path = APP_DIR,
) -> tuple[list[Path], dict[str, int], dict[str, int]] | None:
    """Collect hashable source/knowledge files and safe aggregate inventory counts."""
    if not root.is_dir():
        return None

    entries: list[Path] = []
    stats: dict[str, int] = {
        "directories_visited": 0,
        "regular_files_seen": 0,
        "excluded_directories": 0,
        "symlink_directories_skipped": 0,
        "symlink_files_skipped": 0,
        "environment_files_skipped": 0,
        "oversized_files_skipped": 0,
        "walk_errors": 0,
    }
    extension_counts: collections.Counter[str] = collections.Counter()

    def record_walk_error(_error: OSError) -> None:
        stats["walk_errors"] += 1

    for current, dirs, filenames in os.walk(
        root, topdown=True, followlinks=False, onerror=record_walk_error
    ):
        stats["directories_visited"] += 1
        base = Path(current)
        included_dirs: list[str] = []
        for directory in dirs:
            directory_path = base / directory
            if directory in _EXCLUDED_DIRS:
                stats["excluded_directories"] += 1
            elif directory_path.is_symlink():
                stats["symlink_directories_skipped"] += 1
            else:
                included_dirs.append(directory)
        dirs[:] = sorted(included_dirs)

        for filename in filenames:
            path = base / filename
            if path.is_symlink():
                stats["symlink_files_skipped"] += 1
                continue
            if filename.startswith(".env"):
                stats["environment_files_skipped"] += 1
                continue

            stats["regular_files_seen"] += 1
            if path.suffix not in _HASH_EXTENSIONS:
                continue
            try:
                if path.stat().st_size <= _MAX_HASH_FILE_BYTES:
                    entries.append(path)
                    extension_counts[path.suffix.lower()] += 1
                else:
                    stats["oversized_files_skipped"] += 1
            except OSError:
                continue

    return entries, stats, dict(extension_counts)


def code_fingerprint(
    root: Path = APP_DIR, entries: Sequence[Path] | None = None
) -> tuple[str, int] | None:
    """Hash source/knowledge files without printing names or reading env/db/log files."""
    if not root.is_dir():
        return None
    if entries is None:
        inventory = code_file_inventory(root)
        if inventory is None:
            return None
        entries = inventory[0]
    if not entries:
        return hashlib.sha256(b"").hexdigest(), 0

    aggregate = hashlib.sha256()
    count = 0
    for path in sorted(entries):
        try:
            file_hash = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    file_hash.update(chunk)
            relative = path.relative_to(root).as_posix().encode("utf-8", "replace")
            aggregate.update(relative + b"\0" + file_hash.digest() + b"\n")
            count += 1
        except (OSError, ValueError):
            continue
    return aggregate.hexdigest(), count


_LAYOUT_TOP_LEVELS = {
    "nocturne", "knowledge", "data", "guides", "app", "src",
    "assets", "core", "deploy", "tests",
}
_PATH_PROBES = (
    ("standalone_entrypoint", APP_DIR / "nocturne_bot.py", True),
    ("runtime_bot_module", APP_DIR / "nocturne" / "bot.py", True),
    ("knowledge_manifest", APP_DIR / "nocturne" / "data" / "knowledge_base" / "manifest.json", True),
    ("knowledge_facts", APP_DIR / "nocturne" / "data" / "knowledge_base" / "facts.json", True),
    ("community_guides", APP_DIR / "nocturne" / "data" / "guides" / "community", True),
    ("legacy_knowledge_dir", APP_DIR / "knowledge" / "vampire_new_moon", True),
    ("legacy_virtualenv", APP_DIR / "venv" / "bin" / "python", True),
    ("release_virtualenv", APP_DIR / ".venv" / "bin" / "python", True),
    ("persistent_database", Path("/var/lib/nocturne/nocturne.sqlite3"), True),
    ("system_environment_file", Path("/etc/nocturne/nocturne.env"), False),
    ("legacy_environment_file", APP_DIR / ".env", False),
)


def extract_process_entrypoint(argv: Sequence[str], cwd: Path = APP_DIR) -> str:
    """Return only a sanitized Python script/module identifier, never raw arguments."""
    values = [str(value) for value in argv]
    if not values:
        return "python-no-process-arguments"

    index = 1  # argv[0] is the interpreter executable.
    while index < len(values):
        value = values[index]
        if value in {"-c", "--command"}:
            return "python-inline"
        if value == "-m":
            module = values[index + 1] if index + 1 < len(values) else ""
            if re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", module):
                return "module:" + module
            return "module:unavailable"
        if value == "--":
            index += 1
            break
        if value in {"-W", "-X"}:
            index += 2
            continue
        if value in {"-u", "-B", "-s", "-S", "-E", "-I", "-O", "-OO", "-q", "-b"}:
            index += 1
            continue
        if value.startswith("-"):
            if value.startswith(("-X", "-W")):
                index += 1
                continue
            return "python-unrecognized-option"
        if value == "-":
            return "python-stdin"

        candidate_path = Path(value)
        if not candidate_path.is_absolute():
            candidate_path = cwd / candidate_path
        candidate = Path(os.path.abspath(os.path.normpath(str(candidate_path))))
        try:
            relative = candidate.relative_to(APP_DIR)
        except ValueError:
            # Expose only the normalized script path, never argv values or source contents.
            if _SAFE_PATH_RE.fullmatch(candidate.as_posix()):
                return "external-script:" + candidate.as_posix()
            return "python-script-outside-app-dir"
        if candidate.suffix.lower() == ".py":
            return (APP_DIR / relative).as_posix()
        return "python-script-nonpy"
    return "python-no-script-argument"


def systemd_execstart_entrypoint(value: str) -> str:
    """Parse systemd's ExecStart property, then expose only a safe entrypoint label."""
    if not value:
        return "unavailable"
    match = re.search(
        r"argv\[\]=(.*?)(?:\s*;\s*[A-Za-z_][A-Za-z0-9_]*=|\s*}\s*$)",
        value,
    )
    if not match:
        return "systemd-execstart-unparsed"
    try:
        argv = shlex.split(match.group(1), posix=True)
    except ValueError:
        return "systemd-execstart-unparsed"
    return extract_process_entrypoint(argv)


def process_entrypoint(pid_text: str) -> str:
    """Read procfs argv but expose only an app-local script/module identifier."""
    if not pid_text.isdigit() or int(pid_text) <= 0:
        return "unavailable"
    try:
        raw = Path(f"/proc/{pid_text}/cmdline").read_bytes()
    except OSError:
        return "unavailable"
    argv = [os.fsdecode(part) for part in raw.split(b"\0") if part]
    try:
        cwd = Path(os.readlink(f"/proc/{pid_text}/cwd"))
    except OSError:
        cwd = APP_DIR
    return extract_process_entrypoint(argv, cwd=cwd)




_SAFE_USER_RE = re.compile(r"[a-z_][a-z0-9_-]{0,31}")


def process_environment_summary(
    pid_text: str, proc_root: Path = Path("/proc"),
    env_file: Path = APP_DIR / ".env",
) -> dict[str, str] | None:
    """Expose only allowlisted non-secret runtime paths and boolean feature state."""
    if not pid_text.isdigit() or int(pid_text) <= 0:
        return None
    try:
        raw = (proc_root / pid_text / "environ").read_bytes()
    except OSError:
        return None

    allowed = {
        "NOCTURNE_ROOT", "NOCTURNE_DATA_DIR",
        "NOCTURNE_ASSETS_DIR", "NOCTURNE_DATABASE_PATH",
        "NOCTURNE_CORE_V2_ENABLED", "NOCTURNE_CORE_V2_AUTO_MIGRATE",
        "NOCTURNE_SYNC_ENABLED", "NOCTURNE_SYNC_ON_START",
        "NOCTURNE_WEB_SEARCH_ENABLED",
        "NOCTURNE_BOT_TOKEN", "DEEPSEEK_API_KEY",
        "OPENROUTER_API_KEY", "GROQ_API_KEY", "NOCTURNE_TAVILY_API_KEY",
    }
    values: dict[str, str] = {}
    # dotenv values are loaded after process start and may not appear in procfs environ.
    # Parse only allowlisted keys and never return any secret value.
    try:
        if env_file.is_file() and not env_file.is_symlink() and env_file.stat().st_size <= 128 * 1024:
            for line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("export "):
                    line = line[7:].lstrip()
                key_raw, separator, value = line.partition("=")
                key = key_raw.strip()
                if separator and key in allowed:
                    value = value.strip()
                    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
                        value = value[1:-1]
                    values[key] = value
    except OSError:
        pass

    for item in raw.split(b"\0"):
        if b"=" not in item:
            continue
        key_raw, value_raw = item.split(b"=", 1)
        key = os.fsdecode(key_raw)
        if key in allowed:
            values[key] = os.fsdecode(value_raw)

    result: dict[str, str] = {}
    for key in (
        "NOCTURNE_ROOT", "NOCTURNE_DATA_DIR",
        "NOCTURNE_ASSETS_DIR", "NOCTURNE_DATABASE_PATH",
    ):
        value = values.get(key)
        if value:
            result[key] = value if _SAFE_PATH_RE.fullmatch(value) else "redacted-invalid-path"

    for key in (
        "NOCTURNE_CORE_V2_ENABLED", "NOCTURNE_CORE_V2_AUTO_MIGRATE",
        "NOCTURNE_SYNC_ENABLED", "NOCTURNE_SYNC_ON_START",
        "NOCTURNE_WEB_SEARCH_ENABLED",
    ):
        value = values.get(key)
        if value is not None:
            result[key] = "true" if value.strip().lower() in {"1", "true", "yes", "on"} else "false"

    for key in (
        "NOCTURNE_BOT_TOKEN", "DEEPSEEK_API_KEY",
        "OPENROUTER_API_KEY", "GROQ_API_KEY", "NOCTURNE_TAVILY_API_KEY",
    ):
        result[key + "_CONFIGURED"] = "true" if values.get(key, "").strip() else "false"
    return result


def external_repository_summary(
    entrypoint: str,
    user: str = "optimist",
    repo: Path = Path("/opt/optimist/repo"),
) -> dict[str, str] | None:
    """Report identity of the one observed external checkout without reading secrets."""
    prefix = "external-script:"
    if not entrypoint.startswith(prefix) or not _SAFE_USER_RE.fullmatch(user):
        return None
    expected = repo / "nocturne_bot.py"
    candidate = Path(entrypoint[len(prefix):])
    if candidate != expected or repo.is_symlink() or expected.is_symlink():
        return None
    try:
        metadata = expected.stat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > 2 * 1024 * 1024:
            return None
        digest = hashlib.sha256(expected.read_bytes()).hexdigest()
    except OSError:
        return None

    def git_value(*args: str) -> str:
        command = (
            "runuser", "-u", user, "--", "git", "-c", "core.fsmonitor=false",
            "-C", str(repo), *args,
        )
        result = run_command(command, timeout=8)
        if not result or result.returncode != 0:
            return "unavailable"
        return result.stdout.strip()

    commit = git_value("rev-parse", "--verify", "HEAD")
    if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
        commit = "unavailable"
    branch_name = git_value("symbolic-ref", "--quiet", "--short", "HEAD")
    if not re.fullmatch(r"[A-Za-z0-9._/-]{1,160}", branch_name):
        branch_name = "detached-or-unavailable"
    status = git_value("status", "--porcelain=v1", "--untracked-files=no")
    changed = str(len([line for line in status.splitlines() if line.strip()])) if status != "unavailable" else "unavailable"
    return {
        "repo": str(repo),
        "commit": commit,
        "branch": branch_name,
        "tracked_changes": changed,
        "entrypoint_bytes": str(metadata.st_size),
        "entrypoint_sha256": digest,
    }


def sqlite_schema_summary(path: Path) -> dict[str, str] | None:
    """Inspect SQLite structural metadata in read-only/query-only mode; never read rows."""
    if path.name.endswith(("-wal", "-shm", "-journal")) or not _SQLITE_HANDLE_RE.search(str(path)):
        return None
    try:
        if path.is_symlink() or not path.is_file() or not path.is_absolute():
            return None
        uri = "file:" + quote(path.as_posix(), safe="/") + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            conn.execute("PRAGMA query_only=ON")
            check = str(conn.execute("PRAGMA quick_check").fetchone()[0])
            tables = [
                str(row[0]) for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite_%' ORDER BY name"
                ).fetchall()
            ]
            migration_table = "nocturne_core_schema_migrations"
            version = "not-installed"
            if migration_table in tables:
                row = conn.execute(
                    f"SELECT MAX(version) FROM {migration_table}"
                ).fetchone()
                version = str(row[0]) if row and row[0] is not None else "empty"
            return {
                "quick_check": check,
                "table_count": str(len(tables)),
                "tables": ",".join(tables[:80]) + (",..." if len(tables) > 80 else ""),
                "core_v2_schema_version": version,
            }
        finally:
            conn.close()
    except (OSError, sqlite3.Error, ValueError):
        return {"quick_check": "unavailable", "table_count": "unavailable",
                "tables": "unavailable", "core_v2_schema_version": "unavailable"}


def describe_path_metadata(path: Path, *, include_size: bool = True) -> str:
    """Describe a fixed path without following symlinks or reading file contents."""
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unavailable"

    if stat.S_ISLNK(metadata.st_mode):
        kind = "symlink"
    elif stat.S_ISDIR(metadata.st_mode):
        kind = "directory"
    elif stat.S_ISREG(metadata.st_mode):
        kind = "file"
    else:
        kind = "other"

    fields = [
        kind,
        f"uid={metadata.st_uid}",
        f"gid={metadata.st_gid}",
        f"mode={stat.S_IMODE(metadata.st_mode):04o}",
    ]
    if include_size and kind == "file":
        fields.append(f"bytes={metadata.st_size}")
    return ", ".join(fields)


def file_layout_summary(root: Path = APP_DIR) -> dict[str, object] | None:
    """Count safe file-layout metadata only; never emit filenames or file contents."""
    if not root.is_dir():
        return None

    top_level: collections.Counter[str] = collections.Counter()
    extensions: collections.Counter[str] = collections.Counter()
    stats = {
        "regular_files": 0,
        "environment_files_skipped": 0,
        "symlink_files_skipped": 0,
        "walk_errors": 0,
    }

    def record_walk_error(_error: OSError) -> None:
        stats["walk_errors"] += 1

    for current, dirs, filenames in os.walk(
        root, topdown=True, followlinks=False, onerror=record_walk_error
    ):
        base = Path(current)
        included_dirs: list[str] = []
        for directory in dirs:
            child = base / directory
            if directory in _EXCLUDED_DIRS or child.is_symlink():
                continue
            included_dirs.append(directory)
        dirs[:] = sorted(included_dirs)

        for filename in filenames:
            path = base / filename
            if path.is_symlink():
                stats["symlink_files_skipped"] += 1
                continue
            if filename.startswith(".env"):
                stats["environment_files_skipped"] += 1
                continue
            try:
                metadata = path.lstat()
            except OSError:
                continue
            if not stat.S_ISREG(metadata.st_mode):
                continue

            stats["regular_files"] += 1
            relative = path.relative_to(root)
            if len(relative.parts) == 1:
                category = "root"
            else:
                first = relative.parts[0]
                category = first if first in _LAYOUT_TOP_LEVELS else "other"
            top_level[category] += 1
            extensions[path.suffix.lower() or "[no_extension]"] += 1

    return {
        "stats": stats,
        "top_level": dict(sorted(top_level.items())),
        "extensions": dict(sorted(extensions.items())),
    }


_SENSITIVE_PATH_RE = re.compile(
    r"(?:token|secret|credential|private|password|passwd|cookie|session|auth|oauth|"
    r"api[_-]?key|\.env|\.pem|\.key|\.crt|backup|dump|\blog\b|config)",
    re.I,
)
_SAFE_PATH_RE = re.compile(r"[A-Za-z0-9._/() -]{1,240}")


def safe_file_inventory(
    root: Path = APP_DIR, limit: int = 80
) -> tuple[list[dict[str, object]], dict[str, int]] | None:
    """List bounded filesystem names and metadata only; never open file contents."""
    if not root.is_dir():
        return None

    items: list[dict[str, object]] = []
    stats = {
        "regular_files_seen": 0,
        "environment_files_skipped": 0,
        "sensitive_paths_skipped": 0,
        "unsafe_names_skipped": 0,
        "symlink_files_skipped": 0,
        "excluded_directories": 0,
        "walk_errors": 0,
        "truncated_items": 0,
    }

    def record_walk_error(_error: OSError) -> None:
        stats["walk_errors"] += 1

    for current, dirs, filenames in os.walk(
        root, topdown=True, followlinks=False, onerror=record_walk_error
    ):
        base = Path(current)
        included_dirs: list[str] = []
        for directory in dirs:
            child = base / directory
            if directory in _EXCLUDED_DIRS:
                stats["excluded_directories"] += 1
            elif child.is_symlink():
                continue
            else:
                included_dirs.append(directory)
        dirs[:] = sorted(included_dirs)

        for filename in filenames:
            path = base / filename
            if path.is_symlink():
                stats["symlink_files_skipped"] += 1
                continue
            relative = path.relative_to(root).as_posix()
            if filename.startswith(".env"):
                stats["environment_files_skipped"] += 1
                continue
            if _SENSITIVE_PATH_RE.search(relative):
                stats["sensitive_paths_skipped"] += 1
                continue
            if not _SAFE_PATH_RE.fullmatch(relative):
                stats["unsafe_names_skipped"] += 1
                continue
            try:
                metadata = path.lstat()
            except OSError:
                continue
            if not stat.S_ISREG(metadata.st_mode):
                continue
            stats["regular_files_seen"] += 1
            if len(items) >= max(0, limit):
                stats["truncated_items"] += 1
                continue
            modified = datetime.fromtimestamp(
                metadata.st_mtime, timezone.utc
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
            items.append({
                "path": relative,
                "bytes": metadata.st_size,
                "uid": metadata.st_uid,
                "gid": metadata.st_gid,
                "mode": f"{stat.S_IMODE(metadata.st_mode):04o}",
                "modified_utc": modified,
            })

    items.sort(key=lambda item: str(item["path"]))
    return items, stats


_SQLITE_HANDLE_RE = re.compile(
    r"\.(?:sqlite3?|db)(?:-(?:wal|shm|journal))?$",
    re.I,
)


def process_sqlite_handle_inventory(
    pid_text: str,
    proc_root: Path = Path("/proc"),
    limit: int = 24,
) -> tuple[list[dict[str, object]], dict[str, int]] | None:
    """Identify open SQLite files by procfs descriptor metadata only."""
    if not pid_text.isdigit() or int(pid_text) <= 0:
        return None
    fd_dir = proc_root / pid_text / "fd"
    try:
        descriptors = sorted(
            (entry for entry in fd_dir.iterdir() if entry.name.isdigit()),
            key=lambda entry: int(entry.name),
        )
    except OSError:
        return None

    items: list[dict[str, object]] = []
    stats = {
        "fd_entries_scanned": len(descriptors),
        "non_sqlite_targets_skipped": 0,
        "sensitive_paths_skipped": 0,
        "unsafe_paths_skipped": 0,
        "metadata_errors": 0,
        "truncated_items": 0,
    }
    for descriptor in descriptors:
        try:
            target = os.readlink(descriptor)
        except OSError:
            stats["metadata_errors"] += 1
            continue

        deleted = target.endswith(" (deleted)")
        clean_target = target[:-10] if deleted else target
        if not clean_target.startswith("/") or not _SQLITE_HANDLE_RE.search(clean_target):
            stats["non_sqlite_targets_skipped"] += 1
            continue
        if _SENSITIVE_PATH_RE.search(clean_target):
            stats["sensitive_paths_skipped"] += 1
            continue
        if not _SAFE_PATH_RE.fullmatch(clean_target):
            stats["unsafe_paths_skipped"] += 1
            continue
        try:
            metadata = os.stat(descriptor)
        except OSError:
            stats["metadata_errors"] += 1
            continue
        if not stat.S_ISREG(metadata.st_mode):
            stats["non_sqlite_targets_skipped"] += 1
            continue
        if len(items) >= max(0, limit):
            stats["truncated_items"] += 1
            continue

        modified = datetime.fromtimestamp(
            metadata.st_mtime, timezone.utc
        ).strftime("%Y-%m-%dT%H:%M:%SZ")
        items.append({
            "fd": descriptor.name,
            "path": clean_target,
            "deleted": deleted,
            "bytes": metadata.st_size,
            "uid": metadata.st_uid,
            "gid": metadata.st_gid,
            "mode": f"{stat.S_IMODE(metadata.st_mode):04o}",
            "modified_utc": modified,
        })

    items.sort(key=lambda item: (str(item["path"]), str(item["fd"])))
    return items, stats


def expected_path_inventory() -> list[tuple[str, str]]:
    """Check only fixed NOCTURNE paths; environment contents are never opened."""
    return [
        (label, describe_path_metadata(path, include_size=include_size))
        for label, path, include_size in _PATH_PROBES
    ]

def python_version_command() -> tuple[str, ...]:
    """Never execute the application virtualenv interpreter with root privileges."""
    if os.geteuid() == 0:
        return ("runuser", "-u", "optimist", "--", str(PYTHON), "--version")
    return (str(PYTHON), "--version")


def python_environment_command() -> tuple[str, ...]:
    """Report interpreter and venv identity using a fixed, non-application snippet."""
    probe = (
        "import sys; "
        "print('Executable=' + sys.executable); "
        "print('Prefix=' + sys.prefix); "
        "print('BasePrefix=' + sys.base_prefix); "
        "print('Virtualenv=' + str(sys.prefix != sys.base_prefix))"
    )
    command = (str(PYTHON), "-c", probe)
    if os.geteuid() == 0:
        return ("runuser", "-u", "optimist", "--", *command)
    return command



def create_sqlite_backup(source_path: Path, destination_path: Path) -> dict[str, str]:
    """Create and verify an online SQLite backup; never overwrite existing files."""
    source = source_path
    target = destination_path
    if not source.is_absolute() or not target.is_absolute():
        raise ValueError("Backup paths must be absolute")
    if source.is_symlink() or not source.is_file():
        raise FileNotFoundError("Active SQLite source is unavailable or unsafe")
    if target.exists() or target.is_symlink():
        raise FileExistsError("Refusing to overwrite an existing backup")
    if not target.parent.is_dir() or target.parent.is_symlink():
        raise FileNotFoundError("Protected backup directory is unavailable")

    temp_fd, temp_name = tempfile.mkstemp(
        prefix=".nocturne-live-", suffix=".sqlite3.tmp", dir=str(target.parent)
    )
    os.close(temp_fd)
    temporary = Path(temp_name)
    os.chmod(temporary, 0o600)
    source_connection = None
    target_connection = None
    try:
        uri = "file:" + quote(source.as_posix(), safe="/") + "?mode=ro"
        source_connection = sqlite3.connect(uri, uri=True, timeout=30)
        source_connection.execute("PRAGMA query_only=ON")
        target_connection = sqlite3.connect(str(temporary), timeout=30)
        source_connection.backup(target_connection, pages=128, sleep=0.1)
        target_connection.commit()
        integrity = str(target_connection.execute("PRAGMA integrity_check").fetchone()[0])
        if integrity != "ok":
            raise sqlite3.DatabaseError("Backup integrity check did not return ok")
        target_connection.close()
        target_connection = None
        source_connection.close()
        source_connection = None
        os.chmod(temporary, 0o600)
        if target.exists():
            raise FileExistsError("Refusing to overwrite an existing backup")
        os.replace(temporary, target)
        metadata = target.stat()
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        return {
            "backup_path": str(target),
            "backup_bytes": str(metadata.st_size),
            "backup_sha256": digest,
            "integrity_check": integrity,
            "mode": f"{stat.S_IMODE(metadata.st_mode):04o}",
        }
    except Exception:
        if target_connection is not None:
            target_connection.close()
        if source_connection is not None:
            source_connection.close()
        temporary.unlink(missing_ok=True)
        raise


def backup_live_database() -> int:
    """Back up the one SQLite database currently held open by the NOCTURNE service."""
    status = run_command((
        "systemctl", "show", SERVICE, "--no-pager",
        "--property=MainPID", "--property=User",
    ))
    if not status or status.returncode != 0:
        print("Backup refused: service process metadata unavailable.")
        return 2
    properties = dict(
        line.split("=", 1) for line in status.stdout.splitlines() if "=" in line
    )
    pid = properties.get("MainPID", "")
    user = properties.get("User", "optimist")
    if not pid.isdigit() or int(pid) <= 0 or not _SAFE_USER_RE.fullmatch(user):
        print("Backup refused: NOCTURNE is not running with a valid service identity.")
        return 2

    inventory = process_sqlite_handle_inventory(pid)
    if inventory is None:
        print("Backup refused: active SQLite descriptors could not be inspected.")
        return 2
    items, _stats = inventory
    candidates = sorted({
        str(item["path"])
        for item in items
        if str(item["path"]).endswith((".sqlite", ".sqlite3", ".db"))
        and not bool(item["deleted"])
    })
    environment = process_environment_summary(pid) or {}
    configured_path = environment.get("NOCTURNE_DATABASE_PATH")
    if configured_path:
        if configured_path not in candidates:
            print("Backup refused: configured database path does not match an active database descriptor.")
            return 2
        source = Path(configured_path)
    elif len(candidates) == 1:
        source = Path(candidates[0])
    else:
        print("Backup refused: active database path is ambiguous.")
        return 2

    backup_dir = Path("/var/backups/nocturne")
    try:
        backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory_stat = backup_dir.lstat()
        if not stat.S_ISDIR(directory_stat.st_mode) or stat.S_ISLNK(directory_stat.st_mode):
            raise OSError("Backup directory is not a real directory")
        if directory_stat.st_uid != 0:
            raise OSError("Backup directory is not root-owned")
        os.chmod(backup_dir, 0o700)
    except OSError:
        print("Backup refused: could not secure /var/backups/nocturne.")
        return 2

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination = backup_dir / f"nocturne-live-{stamp}-{pid}.sqlite3"
    try:
        report = create_sqlite_backup(source, destination)
    except Exception as exc:
        # Emit the exception class only; do not leak paths, SQL values, or contents.
        print("Backup failed: " + type(exc).__name__)
        return 2

    print("NOCTURNE live SQLite backup completed.")
    print("source_database=" + str(source))
    for key, value in report.items():
        print(f"{key}={value}")
    print("service_state=unchanged")
    print("database_rows_or_contents=not_printed")
    return 0



def core_v2_rehearsal() -> int:
    """Run the release migration/import pipeline on a disposable copy of the newest verified backup."""
    backup_dir = Path("/var/backups/nocturne")
    try:
        candidates = [
            path for path in backup_dir.glob("nocturne-live-*.sqlite3")
            if path.is_file() and not path.is_symlink()
        ]
        if not candidates:
            print("Rehearsal refused: no live backup file exists.")
            return 2
        backup = max(candidates, key=lambda path: path.stat().st_mtime_ns)
        metadata = backup.lstat()
        if (
            not stat.S_ISREG(metadata.st_mode)
            or metadata.st_uid != 0
            or stat.S_IMODE(metadata.st_mode) != 0o600
        ):
            print("Rehearsal refused: newest backup is not root-owned mode 0600.")
            return 2

        git = Path("/usr/bin/git")
        python = Path("/usr/bin/python3.12")
        if not git.is_file() or not python.is_file():
            print("Rehearsal refused: required system Git/Python executable is unavailable.")
            return 2

        with tempfile.TemporaryDirectory(
            prefix="nocturne-core-v2-rehearsal-", dir="/var/tmp"
        ) as temporary:
            root = Path(temporary)
            os.chmod(root, 0o700)
            checkout = root / "repo"
            clone = subprocess.run(
                [
                    str(git), "clone", "--quiet", "--depth", "1",
                    "--single-branch", "--branch", REHEARSAL_BRANCH,
                    REHEARSAL_REPO, str(checkout),
                ],
                check=False, capture_output=True, text=True, timeout=300,
                errors="replace",
                env={
                    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/sbin:/bin",
                    "LC_ALL": "C", "HOME": str(root), "GIT_TERMINAL_PROMPT": "0",
                },
            )
            if clone.returncode != 0:
                print("Rehearsal failed: release checkout could not be downloaded.")
                return 2
            revision = subprocess.run(
                [str(git), "-C", str(checkout), "rev-parse", "HEAD"],
                check=False, capture_output=True, text=True, timeout=15,
                errors="replace",
                env={
                    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/sbin:/bin",
                    "LC_ALL": "C", "HOME": str(root),
                },
            )
            actual_revision = revision.stdout.strip() if revision.returncode == 0 else "unavailable"
            if actual_revision != REHEARSAL_COMMIT:
                print("Rehearsal refused: release checkout commit differs from audited revision.")
                print("Expected release commit: " + REHEARSAL_COMMIT)
                print("Downloaded release commit: " + actual_revision)
                return 2
            script = checkout / "ops" / "nocturne_core_v2_rehearsal.py"
            if not script.is_file():
                print("Rehearsal refused: isolated rehearsal script is missing.")
                return 2
            print("Running Core v2 rehearsal against a disposable copy of " + backup.name)
            result = subprocess.run(
                [
                    str(python), str(script),
                    "--backup", str(backup),
                    "--repo", str(checkout),
                ],
                check=False, capture_output=True, text=True, timeout=1200,
                errors="replace",
                env={
                    "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/sbin:/bin",
                    "LC_ALL": "C", "HOME": str(root), "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTHONNOUSERSITE": "1",
                },
            )
            if result.stdout.strip():
                print(result.stdout.strip())
            if result.returncode != 0:
                print("Rehearsal command failed with exit=" + str(result.returncode))
                if result.stderr.strip():
                    print("Rehearsal error: " + result.stderr.strip()[-3000:])
                return 2
            return 0
    except Exception as exc:
        print("Rehearsal failed: " + type(exc).__name__ + ".")
        return 2



def core_v2_deploy() -> int:
    """Run the pinned transactional Core v2 release cutover."""
    if len(DEPLOY_COMMIT) != 40 or any(ch not in "0123456789abcdef" for ch in DEPLOY_COMMIT):
        print("Deployment refused: audited release commit pin is not configured.")
        return 2
    git = Path("/usr/bin/git")
    python = Path("/usr/bin/python3.12")
    if not git.is_file() or not python.is_file():
        print("Deployment refused: system Git/Python 3.12 is unavailable.")
        return 2
    try:
        with tempfile.TemporaryDirectory(prefix="nocturne-core-v2-deploy-", dir="/var/tmp") as temporary:
            root = Path(temporary)
            os.chmod(root, 0o700)
            checkout = root / "repo"
            env = {
                "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "LC_ALL": "C", "HOME": str(root), "GIT_TERMINAL_PROMPT": "0",
            }
            clone = subprocess.run(
                [
                    str(git), "clone", "--quiet", "--depth", "1",
                    "--single-branch", "--branch", DEPLOY_BRANCH,
                    REHEARSAL_REPO, str(checkout),
                ],
                check=False, capture_output=True, text=True, timeout=300,
                errors="replace", env=env,
            )
            if clone.returncode != 0:
                print("Deployment failed: pinned release checkout could not be downloaded.")
                if clone.stderr.strip():
                    print("Git clone diagnostic: " + clone.stderr.strip()[-2000:])
                elif clone.stdout.strip():
                    print("Git clone diagnostic: " + clone.stdout.strip()[-2000:])
                print("DEPLOY_STAGE=release_checkout")
                print("DEPLOY_GIT_EXIT=" + str(clone.returncode))
                return 2
            revision = subprocess.run(
                [str(git), "-C", str(checkout), "rev-parse", "HEAD"],
                check=False, capture_output=True, text=True, timeout=15,
                errors="replace", env=env,
            )
            actual = revision.stdout.strip() if revision.returncode == 0 else "unavailable"
            if actual != DEPLOY_COMMIT:
                print("Deployment refused: downloaded release differs from the audited commit.")
                print("Expected release commit: " + DEPLOY_COMMIT)
                print("Downloaded release commit: " + actual)
                return 2
            script = checkout / "ops" / "nocturne_core_v2_deploy.py"
            if not script.is_file():
                print("Deployment refused: transactional deployment script is missing.")
                return 2
            result = subprocess.run(
                [str(python), str(script), "--release-commit", DEPLOY_COMMIT],
                check=False, capture_output=True, text=True, timeout=2400,
                errors="replace", env=env,
            )
            if result.stdout.strip():
                print(result.stdout.strip())
            if result.stderr.strip():
                print(result.stderr.strip()[-3000:])
            return result.returncode
    except Exception as exc:
        print("Deployment failed: " + type(exc).__name__ + ".")
        return 2


def print_section(title: str) -> None:
    print(f"\n===== {title} =====")


def main() -> int:
    requested_command = os.environ.get("SSH_ORIGINAL_COMMAND", "").strip()
    if not requested_command and len(sys.argv) == 2:
        requested_command = sys.argv[1].strip()
    if requested_command == "ssh-gateway-check":
        print("NOCTURNE_SSH_GATEWAY=ready")
        print("FORCED_COMMAND_DISPATCH=verified")
        return 0
    if requested_command == "backup-live-db":
        return backup_live_database()
    if requested_command == "rehearse-core-v2":
        return core_v2_rehearsal()
    if requested_command == "deploy-core-v2":
        return core_v2_deploy()
    if requested_command not in {"", "diagnostics"}:
        print("Unsupported NOCTURNE operations command.")
        return 2

    print_section("NOCTURNE DIAGNOSTICS")
    now = run_command(("date", "-u", "+%Y-%m-%dT%H:%M:%SZ"))
    print("UTC: " + (now.stdout.strip() if now else "unavailable"))
    host = run_command(("hostname", "-f"))
    if not host or host.returncode != 0:
        host = run_command(("hostname",))
    print("Host: " + (host.stdout.strip() if host and host.returncode == 0 else "unavailable"))
    uptime = run_command(("uptime", "-p"))
    print("Uptime: " + (uptime.stdout.strip() if uptime and uptime.returncode == 0 else "unavailable"))

    print_section("HOST RESOURCES")
    disk = run_command(("df", "-h", "--", str(APP_DIR)))
    if disk and disk.returncode == 0:
        print("\n".join(disk.stdout.splitlines()[:2]))
    else:
        print("Disk usage unavailable.")
    memory = run_command(("free", "-h"))
    if memory and memory.returncode == 0:
        print("\n".join(memory.stdout.splitlines()[:2]))
    else:
        print("Memory usage unavailable.")

    print_section("SYSTEMD SERVICE")
    props = (
        "ActiveState", "SubState", "MainPID", "User", "WorkingDirectory",
        "FragmentPath", "ExecMainStartTimestamp", "NRestarts", "EnvironmentFiles",
    )
    status = run_command((
        "systemctl", "show", SERVICE, "--no-pager",
        *[f"--property={name}" for name in props],
    ))
    values: dict[str, str] = {}
    if status and status.returncode == 0:
        allowed = set(props)
        for line in status.stdout.splitlines():
            key, separator, value = line.partition("=")
            if separator and key in allowed:
                values[key] = value
        for key in props:
            print(f"{key}={values.get(key, 'unavailable')}")
    else:
        print("systemd service status unavailable.")

    print_section("PROCESS")
    pid_text = values.get("MainPID", "")
    if pid_text.isdigit() and int(pid_text) > 0:
        process = run_command((
            "ps", "-p", pid_text, "-o", "pid=,etimes=,pcpu=,pmem=,rss=,stat=,comm=",
        ))
        print(
            process.stdout.strip()
            if process and process.returncode == 0 and process.stdout.strip()
            else "Process details unavailable."
        )
        for label, link in (
            ("Executable", f"/proc/{pid_text}/exe"),
            ("Working directory", f"/proc/{pid_text}/cwd"),
        ):
            try:
                print(f"{label}: {os.readlink(link)}")
            except OSError:
                print(f"{label}: unavailable")
        print("Application entrypoint (process argv): " + process_entrypoint(pid_text))
    else:
        print("Main process is not running or PID is unavailable.")

    execstart = run_command((
        "systemctl", "show", SERVICE, "--property=ExecStart", "--value",
    ))
    print(
        "Application entrypoint (systemd ExecStart): "
        + systemd_execstart_entrypoint(execstart.stdout.strip())
        if execstart and execstart.returncode == 0
        else "Application entrypoint (systemd ExecStart): unavailable"
    )

    print_section("ACTIVE SQLITE FILE DESCRIPTORS (METADATA ONLY)")
    sqlite_inventory = process_sqlite_handle_inventory(pid_text)
    if sqlite_inventory is None:
        print("Active SQLite handles unavailable.")
    else:
        sqlite_items, sqlite_stats = sqlite_inventory
        if sqlite_items:
            for item in sqlite_items:
                print(
                    f"fd={item['fd']} path={item['path']!r} "
                    f"deleted={item['deleted']} bytes={item['bytes']} "
                    f"uid={item['uid']} gid={item['gid']} mode={item['mode']} "
                    f"modified_utc={item['modified_utc']}"
                )
        else:
            print("No open SQLite database/WAL/SHM file descriptors identified.")
        print("SQLite fd entries scanned=" + str(sqlite_stats["fd_entries_scanned"]))
        print("SQLite sensitive paths skipped=" + str(sqlite_stats["sensitive_paths_skipped"]))
        print("SQLite unsafe paths skipped=" + str(sqlite_stats["unsafe_paths_skipped"]))
        print("SQLite metadata errors=" + str(sqlite_stats["metadata_errors"]))
        print("SQLite truncated items=" + str(sqlite_stats["truncated_items"]))


    print_section("LIVE PROCESS ENVIRONMENT (ALLOWLISTED VALUES ONLY)")
    environment_summary = process_environment_summary(pid_text)
    if environment_summary is None:
        print("Process environment unavailable.")
    else:
        for key in sorted(environment_summary):
            print(f"{key}={environment_summary[key]}")

    print_section("EXTERNAL APPLICATION CHECKOUT")
    external_summary = external_repository_summary(
        process_entrypoint(pid_text), values.get("User", "optimist")
    )
    if external_summary is None:
        print("External repository identity not applicable or unavailable.")
    else:
        for key, value in external_summary.items():
            print(f"{key}={value}")

    print_section("ACTIVE DATABASE STRUCTURE (READ-ONLY METADATA)")
    database_paths = sorted({
        str(item["path"])
        for item in (sqlite_inventory[0] if sqlite_inventory else [])
        if str(item["path"]).endswith((".sqlite", ".sqlite3", ".db"))
        and not bool(item["deleted"])
    })
    if not database_paths:
        print("No active SQLite database file identified.")
    for database_path in database_paths:
        summary = sqlite_schema_summary(Path(database_path))
        print(f"database={database_path}")
        if summary is None:
            print("Database structure unavailable.")
        else:
            for key, value in summary.items():
                print(f"{key}={value}")

    print_section("PYTHON RUNTIME")
    if PYTHON.is_file() and os.access(PYTHON, os.X_OK):
        version = run_command(python_version_command(), timeout=5)
        if version and version.returncode == 0:
            print(version.stdout.strip() or version.stderr.strip() or "Python version unavailable.")
        else:
            print("Python version unavailable.")
        environment = run_command(python_environment_command(), timeout=5)
        if environment and environment.returncode == 0:
            print(environment.stdout.strip() or "Virtualenv details unavailable.")
        else:
            print("Virtualenv details unavailable.")
    else:
        print(f"Expected virtualenv interpreter is missing: {PYTHON}")

    print_section("DEPLOYMENT LAYOUT (METADATA ONLY)")
    for label, description in expected_path_inventory():
        print(f"{label}={description}")
    layout = file_layout_summary()
    if layout:
        layout_stats = layout["stats"]
        print("Layout regular files=" + str(layout_stats["regular_files"]))
        print("Layout top-level counts=" + (
            ", ".join(f"{name}={count}" for name, count in layout["top_level"].items()) or "none"
        ))
        print("Layout extensions=" + (
            ", ".join(f"{name}={count}" for name, count in layout["extensions"].items()) or "none"
        ))
        print("Layout environment files skipped=" + str(layout_stats["environment_files_skipped"]))
        print("Layout symlink files skipped=" + str(layout_stats["symlink_files_skipped"]))
        print("Layout walk errors=" + str(layout_stats["walk_errors"]))
    else:
        print("Deployment layout unavailable.")

    print_section("SAFE FILE INVENTORY (NAMES AND METADATA ONLY)")
    safe_inventory = safe_file_inventory()
    if safe_inventory:
        file_items, file_stats = safe_inventory
        for item in file_items:
            print(
                f"path={item['path']!r} bytes={item['bytes']} "
                f"uid={item['uid']} gid={item['gid']} mode={item['mode']} "
                f"modified_utc={item['modified_utc']}"
            )
        print("Inventory regular files seen=" + str(file_stats["regular_files_seen"]))
        print("Inventory environment files skipped=" + str(file_stats["environment_files_skipped"]))
        print("Inventory sensitive paths skipped=" + str(file_stats["sensitive_paths_skipped"]))
        print("Inventory unsafe names skipped=" + str(file_stats["unsafe_names_skipped"]))
        print("Inventory symlink files skipped=" + str(file_stats["symlink_files_skipped"]))
        print("Inventory excluded directories=" + str(file_stats["excluded_directories"]))
        print("Inventory truncated items=" + str(file_stats["truncated_items"]))
        print("Inventory walk errors=" + str(file_stats["walk_errors"]))
    else:
        print("Safe file inventory unavailable.")

    print_section("INSTALLED CODE FINGERPRINT")
    inventory = code_file_inventory()
    if inventory:
        entries, stats, extension_counts = inventory
        fingerprint = code_fingerprint(entries=entries)
        if fingerprint:
            digest, files = fingerprint
            print(f"SHA256={digest}")
            print(f"Files hashed={files}")
        else:
            print("Code fingerprint unavailable.")
        print("Directories visited=" + str(stats["directories_visited"]))
        print("Regular files seen=" + str(stats["regular_files_seen"]))
        print("Excluded directories=" + str(stats["excluded_directories"]))
        print("Symlink directories skipped=" + str(stats["symlink_directories_skipped"]))
        print("Symlink files skipped=" + str(stats["symlink_files_skipped"]))
        print("Environment files skipped=" + str(stats["environment_files_skipped"]))
        print("Oversized files skipped=" + str(stats["oversized_files_skipped"]))
        print("Walk errors=" + str(stats["walk_errors"]))
        extension_summary = ", ".join(
            f"{suffix}={count}" for suffix, count in sorted(extension_counts.items())
        )
        print("Hash candidates by extension=" + (extension_summary or "none"))
    else:
        print("Code inventory unavailable.")

    print_section("SANITIZED JOURNAL SUMMARY (LAST 24H, ALL PRIORITIES)")
    journal = run_command((
        "journalctl", "-u", SERVICE, "--since", "24 hours ago",
        "--no-pager", "-o", "json", "-n", str(JOURNAL_LIMIT),
    ), timeout=15)
    if journal and journal.returncode == 0:
        print(summarize_journal(journal.stdout))
    else:
        print("Journal is unreadable by the restricted diagnostics account or unavailable.")

    print_section("END")
    print("Read-only diagnostics completed. No service state or files were changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
