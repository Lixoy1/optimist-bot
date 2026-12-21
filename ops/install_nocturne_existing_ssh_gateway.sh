#!/usr/bin/env bash
set -Eeuo pipefail

SOURCE_REF="2d10d008e580fed1f3104c8774adf8499826e0ef"
RAW_BASE="https://raw.githubusercontent.com/Lixoy1/optimist-bot/${SOURCE_REF}"
OPS_USER="nocturne-ops"
LIB_DIR="/usr/local/lib/nocturne-actions"
GATEWAY_PATH="${LIB_DIR}/nocturne_ops_gateway.py"
DEPLOY_PATH="/usr/local/sbin/nocturne-deploy-v2"
SUDOERS_PATH="/etc/sudoers.d/nocturne-deploy-v2"
LEGACY_CONFIG="${LIB_DIR}/legacy_gateway.json"

log() { printf '\n[%s] %s\n' "$(date '+%H:%M:%S')" "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

[[ "${EUID}" -eq 0 ]] || die "Run through your existing Termius root/sudo session: sudo bash install_nocturne_existing_ssh_gateway.sh"
id "${OPS_USER}" >/dev/null 2>&1 || die "The existing restricted SSH user '${OPS_USER}' was not found."
systemctl is-active --quiet nocturne || die "NOCTURNE must be active before updating its restricted deployment gateway."
[[ -x /usr/bin/python3.12 && -x /usr/bin/git && -x /usr/bin/curl ]] || die "Python 3.12, Git and curl are required."
command -v visudo >/dev/null 2>&1 || die "visudo is required."

OPS_HOME="$(getent passwd "${OPS_USER}" | cut -d: -f6)"
[[ -n "${OPS_HOME}" && -d "${OPS_HOME}" ]] || die "Could not resolve the existing SSH user's home directory."
SSH_DIR="${OPS_HOME}/.ssh"
[[ -d "${SSH_DIR}" && ! -L "${SSH_DIR}" ]] || die "The existing SSH directory is missing or unsafe."
SSHD_BIN="$(command -v sshd || true)"
[[ -n "${SSHD_BIN}" && -x "${SSHD_BIN}" ]] || die "OpenSSH sshd is required to resolve the effective AuthorizedKeysFile settings."

TMP_DIR="$(mktemp -d)"
cleanup() { rm -rf "${TMP_DIR}"; }
trap cleanup EXIT

log "Downloading the restricted gateway components from the prepared Git branch"
curl --fail --silent --show-error --location --retry 3 "${RAW_BASE}/ops/nocturne_ops_gateway.py" -o "${TMP_DIR}/nocturne_ops_gateway.py"
curl --fail --silent --show-error --location --retry 3 "${RAW_BASE}/ops/nocturne_deploy_v2.sh" -o "${TMP_DIR}/nocturne_deploy_v2.sh"
[[ -s "${TMP_DIR}/nocturne_ops_gateway.py" && -s "${TMP_DIR}/nocturne_deploy_v2.sh" ]] || die "A gateway component download is empty."
/usr/bin/python3.12 -m py_compile "${TMP_DIR}/nocturne_ops_gateway.py"
bash -n "${TMP_DIR}/nocturne_deploy_v2.sh"

log "Installing root-owned gateway files without touching the running bot"
install -d -o root -g root -m 0755 "${LIB_DIR}"
install -o root -g root -m 0755 "${TMP_DIR}/nocturne_ops_gateway.py" "${GATEWAY_PATH}"
install -o root -g root -m 0755 "${TMP_DIR}/nocturne_deploy_v2.sh" "${DEPLOY_PATH}"

GATEWAY_SELFTEST="$(SSH_ORIGINAL_COMMAND=ssh-gateway-check /usr/bin/python3.12 "${GATEWAY_PATH}")"
printf '%s\n' "${GATEWAY_SELFTEST}"
grep -Fxq "NOCTURNE_SSH_GATEWAY=ready" <<< "${GATEWAY_SELFTEST}" || die "Local gateway self-test failed."
grep -Fxq "FORCED_COMMAND_DISPATCH=verified" <<< "${GATEWAY_SELFTEST}" || die "Local forced-command self-test failed."
grep -Fxq "DYNAMIC_RELEASE_SHA=enabled" <<< "${GATEWAY_SELFTEST}" || die "Local dynamic SHA self-test failed."

SUDOERS_TMP="${TMP_DIR}/nocturne-deploy-v2.sudoers"
printf '%s ALL=(root) NOPASSWD: %s *\n' "${OPS_USER}" "${DEPLOY_PATH}" > "${SUDOERS_TMP}"
visudo -cf "${SUDOERS_TMP}" >/dev/null || die "The restricted deploy sudoers rule failed validation."
install -o root -g root -m 0440 "${SUDOERS_TMP}" "${SUDOERS_PATH}"
visudo -cf "${SUDOERS_PATH}" >/dev/null || die "The installed deploy sudoers rule failed validation."

log "Resolving the effective OpenSSH AuthorizedKeysFile paths and preserving existing key restrictions"
/usr/bin/python3.12 - "\${OPS_HOME}" "\${OPS_USER}" "\${LEGACY_CONFIG}" "\${GATEWAY_PATH}" "\${SSHD_BIN}" <<'PY'
from __future__ import annotations

import datetime as dt
import json
import os
import pwd
import re
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

ops_home = Path(sys.argv[1])
ops_user = sys.argv[2]
config_path = Path(sys.argv[3])
gateway_path = sys.argv[4]
sshd_path = sys.argv[5]
account = pwd.getpwnam(ops_user)
host = socket.getfqdn() or socket.gethostname() or "localhost"
context = f"user={ops_user},host={host},addr=127.0.0.1"

probe = subprocess.run(
    [sshd_path, "-T", "-C", context],
    check=False,
    capture_output=True,
    text=True,
)
if probe.returncode:
    raise SystemExit(
        "Could not read effective sshd configuration safely: "
        + (probe.stderr.strip() or f"sshd exited {probe.returncode}")
    )

settings: dict[str, str] = {}
for line in probe.stdout.splitlines():
    parts = line.split(None, 1)
    if len(parts) == 2:
        settings[parts[0].lower()] = parts[1].strip()

raw_paths = settings.get("authorizedkeysfile", "")
if not raw_paths or raw_paths.lower() == "none":
    raise SystemExit("sshd reports no local AuthorizedKeysFile for nocturne-ops.")

active_paths: list[Path] = []
for raw_path in raw_paths.split():
    expanded = (
        raw_path.replace("%h", str(ops_home))
        .replace("%u", ops_user)
        .replace("%U", str(account.pw_uid))
        .replace("%%", "%")
    )
    if "%" in expanded:
        raise SystemExit(
            "Unsupported token in effective AuthorizedKeysFile path; no files were changed: "
            + raw_path
        )
    candidate = Path(expanded)
    if not candidate.is_absolute():
        candidate = ops_home / candidate
    candidate = Path(os.path.normpath(str(candidate)))
    if candidate not in active_paths:
        active_paths.append(candidate)

print("Effective AuthorizedKeysFile paths from sshd -T:")
for path in active_paths:
    print(f"  {path} (exists={path.is_file()}, symlink={path.is_symlink()})")

existing_files: list[Path] = []
for path in active_paths:
    if path.is_symlink():
        raise SystemExit(f"Refusing to edit symlinked authorized-keys path: {path}")
    if path.exists():
        if not path.is_file():
            raise SystemExit(f"Authorized-keys path is not a regular file: {path}")
        existing_files.append(path)

if not existing_files:
    command_provider = settings.get("authorizedkeyscommand", "none")
    raise SystemExit(
        "No active local authorized-keys files exist. "
        f"AuthorizedKeysCommand={command_provider!r}. No server access setting was changed."
    )

option_pattern = re.compile(r'(^|,)command="((?:\\.|[^"])*)"')

def decode_option(value: str) -> str:
    decoded: list[str] = []
    position = 0
    while position < len(value):
        if value[position] == "\\" and position + 1 < len(value):
            decoded.append(value[position + 1])
            position += 2
        else:
            decoded.append(value[position])
            position += 1
    return "".join(decoded)

records: list[tuple[Path, int, re.Match[str], list[str]]] = []
current_gateway_entries: list[Path] = []
for path in existing_files:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    for index, line in enumerate(lines):
        match = option_pattern.search(line)
        if not match:
            continue
        command = decode_option(match.group(2))
        if command == gateway_path:
            current_gateway_entries.append(path)
            continue
        try:
            argv = shlex.split(command)
        except ValueError as exc:
            if "nocturne" in command.lower() and "ops" in command.lower():
                raise SystemExit(
                    f"Cannot safely parse the existing NOCTURNE forced command in {path}: "
                    + type(exc).__name__
                )
            continue
        if argv and any(
            "nocturne" in item.lower() and "ops" in item.lower()
            for item in argv
        ):
            records.append((path, index, match, argv))

if not records:
    if current_gateway_entries:
        if not config_path.is_file():
            raise SystemExit(
                "The dynamic gateway is present in the effective AuthorizedKeysFile, "
                "but its legacy diagnostics configuration is missing."
            )
        print("Dynamic gateway already exists in the effective AuthorizedKeysFile paths.")
        print("No authorized_keys changes were needed.")
        raise SystemExit(0)

    command_provider = settings.get("authorizedkeyscommand", "none")
    raise SystemExit(
        "No legacy NOCTURNE forced-command entry was found in the effective "
        "AuthorizedKeysFile paths. "
        f"AuthorizedKeysCommand={command_provider!r}. "
        "The key may be supplied by AuthorizedKeysCommand or an address-specific Match rule. "
        "No keys or server access settings were changed."
    )

commands = {tuple(argv) for _, _, _, argv in records}
if len(commands) != 1:
    raise SystemExit(
        "Multiple different NOCTURNE forced commands were found across active "
        "AuthorizedKeysFile paths. Refusing an ambiguous update; no key was changed."
    )
legacy_argv = list(next(iter(commands)))

if config_path.exists():
    try:
        saved = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit("Existing legacy gateway config is unreadable: " + type(exc).__name__)
    if saved.get("legacy_argv") != legacy_argv:
        raise SystemExit(
            "The saved legacy diagnostics command differs from the active SSH key entry. "
            "Refusing to overwrite the existing config."
        )
else:
    config_path.write_text(
        json.dumps({"legacy_argv": legacy_argv}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.chown(config_path, 0, 0)
    os.chmod(config_path, 0o644)

# Build complete replacements first, then back up every affected file before changing any.
changes: dict[Path, list[str]] = {}
for path in {record[0] for record in records}:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    for record_path, index, match, _ in records:
        if record_path != path:
            continue
        replacement = match.group(1) + 'command="' + gateway_path + '"'
        lines[index] = lines[index][:match.start()] + replacement + lines[index][match.end():]
    changes[path] = lines

timestamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
backups: dict[Path, Path] = {}
for path in changes:
    backup = path.with_name(path.name + ".before-dynamic-deploy." + timestamp)
    if backup.exists():
        raise SystemExit(f"Rollback backup already exists; refusing to overwrite: {backup}")
    shutil.copy2(path, backup)
    backups[path] = backup

temporary_files: dict[Path, str] = {}
try:
    for path, lines in changes.items():
        metadata = path.stat()
        fd, temporary_name = tempfile.mkstemp(prefix=".authorized_keys.", dir=path.parent)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.writelines(lines)
            handle.flush()
            os.fsync(handle.fileno())
        os.chown(temporary_name, metadata.st_uid, metadata.st_gid)
        os.chmod(temporary_name, stat.S_IMODE(metadata.st_mode))
        temporary_files[path] = temporary_name

    for path, temporary_name in temporary_files.items():
        os.replace(temporary_name, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
except Exception:
    for temporary_name in temporary_files.values():
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
    for path, backup in backups.items():
        if backup.exists():
            shutil.copy2(backup, path)
    raise

print(f"Updated forced-command entries: {len(records)}")
for path, backup in backups.items():
    print(f"Updated: {path}")
    print(f"Rollback copy: {backup}")
print("Existing SSH public keys retained.")
print("All non-command authorized_keys restrictions retained.")
print("Only NOCTURNE forced-command dispatcher options were changed.")
PY

log "Checking the restricted deployment entry point"
if "${DEPLOY_PATH}" invalid-sha >/dev/null 2>&1; then
  die "Deploy wrapper accepted an invalid SHA; refusing to leave the gateway enabled."
fi

log "Existing SSH key reused. No new key, token, repository secret, or service restart was created."
printf '\n%s\n' "Gateway installed for: ${OPS_USER}"
printf '%s\n' "Old SSH key: preserved"
printf '%s\n' "Read-only diagnostics and live backup commands: preserved"
printf '%s\n' "New deploy command: deploy-core-v2 <40-character-tested-commit-sha>"
printf '%s\n' "Rollback copies: listed above beside the active authorized_keys file(s)"
printf '%s\n' "NOCTURNE service: left running"
