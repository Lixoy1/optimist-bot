#!/usr/bin/env bash
set -Eeuo pipefail

SOURCE_REF="b89b01cc59efc21aa27db62142b46855ded494cd"
RAW_BASE="https://raw.githubusercontent.com/Lixoy1/optimist-bot/${SOURCE_REF}"
OPS_USER="nocturne-ops"
LIB_DIR="/usr/local/lib/nocturne-actions"
GATEWAY_PATH="${LIB_DIR}/nocturne_ops_gateway.py"
DEPLOY_PATH="/usr/local/sbin/nocturne-deploy-v2"
PLAYER_QA_PATH="/usr/local/sbin/nocturne-player-answer-qa"
PLAYER_QA_SUDOERS="/etc/sudoers.d/nocturne-player-answer-qa"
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
curl --fail --silent --show-error --location --retry 3 "${RAW_BASE}/ops/nocturne_player_answer_qa.py" -o "${TMP_DIR}/nocturne_player_answer_qa.py"
[[ -s "${TMP_DIR}/nocturne_ops_gateway.py" && -s "${TMP_DIR}/nocturne_deploy_v2.sh" && -s "${TMP_DIR}/nocturne_player_answer_qa.py" ]] || die "A gateway component download is empty."
/usr/bin/python3.12 -m py_compile "${TMP_DIR}/nocturne_ops_gateway.py" "${TMP_DIR}/nocturne_player_answer_qa.py"
/usr/bin/python3.12 "${TMP_DIR}/nocturne_player_answer_qa.py" --self-test | grep -Fxq "NOCTURNE_PLAYER_QA_HELPER=ready"
bash -n "${TMP_DIR}/nocturne_deploy_v2.sh"

log "Installing root-owned gateway files without touching the running bot"
install -d -o root -g root -m 0755 "${LIB_DIR}"
install -o root -g root -m 0755 "${TMP_DIR}/nocturne_ops_gateway.py" "${GATEWAY_PATH}"
install -o root -g root -m 0755 "${TMP_DIR}/nocturne_deploy_v2.sh" "${DEPLOY_PATH}"
install -o root -g root -m 0755 "${TMP_DIR}/nocturne_player_answer_qa.py" "${PLAYER_QA_PATH}"

GATEWAY_SELFTEST="$(SSH_ORIGINAL_COMMAND=ssh-gateway-check /usr/bin/python3.12 "${GATEWAY_PATH}")"
printf '%s\n' "${GATEWAY_SELFTEST}"
grep -Fxq "NOCTURNE_SSH_GATEWAY=ready" <<< "${GATEWAY_SELFTEST}" || die "Local gateway self-test failed."
grep -Fxq "FORCED_COMMAND_DISPATCH=verified" <<< "${GATEWAY_SELFTEST}" || die "Local forced-command self-test failed."
grep -Fxq "DYNAMIC_RELEASE_SHA=enabled" <<< "${GATEWAY_SELFTEST}" || die "Local dynamic SHA self-test failed."
grep -Fxq "PLAYER_QA=enabled" <<< "${GATEWAY_SELFTEST}" || die "Local player-answer QA gateway self-test failed."

SUDOERS_TMP="${TMP_DIR}/nocturne-deploy-v2.sudoers"
printf '%s ALL=(root) NOPASSWD: %s *\n' "${OPS_USER}" "${DEPLOY_PATH}" > "${SUDOERS_TMP}"
visudo -cf "${SUDOERS_TMP}" >/dev/null || die "The restricted deploy sudoers rule failed validation."
install -o root -g root -m 0440 "${SUDOERS_TMP}" "${SUDOERS_PATH}"
visudo -cf "${SUDOERS_PATH}" >/dev/null || die "The installed deploy sudoers rule failed validation."

PLAYER_QA_SUDOERS_TMP="${TMP_DIR}/nocturne-player-answer-qa.sudoers"
printf '%s ALL=(root) NOPASSWD: %s\n' "${OPS_USER}" "${PLAYER_QA_PATH}" > "${PLAYER_QA_SUDOERS_TMP}"
visudo -cf "${PLAYER_QA_SUDOERS_TMP}" >/dev/null || die "The fixed player-answer QA sudoers rule failed validation."
install -o root -g root -m 0440 "${PLAYER_QA_SUDOERS_TMP}" "${PLAYER_QA_SUDOERS}"
visudo -cf "${PLAYER_QA_SUDOERS}" >/dev/null || die "The installed player-answer QA sudoers rule failed validation."

log "Resolving the effective OpenSSH AuthorizedKeysFile paths and preserving existing key restrictions"
/usr/bin/python3.12 - "${OPS_HOME}" "${OPS_USER}" "${LEGACY_CONFIG}" "${GATEWAY_PATH}" "${SSHD_BIN}" <<'PY'
from __future__ import annotations

import datetime as dt
import hashlib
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
profile_pattern = re.compile(r"--profile=([0-9a-f]{16})\Z")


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


