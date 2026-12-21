#!/usr/bin/env bash
set -Eeuo pipefail

REPO_URL="https://github.com/Lixoy1/optimist-bot.git"
SERVICE="nocturne"
SERVICE_USER="optimist"
WRAPPER="/usr/local/sbin/nocturne-deploy"
SSH_WRAPPER="/usr/local/sbin/nocturne-deploy-ssh"
SUDOERS_FILE="/etc/sudoers.d/nocturne-deploy"
LIB_DIR="/usr/local/lib/nocturne-actions"

log() { printf '\n[%s] %s\n' "$(date '+%H:%M:%S')" "$*"; }
die() { printf '\nERROR: %s\n' "$*" >&2; exit 1; }

[[ "\${EUID}" -eq 0 ]] || die "Run as root: sudo bash install_nocturne_actions_access.sh VPS_HOST"
[[ "$#" -eq 1 ]] || die "Usage: sudo bash install_nocturne_actions_access.sh VPS_HOST"
VPS_HOST="$1"
[[ "$VPS_HOST" =~ ^[A-Za-z0-9._:-]+$ ]] || die "VPS_HOST contains unsupported characters."
id "$SERVICE_USER" >/dev/null 2>&1 || die "Expected SSH/service user '$SERVICE_USER' does not exist."
systemctl is-active --quiet "$SERVICE" || die "NOCTURNE must be active before enabling Actions deployment."
command -v visudo >/dev/null 2>&1 || die "visudo is required."
command -v ssh-keygen >/dev/null 2>&1 || die "ssh-keygen is required."
[[ -x /usr/bin/python3.12 && -x /usr/bin/git && -x /usr/bin/curl ]] || die "Python 3.12, Git and curl are required."
[[ -f /etc/ssh/ssh_host_ed25519_key.pub ]] || die "The server ED25519 SSH host public key is missing."

ACTIVE_RELEASE="$(systemctl show "$SERVICE" --property=WorkingDirectory --value --no-pager)"
[[ "$ACTIVE_RELEASE" =~ ^/opt/nocturne/releases/[0-9a-f]{40}$ ]] || die "Active NOCTURNE release path is not recognized."
[[ -d "$ACTIVE_RELEASE" && ! -L "$ACTIVE_RELEASE" ]] || die "Active NOCTURNE release directory is missing or unsafe."
[[ "$(stat -c '%u' "$ACTIVE_RELEASE")" == "0" ]] || die "Active NOCTURNE release is not root-owned."
[[ "$(/usr/bin/git -C "$ACTIVE_RELEASE" rev-parse HEAD)" == "\${ACTIVE_RELEASE##*/}" ]] || die "Active release directory and Git revision do not match."
ORIGIN="$(/usr/bin/git -C "$ACTIVE_RELEASE" remote get-url origin)"
case "$ORIGIN" in
  "$REPO_URL"|"git@github.com:Lixoy1/optimist-bot.git") ;;
  *) die "Active release Git origin is not the expected repository." ;;
esac

log "Installing root-owned, argument-validated deployment wrappers"
install -d -o root -g root -m 0755 "$LIB_DIR"

WRAPPER_TMP="$(mktemp)"
SSH_WRAPPER_TMP="$(mktemp)"
SUDOERS_TMP="$(mktemp)"
KEY_DIR="$(mktemp -d /run/nocturne-actions-key.XXXXXX)"
cleanup() {
  rm -f "$WRAPPER_TMP" "$SSH_WRAPPER_TMP" "$SUDOERS_TMP"
  rm -rf "$KEY_DIR"
}
trap cleanup EXIT

cat > "$WRAPPER_TMP" <<'ROOT_WRAPPER'
#!/usr/bin/env bash
set -Eeuo pipefail

REPO_URL="https://github.com/Lixoy1/optimist-bot.git"
LIB_DIR="/usr/local/lib/nocturne-actions"

die() { printf 'NOCTURNE_DEPLOY_REFUSED=%s\n' "$*" >&2; exit 2; }

[[ "\${EUID}" -eq 0 ]] || die "must run as root"
[[ "$#" -eq 1 ]] || die "expected exactly one commit SHA"
SHA="$1"
[[ "$SHA" =~ ^[0-9a-f]{40}$ ]] || die "invalid commit SHA"
command -v flock >/dev/null 2>&1 || die "flock is required"
exec 9>/run/lock/nocturne-actions-deploy.lock
flock -n 9 || die "another deployment is already running"

ACTIVE_RELEASE="$(/usr/bin/systemctl show nocturne --property=WorkingDirectory --value --no-pager)"
[[ "$ACTIVE_RELEASE" =~ ^/opt/nocturne/releases/[0-9a-f]{40}$ ]] || die "active release path is not recognized"
[[ -d "$ACTIVE_RELEASE" && ! -L "$ACTIVE_RELEASE" ]] || die "active release directory is missing or unsafe"
[[ "$(/usr/bin/stat -c '%u' "$ACTIVE_RELEASE")" == "0" ]] || die "active release is not root-owned"
[[ "$(/usr/bin/git -C "$ACTIVE_RELEASE" rev-parse HEAD)" == "\${ACTIVE_RELEASE##*/}" ]] || die "active release Git SHA mismatch"
ORIGIN="$(/usr/bin/git -C "$ACTIVE_RELEASE" remote get-url origin)"
case "$ORIGIN" in
  "$REPO_URL"|"git@github.com:Lixoy1/optimist-bot.git") ;;
  *) die "active release Git origin mismatch" ;;
