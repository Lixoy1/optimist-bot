#!/usr/bin/env bash
set -Eeuo pipefail

SOURCE_REF="feature/nocturne-existing-ssh-live-deploy-20261221"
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
AUTH_KEYS="${SSH_DIR}/authorized_keys"
[[ -d "${SSH_DIR}" && ! -L "${SSH_DIR}" ]] || die "The existing SSH directory is missing or unsafe."
[[ -f "${AUTH_KEYS}" && ! -L "${AUTH_KEYS}" ]] || die "The existing authorized_keys file is missing or unsafe."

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

SUDOERS_TMP="${TMP_DIR}/nocturne-deploy-v2.sudoers"
printf '%s ALL=(root) NOPASSWD: %s *\n' "${OPS_USER}" "${DEPLOY_PATH}" > "${SUDOERS_TMP}"
visudo -cf "${SUDOERS_TMP}" >/dev/null || die "The restricted deploy sudoers rule failed validation."
install -o root -g root -m 0440 "${SUDOERS_TMP}" "${SUDOERS_PATH}"
visudo -cf "${SUDOERS_PATH}" >/dev/null || die "The installed deploy sudoers rule failed validation."

log "Preserving the existing authorized SSH key and its restrictions"
AUTH_KEYS_BACKUP="${AUTH_KEYS}.before-dynamic-deploy.$(date -u '+%Y%m%dT%H%M%SZ')"
cp -p -- "${AUTH_KEYS}" "${AUTH_KEYS_BACKUP}"

/usr/bin/python3.12 - "${AUTH_KEYS}" "${LEGACY_CONFIG}" "${GATEWAY_PATH}" <<'PY'
from __future__ import annotations

import json
import os
import re
import shlex
import stat
import sys
import tempfile
from pathlib import Path

auth_path = Path(sys.argv[1])
config_path = Path(sys.argv[2])
gateway_path = sys.argv[3]
text = auth_path.read_text(encoding="utf-8")
lines = text.splitlines(keepends=True)
pattern = re.compile(r'(^|,)command="((?:\\\\.|[^"])*)"', re.MULTILINE)

matches = []
for index, line in enumerate(lines):
    match = pattern.search(line)
    if match:
        matches.append((index, match))

if len(matches) != 1:
    raise SystemExit(
        "Refusing to edit authorized_keys: expected exactly one forced-command key, "
        f"found {len(matches)}. No key or server access setting was changed."
    )

index, match = matches[0]
encoded_command = match.group(2)
decoded = []
position = 0
while position < len(encoded_command):
    if encoded_command[position] == "\\\\" and position + 1 < len(encoded_command):
        decoded.append(encoded_command[position + 1])
        position += 2
    else:
        decoded.append(encoded_command[position])
        position += 1
old_command = "".join(decoded)
if old_command == gateway_path:
    if not config_path.is_file():
        raise SystemExit("Gateway command is already installed but its legacy diagnostic config is missing.")
    print("Existing dynamic gateway is already installed; no authorized_keys changes were needed.")
    raise SystemExit(0)

try:
    legacy_argv = shlex.split(old_command)
except ValueError as exc:
    raise SystemExit("The existing forced command cannot be parsed safely: " + type(exc).__name__)

if not legacy_argv or not any("nocturne" in item.lower() and "ops" in item.lower() for item in legacy_argv):
    raise SystemExit("The existing forced command is not recognized as the NOCTURNE operations helper.")

config = {"legacy_argv": legacy_argv}
config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
os.chown(config_path, 0, 0)
os.chmod(config_path, 0o644)

replacement = match.group(1) + 'command="' + gateway_path + '"'
new_line = line[:match.start()] + replacement + line[match.end():]
lines[index] = new_line

metadata = auth_path.stat()
directory = auth_path.parent
fd, temporary_name = tempfile.mkstemp(prefix=".authorized_keys.", dir=directory)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.writelines(lines)
        handle.flush()
        os.fsync(handle.fileno())
    os.chown(temporary_name, metadata.st_uid, metadata.st_gid)
    os.chmod(temporary_name, stat.S_IMODE(metadata.st_mode))
    os.replace(temporary_name, auth_path)
except Exception:
    try:
        os.unlink(temporary_name)
    except OSError:
        pass
    raise

print("Existing SSH public key retained.")
print("Existing authorized_keys restrictions retained.")
print("Only its forced-command dispatcher was updated.")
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
printf '%s\n' "Rollback copy: ${AUTH_KEYS_BACKUP}"
printf '%s\n' "NOCTURNE service: left running"
