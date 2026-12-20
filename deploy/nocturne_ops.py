#!/usr/bin/env python3
"""Read-only, allowlisted diagnostics for the NOCTURNE VPS SSH forced command."""
from __future__ import annotations

import collections
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

SERVICE = "nocturne"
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
    """Summarize journal entries from JSON or short-iso text without exposing messages."""
    counts: collections.Counter[str] = collections.Counter()
    priorities: collections.Counter[str] = collections.Counter()
    events: list[tuple[str, str, str, str]] = []
    records: list[tuple[str, str | None]] = []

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
    if counts:
        output.append("Signature counts:")
        for name in sorted(counts):
            output.append(f"  {name}={counts[name]}")
    else:
        output.append("No recognized warning/error signatures found in this window.")
    if events:
        output.append("Recent sanitized events (raw messages omitted):")
        output.extend("  %s | %s | %s | %s" % event for event in events[-12:])
    return "\n".join(output)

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
            if filename.startswith("requirements") and path.suffix == ".txt":
                pass
            elif path.suffix == ".txt":
                # Plain-text guides and knowledge notes are part of the knowledge fingerprint.
                pass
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

def print_section(title: str) -> None:
    print(f"\n===== {title} =====")


def main() -> int:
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
        "FragmentPath", "ExecMainStartTimestamp", "NRestarts",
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
    else:
        print("Main process is not running or PID is unavailable.")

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
