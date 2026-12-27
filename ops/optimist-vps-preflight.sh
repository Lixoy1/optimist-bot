#!/usr/bin/env bash
# Install as root:root 0755 at /usr/local/sbin/optimist-vps-preflight.
# Intended to be forced from an SSH key belonging to optimist-audit.
set -Eeuo pipefail
export LC_ALL=C
export GIT_OPTIONAL_LOCKS=0

echo "=== HOST ==="
hostname
id
uptime
echo "=== CPU / MEMORY ==="
nproc
free -b
echo "=== FILESYSTEMS ==="
df -hT / /opt /var/lib 2>/dev/null || true
echo "=== BLOCK DEVICES ==="
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINTS 2>/dev/null || true
echo "=== TOP PROCESSES (NO COMMAND-LINE ARGS) ==="
ps -eo pid,comm,%cpu,%mem,rss --sort=-rss | head -n 16
echo "=== LISTENING TCP PORTS ==="
ss -ltn 2>/dev/null || true
echo "=== OPTIMIST PATH METADATA ==="
for path in /opt/optimist /opt/optimist/repo /var/lib/optimist /etc/optimist; do
  if [[ -e "$path" ]]; then
    stat -c '%A %U:%G %n' "$path"
  else
    echo "absent: $path"
  fi
done
echo "=== OPTIMIST GIT METADATA ==="
if [[ -d /opt/optimist/repo/.git ]] && git -c safe.directory=/opt/optimist/repo -C /opt/optimist/repo rev-parse --git-dir >/dev/null 2>&1; then
  git -c safe.directory=/opt/optimist/repo -C /opt/optimist/repo rev-parse --short HEAD
  git -c safe.directory=/opt/optimist/repo -C /opt/optimist/repo status --short --branch
else
  echo "Git checkout absent or not readable by optimist-audit"
fi
echo "=== SERVICE STATES ==="
systemctl list-units --all --type=service --no-legend 2>/dev/null | grep -Ei 'optimist|nocturne' || true
for unit in nocturne.service nocturne-bot.service optimist-bot.service; do
  if systemctl show "$unit" -p LoadState --value 2>/dev/null | grep -qx loaded; then
    echo "-- $unit (selected non-secret properties) --"
    systemctl show "$unit" -p LoadState -p ActiveState -p SubState -p MemoryCurrent -p CPUUsageNSec -p FragmentPath --no-pager
  fi
done
echo "=== END READ-ONLY PREFLIGHT ==="
