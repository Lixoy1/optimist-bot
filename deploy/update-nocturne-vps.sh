#!/usr/bin/env bash
set -Eeuo pipefail

REPO_URL="https://github.com/Lixoy1/optimist-bot.git"
REPO_BRANCH="integration/nocturne-unified-20261220"
APP_DIR="/opt/nocturne"
STATE_DIR="/var/lib/nocturne"
ENV_FILE="/etc/nocturne/nocturne.env"
SERVICE_NAME="nocturne"
SERVICE_USER="nocturne"
PYTHON="${APP_DIR}/.venv/bin/python"
PIP="${APP_DIR}/.venv/bin/pip"

log() { printf '\n[%s] %s\n' "$(date '+%H:%M:%S')" "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

[[ "${EUID}" -eq 0 ]] || die "Run as root: sudo bash /opt/nocturne/deploy/update-nocturne-vps.sh"
[[ -d "${APP_DIR}/.git" ]] || die "NOCTURNE Git checkout is missing at ${APP_DIR}."
[[ -x "${PYTHON}" && -x "${PIP}" ]] || die "NOCTURNE virtual environment is missing."
[[ -r "${ENV_FILE}" ]] || die "Private environment file is missing at ${ENV_FILE}."
[[ -f "/etc/systemd/system/${SERVICE_NAME}.service" ]] || die "NOCTURNE systemd unit is missing."
command -v flock >/dev/null 2>&1 || die "flock is required to prevent concurrent updates."

exec 9>/run/lock/nocturne-update.lock
flock -n 9 || die "Another NOCTURNE update is already running."

CURRENT_BRANCH="$(git -C "${APP_DIR}" symbolic-ref --short HEAD)"
[[ "${CURRENT_BRANCH}" == "${REPO_BRANCH}" ]] || die \
  "Expected branch ${REPO_BRANCH}, found ${CURRENT_BRANCH}. Refusing to update the wrong release."

ORIGIN_URL="$(git -C "${APP_DIR}" remote get-url origin)"
case "${ORIGIN_URL}" in
  "${REPO_URL}"|git@github.com:Lixoy1/optimist-bot.git) ;;
  *) die "Unexpected Git origin: ${ORIGIN_URL}. Refusing to update an unknown repository." ;;
esac

if [[ -n "$(git -C "${APP_DIR}" status --porcelain)" ]]; then
  die "The NOCTURNE checkout has local changes. Commit or back them up before updating."
fi

# Read only the database path from the private env file; never print any secrets.
DB_PATH="$("${PYTHON}" - "${ENV_FILE}" "${APP_DIR}" <<'PY'
from pathlib import Path
import sys

env_path = Path(sys.argv[1])
root = Path(sys.argv[2])
value = ""
for raw in env_path.read_text(encoding="utf-8").splitlines():
    line = raw.strip()
    if not line or line.startswith("#") or not line.startswith("NOCTURNE_DATABASE_PATH="):
        continue
    value = line.split("=", 1)[1].strip().strip('"').strip("'")
    break
path = Path(value) if value else Path("/var/lib/nocturne/nocturne.sqlite3")
if not path.is_absolute():
    path = root / path
print(path)
PY
)"
[[ -f "${DB_PATH}" ]] || die "NOCTURNE SQLite database not found at ${DB_PATH}."

PREVIOUS_SHA="$(git -C "${APP_DIR}" rev-parse HEAD)"
log "Fetching the tested release branch ${REPO_BRANCH}"
if [[ -f "${APP_DIR}/.git/shallow" ]]; then
  git -C "${APP_DIR}" fetch --deepen=100 origin "${REPO_BRANCH}"
else
  git -C "${APP_DIR}" fetch origin "${REPO_BRANCH}"
fi
NEW_SHA="$(git -C "${APP_DIR}" rev-parse FETCH_HEAD)"
[[ "${NEW_SHA}" != "${PREVIOUS_SHA}" ]] || {
  log "Already up to date at ${PREVIOUS_SHA}."
  exit 0
}

if ! git -C "${APP_DIR}" merge-base --is-ancestor "${PREVIOUS_SHA}" "${NEW_SHA}"; then
  if [[ -f "${APP_DIR}/.git/shallow" ]]; then
    log "Deepening Git history to verify a fast-forward update"
    git -C "${APP_DIR}" fetch --unshallow origin "${REPO_BRANCH}"
    NEW_SHA="$(git -C "${APP_DIR}" rev-parse FETCH_HEAD)"
  fi
  git -C "${APP_DIR}" merge-base --is-ancestor "${PREVIOUS_SHA}" "${NEW_SHA}" \
    || die "The release branch is not a fast-forward from the installed commit. Manual review required."
