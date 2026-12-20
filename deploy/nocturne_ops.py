#!/usr/bin/env python3
"""Read-only, allowlisted diagnostics for the NOCTURNE VPS SSH forced command."""
from __future__ import annotations

import collections
import hashlib
import os
import re
import subprocess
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
_HASH_EXTENSIONS = {".py", ".json", ".md", ".toml", ".yaml", ".yml"}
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
    """Return sanitized signatures only; never copy raw journal messages."""
    counts: collections.Counter[str] = collections.Counter()
    events: list[tuple[str, str, str, str]] = []
    lines = text.splitlines()
    for line in lines:
        tags = [name for name, pattern in _SIGNATURES if pattern.search(line)]
        exception_match = _EXCEPTION_RE.search(line)
        location_match = _LOCATION_RE.search(line)
        if exception_match:
            counts["exceptions"] += 1
            counts["exception:" + exception_match.group(1)] += 1
        for tag in tags:
            counts[tag] += 1
        if tags or exception_match or location_match:
            time_match = _TIME_RE.match(line)
            timestamp = time_match.group(1) if time_match else "time-unavailable"
            exception = exception_match.group(1) if exception_match else "-"
            location = (
                Path(location_match.group(1)).name + ":" + location_match.group(2)
                if location_match else "-"
            )
            kind = ",".join(tags) if tags else "traceback"
            events.append((timestamp, kind, exception, location))

    output = [f"Journal records scanned: {len(lines)}"]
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


def code_fingerprint(root: Path = APP_DIR) -> tuple[str, int] | None:
    """Hash source/knowledge files without printing names or reading env/db/log files."""
    if not root.is_dir():
        return None
    entries: list[Path] = []
    for current, dirs, filenames in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in _EXCLUDED_DIRS and not d.startswith("."))
        base = Path(current)
        for filename in filenames:
            path = base / filename
            if path.is_symlink() or filename.startswith(".env"):
                continue
            if path.suffix not in _HASH_EXTENSIONS and not (
                filename.startswith("requirements") and path.suffix == ".txt"
            ):
                continue
            try:
                if path.stat().st_size <= _MAX_HASH_FILE_BYTES:
                    entries.append(path)
            except OSError:
                continue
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
        except OSError:
            continue
    return aggregate.hexdigest(), count


def python_version_command() -> tuple[str, ...]:
    """Never execute the application virtualenv interpreter with root privileges."""
    if os.geteuid() == 0:
        return ("runuser", "-u", "optimist", "--", str(PYTHON), "--version")
    return (str(PYTHON), "--version")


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
        if version:
            print(version.stdout.strip() or version.stderr.strip() or "Python version unavailable.")
        else:
            print("Python version unavailable.")
    else:
        print(f"Expected virtualenv interpreter is missing: {PYTHON}")

    print_section("INSTALLED CODE FINGERPRINT")
    fingerprint = code_fingerprint()
    if fingerprint:
        digest, files = fingerprint
        print(f"SHA256={digest}")
        print(f"Files hashed={files}")
    else:
        print("Code fingerprint unavailable.")

    print_section("SANITIZED JOURNAL SUMMARY (LAST 24H, WARNING+)")
    journal = run_command((
        "journalctl", "-u", SERVICE, "--since", "24 hours ago", "-p", "warning",
        "--no-pager", "-o", "short-iso", "-n", str(JOURNAL_LIMIT),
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