def profile_for(argv: list[str]) -> str:
    canonical = json.dumps(argv, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


records: list[tuple[Path, int, re.Match[str], list[str], str]] = []
dynamic_records: list[tuple[Path, int, re.Match[str], str | None]] = []
for path in existing_files:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    for index, line in enumerate(lines):
        match = option_pattern.search(line)
        if not match:
            continue
        command = decode_option(match.group(2))

        if command == gateway_path:
            dynamic_records.append((path, index, match, None))
            continue
        if command.startswith(gateway_path + " "):
            try:
                dynamic_argv = shlex.split(command)
            except ValueError as exc:
                raise SystemExit(
                    f"Cannot parse an existing dynamic gateway command in {path}: "
                    + type(exc).__name__
                )
            if len(dynamic_argv) != 2 or dynamic_argv[0] != gateway_path:
                raise SystemExit(f"Unexpected dynamic gateway arguments in {path}.")
            profile_match = profile_pattern.fullmatch(dynamic_argv[1])
            if not profile_match:
                raise SystemExit(f"Invalid dynamic gateway profile in {path}.")
            dynamic_records.append((path, index, match, profile_match.group(1)))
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
            records.append((path, index, match, argv, profile_for(argv)))

if not records and not dynamic_records:
    command_provider = settings.get("authorizedkeyscommand", "none")
    raise SystemExit(
        "No NOCTURNE forced-command entry was found in the effective "
        "AuthorizedKeysFile paths. "
        f"AuthorizedKeysCommand={command_provider!r}. "
        "No keys or server access settings were changed."
    )

# Keep a profile-specific legacy dispatcher for each distinct old command.
profiles: dict[str, list[str]] = {}
if config_path.exists():
    try:
        saved = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        raise SystemExit("Existing legacy gateway config is unreadable: " + type(exc).__name__)
    if not isinstance(saved, dict):
        raise SystemExit("Existing legacy gateway config has an invalid structure.")
    saved_profiles = saved.get("legacy_argv_by_profile", {})
    if saved_profiles:
        if not isinstance(saved_profiles, dict):
            raise SystemExit("Existing legacy profile map is invalid.")
        for profile, argv in saved_profiles.items():
            if not re.fullmatch(r"[0-9a-f]{16}", str(profile)):
                raise SystemExit("Existing legacy profile identifier is invalid.")
            if (
                not isinstance(argv, list)
                or not argv
                or not all(isinstance(item, str) and item for item in argv)
            ):
                raise SystemExit("Existing legacy profile command is invalid.")
            profiles[str(profile)] = argv
    legacy_argv = saved.get("legacy_argv")
    if legacy_argv is not None:
        if (
            not isinstance(legacy_argv, list)
            or not legacy_argv
            or not all(isinstance(item, str) and item for item in legacy_argv)
        ):
            raise SystemExit("Existing legacy diagnostic command is invalid.")
        legacy_profile = profile_for(legacy_argv)
        profiles.setdefault(legacy_profile, legacy_argv)

for _, _, _, argv, profile in records:
    existing = profiles.get(profile)
    if existing is not None and existing != argv:
        raise SystemExit("Legacy profile hash collision or mismatched saved command.")
    profiles[profile] = argv

for _, _, _, profile in dynamic_records:
    if profile is not None and profile not in profiles:
        raise SystemExit(
            "An active dynamic gateway profile has no matching saved legacy command. "
            "Refusing to guess which diagnostic helper belongs to that key."
        )

if any(profile is None for _, _, _, profile in dynamic_records):
    if len(profiles) != 1:
        raise SystemExit(
            "An unprofiled dynamic gateway entry exists alongside multiple legacy commands. "
            "A manual key-to-profile mapping is required; no key was changed."
        )
    selected_profile = next(iter(profiles))
    dynamic_records = [
        (path, index, match, selected_profile if profile is None else profile)
        for path, index, match, profile in dynamic_records
    ]

if not profiles:
    raise SystemExit("No legacy diagnostic profiles were resolved; refusing to alter SSH keys.")

# Persist the complete profile map atomically. The file contains executable paths only,
# is root-owned, and is readable but not writable by the restricted account.
config_payload = {
    "legacy_argv_by_profile": profiles,
    "updated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
}
config_path.parent.mkdir(parents=True, exist_ok=True)
fd, config_tmp = tempfile.mkstemp(prefix=".legacy_gateway.", dir=config_path.parent)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(config_payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.chown(config_tmp, 0, 0)
    os.chmod(config_tmp, 0o644)
    os.replace(config_tmp, config_path)
except Exception:
    try:
        os.unlink(config_tmp)
    except OSError:
        pass
    raise

# Replace each old entry with the same gateway binary but its own immutable profile ID.
changes: dict[Path, list[str]] = {}
for path in {record[0] for record in records}:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    for record_path, index, match, _, profile in records:
        if record_path != path:
            continue
        replacement = match.group(1) + f'command="{gateway_path} --profile={profile}"'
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

print(f"Legacy NOCTURNE command profiles retained: {len(profiles)}")
print(f"Updated forced-command entries: {len(records)}")
for path, backup in backups.items():
    print(f"Updated: {path}")
    print(f"Rollback copy: {backup}")
for path, _, _, profile in dynamic_records:
    print(f"Already dynamic: {path} profile={profile}")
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
printf '%s\\n' "New fixed QA command: qa-player-answers (no arguments accepted)"
printf '%s\\n' "QA runs as nocturne-ops with a disposable SQLite database and the existing server-side DeepSeek environment."
printf '%s\\n' "QA does not restart the live NOCTURNE service or open the production database."
printf '%s\n' "Rollback copies: listed above beside the active authorized_keys file(s)"
printf '%s\n' "NOCTURNE service: left running"
