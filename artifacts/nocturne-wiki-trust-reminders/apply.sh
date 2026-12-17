#!/usr/bin/env bash
set -Eeuo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel 2>/dev/null)" || {
  echo "ERROR: run this script from inside the NOCTURNE git repository."
  exit 2
}
cd "$REPO_ROOT"

if [[ -n "$(git status --porcelain)" ]]; then
  echo "ERROR: working tree is not clean. Nothing was changed."
  git status --short
  echo "Commit or stash local changes, then retry."
  exit 3
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
BASE_URL="https://raw.githubusercontent.com/Lixoy1/optimist-bot/delivery/nocturne-wiki-trust-reminders/artifacts/nocturne-wiki-trust-reminders"

expected=(7000 7000 7000 7000 6752)
for i in 0 1 2 3 4; do
  part="$(printf '%02d' "$i")"
  file="$TMP_DIR/part$part"
  curl -fsSL "$BASE_URL/patch.gz.b64.part$part" -o "$file"
  actual="$(wc -c < "$file" | tr -d ' ')"
  if [[ "$actual" != "${expected[$i]}" ]]; then
    echo "ERROR: part $part has unexpected size: $actual bytes."
    exit 4
  fi
done

cat "$TMP_DIR"/part* > "$TMP_DIR/patch.gz.b64"
base64 -d "$TMP_DIR/patch.gz.b64" > "$TMP_DIR/patch.gz"
gzip -t "$TMP_DIR/patch.gz"
gzip -dc "$TMP_DIR/patch.gz" > "$TMP_DIR/nocturne-wiki-trust-reminders.patch"

echo "Patch summary:"
git apply --stat "$TMP_DIR/nocturne-wiki-trust-reminders.patch"

echo
echo "Checking that the patch matches this checkout..."
git apply --check "$TMP_DIR/nocturne-wiki-trust-reminders.patch"

echo "Applying patch..."
git apply "$TMP_DIR/nocturne-wiki-trust-reminders.patch"
git diff --check

PYTHON="/opt/nocturne/venv/bin/python"
if [[ ! -x "$PYTHON" ]]; then
  PYTHON="python3"
fi

echo
echo "Compiling NOCTURNE Python modules..."
"$PYTHON" -m compileall -q nocturne

echo "Running targeted tests..."
"$PYTHON" -m pytest -q \
  tests/test_nocturne_wiki_knowledge.py \
  tests/test_nocturne_knowledge_search_v2.py \
  tests/test_nocturne_expert_validation.py \
  tests/test_nocturne_expert_runtime.py \
  tests/test_nocturne_core_v2.py \
  tests/test_nocturne_events.py \
  tests/test_nocturne_discovery.py \
  tests/test_nocturne_migration_guard.py \
  tests/test_nocturne_reminders.py

echo
echo "SUCCESS: patch applied and targeted tests passed."
echo "No database migration was run. No .env file was changed."
echo "The running systemd service was NOT restarted."
echo "Review with: git status --short && git diff --stat"