fi

WAS_ACTIVE="no"
if systemctl is-active --quiet "${SERVICE_NAME}"; then
  WAS_ACTIVE="yes"
fi
SERVICE_STOPPED="no"
UPDATE_STARTED="no"
BACKUP_PATH=""
BACKUP_CREATED="no"

rollback_on_error() {
  local exit_code="$1"
  trap - ERR
  set +e
  log "Update failed. Rolling back to ${PREVIOUS_SHA}."
  if [[ "${SERVICE_STOPPED}" == "yes" ]]; then
    systemctl stop "${SERVICE_NAME}" >/dev/null 2>&1
  fi
  if [[ "${UPDATE_STARTED}" == "yes" ]]; then
    git -C "${APP_DIR}" reset --hard "${PREVIOUS_SHA}"
  fi
  if [[ "${BACKUP_CREATED}" == "yes" && -f "${BACKUP_PATH}" ]]; then
    rm -f "${DB_PATH}-wal" "${DB_PATH}-shm"
    cp -f "${BACKUP_PATH}" "${DB_PATH}"
    chown "${SERVICE_USER}:${SERVICE_USER}" "${DB_PATH}"
    chmod 0640 "${DB_PATH}"
    log "SQLite backup restored from ${BACKUP_PATH}."
  fi
  if [[ "${WAS_ACTIVE}" == "yes" ]]; then
    systemctl start "${SERVICE_NAME}"
    if systemctl is-active --quiet "${SERVICE_NAME}"; then
      log "Previous NOCTURNE service is running after rollback."
    else
      log "WARNING: rollback completed but NOCTURNE did not become active."
    fi
  fi
  exit "${exit_code}"
}
trap 'rollback_on_error "$?"' ERR

if [[ "${WAS_ACTIVE}" == "yes" ]]; then
  log "Stopping NOCTURNE before backing up SQLite"
  systemctl stop "${SERVICE_NAME}"
  SERVICE_STOPPED="yes"
fi
UPDATE_STARTED="yes"

BACKUP_DIR="${STATE_DIR}/backups"
install -d -o root -g root -m 0700 "${BACKUP_DIR}"
STAMP="$(date -u '+%Y%m%dT%H%M%SZ')"
BACKUP_PATH="${BACKUP_DIR}/nocturne.sqlite3.${STAMP}.bak"
umask 077
log "Creating a consistent SQLite backup"
"${PYTHON}" - "${DB_PATH}" "${BACKUP_PATH}" <<'PY'
import sqlite3
import sys

source = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
target = sqlite3.connect(sys.argv[2])
try:
    source.backup(target)
    result = target.execute("PRAGMA integrity_check").fetchone()[0]
    if result != "ok":
        raise RuntimeError(f"SQLite backup integrity check failed: {result}")
finally:
    target.close()
    source.close()
PY
chown root:root "${BACKUP_PATH}"
chmod 0600 "${BACKUP_PATH}"
BACKUP_CREATED="yes"

log "Fast-forwarding the NOCTURNE release checkout"
git -C "${APP_DIR}" merge --ff-only "${NEW_SHA}"

log "Installing the release dependencies"
"${PIP}" install -r "${APP_DIR}/requirements.txt"

log "Compiling NOCTURNE modules"
"${PYTHON}" -m compileall -q "${APP_DIR}/nocturne" "${APP_DIR}/nocturne_bot.py"

log "Running the NOCTURNE regression suite before restart"
cd "${APP_DIR}"
"${PYTHON}" -m unittest discover -s tests -p "test_nocturne_*.py"

if [[ "${WAS_ACTIVE}" == "yes" ]]; then
  log "Starting the updated NOCTURNE service"
  systemctl start "${SERVICE_NAME}"
  sleep 5
  systemctl is-active --quiet "${SERVICE_NAME}"
  systemctl --no-pager --full status "${SERVICE_NAME}"
else
  log "The service was inactive before the update; preserving that state."
fi

trap - ERR
log "NOCTURNE update completed successfully."
log "Previous commit: ${PREVIOUS_SHA}"
log "Current commit:  ${NEW_SHA}"
log "SQLite backup:   ${BACKUP_PATH}"
