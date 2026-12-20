#!/usr/bin/env bash
set -Eeuo pipefail

REPO_URL="https://github.com/Lixoy1/optimist-bot.git"
REPO_BRANCH="integration/nocturne-unified-20261220"
APP_DIR="/opt/nocturne"
STATE_DIR="/var/lib/nocturne"
CONFIG_DIR="/etc/nocturne"
ENV_FILE="${CONFIG_DIR}/nocturne.env"
SERVICE_NAME="nocturne"
SERVICE_USER="nocturne"

log() { printf '\n[%s] %s\n' "$(date '+%H:%M:%S')" "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

[[ "${EUID}" -eq 0 ]] || die "Run as root: sudo bash install-nocturne-vps.sh"
[[ -r /etc/os-release ]] || die "Cannot identify Linux distribution."
. /etc/os-release
case "${ID:-}" in
  ubuntu|debian) ;;
  *) die "This installer supports Ubuntu and Debian. Detected: ${ID:-unknown}" ;;
esac

[[ ! -e "${APP_DIR}" ]] || die "${APP_DIR} already exists. Installer will not overwrite an existing application. Move/backup it first if this is an intentional clean install."
command -v systemctl >/dev/null 2>&1 || die "systemd is required for the managed service."

log "Installing OS prerequisites"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends git ca-certificates python3 python3-venv python3-pip python3-dev build-essential

PYTHON_BIN="$(command -v python3)"
"${PYTHON_BIN}" - <<'PY'
import sys
if not ((3, 11) <= sys.version_info[:2] < (3, 13)):
    raise SystemExit(
        "NOCTURNE requires Python 3.11 or 3.12. "
        f"Detected {sys.version.split()[0]}. Install Python 3.11/3.12 and rerun."
    )
print("Python:", sys.version.split()[0])
PY

log "Creating dedicated service account and persistent data directories"
if ! id "${SERVICE_USER}" >/dev/null 2>&1; then
  useradd --system --user-group --home-dir "${STATE_DIR}" --create-home --shell /usr/sbin/nologin "${SERVICE_USER}"
fi
install -d -o root -g root -m 0755 "${APP_DIR}"
install -d -o "${SERVICE_USER}" -g "${SERVICE_USER}" -m 0750 "${STATE_DIR}"
install -d -o "${SERVICE_USER}" -g "${SERVICE_USER}" -m 0750 "${STATE_DIR}/assets"
install -d -o root -g "${SERVICE_USER}" -m 0750 "${CONFIG_DIR}"

log "Downloading the tested NOCTURNE release branch"
git clone --depth 1 --branch "${REPO_BRANCH}" "${REPO_URL}" "${APP_DIR}"
# Fail closed if the clone is not the expected unified NOCTURNE release layout.
[[ -f "${APP_DIR}/nocturne_bot.py" ]] || die "Unified release entrypoint is missing; refusing to continue."
[[ -f "${APP_DIR}/nocturne/data/knowledge_base/manifest.json" ]] || die "Unified knowledge manifest is missing; refusing to continue."
[[ -f "${APP_DIR}/nocturne/data/knowledge_base/facts.json" ]] || die "Unified knowledge facts are missing; refusing to continue."
[[ -f "${APP_DIR}/nocturne/core_v2/__main__.py" ]] || die "Core v2 module is missing; refusing to continue."
chown -R root:root "${APP_DIR}"

log "Creating Python virtual environment and installing dependencies"
"${PYTHON_BIN}" -m venv "${APP_DIR}/.venv"
"${APP_DIR}/.venv/bin/python" -m pip install --upgrade pip wheel
"${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements.txt"

log "Preparing the persistent Core v2 database"
DB_PATH="${STATE_DIR}/nocturne.sqlite3"
cd "${APP_DIR}"
"${APP_DIR}/.venv/bin/python" -m nocturne.core_v2 --database "${DB_PATH}" migrate
"${APP_DIR}/.venv/bin/python" -m nocturne.core_v2 --database "${DB_PATH}" import-dampir
"${APP_DIR}/.venv/bin/python" -m nocturne.core_v2 --database "${DB_PATH}" import-events --input "${APP_DIR}/nocturne/data/events.json"

log "Validating the curated knowledge package (read-only dry run)"
"${APP_DIR}/.venv/bin/python" -m nocturne.core_v2.knowledge_package \
  --package "${APP_DIR}/nocturne/data/knowledge_base" \
  --database "${DB_PATH}" | tee "${STATE_DIR}/knowledge-package-dry-run.json"

log "Importing the validated knowledge package"
"${APP_DIR}/.venv/bin/python" -m nocturne.core_v2.knowledge_package \
  --package "${APP_DIR}/nocturne/data/knowledge_base" \
  --database "${DB_PATH}" --apply

log "Verifying SQLite integrity, foreign keys, and knowledge counters"
"${APP_DIR}/.venv/bin/python" -m nocturne.core_v2 --database "${DB_PATH}" verify

# The database and import report were created by root; the bot must own its runtime state.
chown -R "${SERVICE_USER}:${SERVICE_USER}" "${STATE_DIR}"

log "Installing systemd unit"
install -m 0644 "${APP_DIR}/deploy/systemd/nocturne.service" "/etc/systemd/system/${SERVICE_NAME}.service"

if [[ ! -f "${ENV_FILE}" ]]; then
  install -m 0640 -o root -g "${SERVICE_USER}" \
    "${APP_DIR}/deploy/nocturne-vps.env.example" "${ENV_FILE}"
else
  chown root:"${SERVICE_USER}" "${ENV_FILE}"
  chmod 0640 "${ENV_FILE}"
  log "Existing ${ENV_FILE} preserved; review Core v2 and persistent paths manually."
fi

systemctl daemon-reload
systemctl enable "${SERVICE_NAME}"

log "Installation complete. Service is enabled but NOT started until secrets are configured."
cat <<'EOF'

NEXT STEPS IN TERMIUS:

1. Open the private environment file:
   sudo nano /etc/nocturne/nocturne.env

2. Fill in:
   NOCTURNE_BOT_TOKEN=     (a separate token created with @BotFather)
   DEEPSEEK_API_KEY=       (your StarIMG/DeepSeek API key)

   Optional:
   NOCTURNE_TAVILY_API_KEY= (enables live web search)
   OPENROUTER_API_KEY=      (fallback provider; add model IDs too)

3. Save the file, then start NOCTURNE:
   sudo systemctl start nocturne

4. Check service status:
   sudo systemctl status nocturne --no-pager

5. Follow live logs:
   sudo journalctl -u nocturne -f

The main Optimist service and its files are not changed by this installer.
NOCTURNE uses its own Telegram token and persistent database at /var/lib/nocturne.
EOF