esac

SCRIPT="$LIB_DIR/nocturne_core_v2_deploy.$SHA.py"
TEMP_SCRIPT="$(/usr/bin/mktemp "$LIB_DIR/.deploy-$SHA.XXXXXX")"
/usr/bin/curl --fail --silent --show-error --location --retry 3 \
  "https://raw.githubusercontent.com/Lixoy1/optimist-bot/$SHA/ops/nocturne_core_v2_deploy.py" \
  --output "$TEMP_SCRIPT" || die "could not download the commit-pinned deploy controller"
/usr/bin/chown root:root "$TEMP_SCRIPT"
/usr/bin/chmod 0644 "$TEMP_SCRIPT"
/usr/bin/mv -f "$TEMP_SCRIPT" "$SCRIPT"

# The controller independently clones the integration branch and refuses any SHA
# that is not exactly the branch head before touching the live service.
exec /usr/bin/python3.12 "$SCRIPT" --release-commit "$SHA"
ROOT_WRAPPER

cat > "$SSH_WRAPPER_TMP" <<'SSH_WRAPPER'
#!/usr/bin/env bash
set -Eeuo pipefail

ORIGINAL="\${SSH_ORIGINAL_COMMAND:-}"
if [[ "$ORIGINAL" =~ ^deploy[[:space:]]([0-9a-f]{40})$ ]]; then
  exec /usr/bin/sudo -n /usr/local/sbin/nocturne-deploy "\${BASH_REMATCH[1]}"
fi
printf 'NOCTURNE_DEPLOY_REFUSED=only the deploy command is permitted\n' >&2
exit 126
SSH_WRAPPER

printf '%s ALL=(root) NOPASSWD: %s *\n' "$SERVICE_USER" "$WRAPPER" > "$SUDOERS_TMP"
visudo -cf "$SUDOERS_TMP" >/dev/null || die "Generated sudoers rule failed validation."
install -o root -g root -m 0755 "$WRAPPER_TMP" "$WRAPPER"
install -o root -g root -m 0755 "$SSH_WRAPPER_TMP" "$SSH_WRAPPER"
install -o root -g root -m 0440 "$SUDOERS_TMP" "$SUDOERS_FILE"
visudo -cf "$SUDOERS_FILE" >/dev/null || die "Installed sudoers rule failed validation."

USER_HOME="$(getent passwd "$SERVICE_USER" | cut -d: -f6)"
[[ -n "$USER_HOME" && -d "$USER_HOME" ]] || die "Could not resolve SSH user's home directory."
SSH_DIR="$USER_HOME/.ssh"
AUTH_KEYS="$SSH_DIR/authorized_keys"
install -d -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0700 "$SSH_DIR"
[[ ! -L "$AUTH_KEYS" ]] || die "authorized_keys is a symlink; refusing to modify it."
if [[ ! -e "$AUTH_KEYS" ]]; then
  install -o "$SERVICE_USER" -g "$SERVICE_USER" -m 0600 /dev/null "$AUTH_KEYS"
else
  chown "$SERVICE_USER:$SERVICE_USER" "$AUTH_KEYS"
  chmod 0600 "$AUTH_KEYS"
fi

log "Generating a dedicated forced-command Ed25519 key for GitHub Actions"
/usr/bin/ssh-keygen -q -t ed25519 -a 100 -N "" -C "github-actions-nocturne-deploy" -f "$KEY_DIR/id_ed25519"
PUBLIC_KEY="$(cat "$KEY_DIR/id_ed25519.pub")"
if ! grep -Fq "$PUBLIC_KEY" "$AUTH_KEYS"; then
  printf 'command="%s",restrict %s\n' "$SSH_WRAPPER" "$PUBLIC_KEY" >> "$AUTH_KEYS"
  chown "$SERVICE_USER:$SERVICE_USER" "$AUTH_KEYS"
  chmod 0600 "$AUTH_KEYS"
fi

HOST_KEY_TYPE="$(awk '{print $1}' /etc/ssh/ssh_host_ed25519_key.pub)"
HOST_KEY_DATA="$(awk '{print $2}' /etc/ssh/ssh_host_ed25519_key.pub)"
[[ -n "$HOST_KEY_TYPE" && -n "$HOST_KEY_DATA" ]] || die "Could not read the ED25519 host public key."

log "GitHub Actions access installed. NOCTURNE itself was not restarted."
printf '\n'
printf '%s\n' "=== GitHub Actions secrets to create ==="
printf '%s\n' "NOCTURNE_VPS_HOST = $VPS_HOST"
printf '%s\n' "NOCTURNE_VPS_USER = $SERVICE_USER"
printf '%s\n' "NOCTURNE_VPS_KNOWN_HOSTS ="
printf '%s %s %s\n' "$VPS_HOST" "$HOST_KEY_TYPE" "$HOST_KEY_DATA"
printf '\n%s\n' "NOCTURNE_VPS_SSH_KEY = (copy the entire private key below)"
sed -n '/BEGIN OPENSSH PRIVATE KEY/,/END OPENSSH PRIVATE KEY/p' "$KEY_DIR/id_ed25519"
printf '\n%s\n' "=== End private key. Do not send it in chat or commit it to Git. ==="
printf '\n%s\n' "The SSH key is forced to one deploy command; shell and port forwarding are disabled."
printf '%s\n' "After adding the four repository Actions secrets, rerun the latest NOCTURNE tests workflow."
