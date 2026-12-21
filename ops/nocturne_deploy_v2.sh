#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

REPO_URL="https://github.com/Lixoy1/optimist-bot.git"
BRANCH="integration/nocturne-unified-20261220"
LIB_DIR="/usr/local/lib/nocturne-actions"
PYTHON="/usr/bin/python3.12"
GIT="/usr/bin/git"
CURL="/usr/bin/curl"

die() {
  printf 'NOCTURNE_DEPLOY_REFUSED=%s\n' "$*" >&2
  exit 2
}

[[ "${EUID}" -eq 0 ]] || die "root is required"
[[ "$#" -eq 1 ]] || die "expected exactly one tested commit SHA"
SHA="$1"
[[ "$SHA" =~ ^[0-9a-f]{40}$ ]] || die "invalid commit SHA"
[[ -x "$PYTHON" && -x "$GIT" && -x "$CURL" ]] || die "Python 3.12, Git and curl are required"
[[ -d "$LIB_DIR" && ! -L "$LIB_DIR" ]] || die "deployment library directory is missing or unsafe"

REMOTE_HEAD="$("$GIT" ls-remote --heads "$REPO_URL" "$BRANCH" | /usr/bin/awk 'NR == 1 {print $1}')"
[[ "$REMOTE_HEAD" =~ ^[0-9a-f]{40}$ ]] || die "could not verify current integration branch head"
[[ "$REMOTE_HEAD" == "$SHA" ]] || die "requested SHA is not the current integration branch head"

# Verify both Python matrix jobs for this exact push before executing release code as root.
"$PYTHON" - "$SHA" "$BRANCH" <<'PY'
import json
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sha, branch = sys.argv[1:3]
base = "https://api.github.com/repos/Lixoy1/optimist-bot"
headers = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "NOCTURNE-restricted-deploy-gateway",
    "X-GitHub-Api-Version": "2022-11-28",
}

def get_json(url):
    request = Request(url, headers=headers)
    with urlopen(request, timeout=20) as response:
        return json.load(response)

try:
    query = urlencode({"branch": branch, "head_sha": sha, "per_page": 100})
    runs = get_json(base + "/actions/runs?" + query).get("workflow_runs", [])
    candidates = [
        item for item in runs
        if item.get("name") == "NOCTURNE tests"
        and item.get("head_branch") == branch
        and item.get("head_sha") == sha
        and item.get("event") == "push"
    ]
    if not candidates:
        raise SystemExit("NOCTURNE_DEPLOY_REFUSED=no CI push run exists for this SHA")
    candidates.sort(key=lambda item: item.get("created_at", ""), reverse=True)

    required = {"nocturne-unit-tests (3.11)", "nocturne-unit-tests (3.12)"}
    verified = False
    for run in candidates:
        jobs_url = run.get("jobs_url")
        if not isinstance(jobs_url, str) or not jobs_url.startswith(base + "/"):
            continue
        jobs = get_json(jobs_url + "?per_page=100").get("jobs", [])
        successful = {
            job.get("name")
            for job in jobs
            if job.get("status") == "completed" and job.get("conclusion") == "success"
        }
        if required.issubset(successful):
            print("NOCTURNE_CI_MATRIX=passed")
            print("NOCTURNE_CI_RUN_ID=" + str(run.get("id", "unknown")))
            verified = True
            break
    if not verified:
        raise SystemExit("NOCTURNE_DEPLOY_REFUSED=Python 3.11 and 3.12 CI jobs have not both passed")
except (HTTPError, URLError, TimeoutError, ValueError, KeyError) as exc:
    raise SystemExit("NOCTURNE_DEPLOY_REFUSED=GitHub CI verification unavailable: " + type(exc).__name__)
PY

CONTROLLER="$LIB_DIR/nocturne_core_v2_deploy.$SHA.py"
TEMP_CONTROLLER="$(/usr/bin/mktemp "$LIB_DIR/.nocturne_core_v2_deploy.$SHA.XXXXXX")"
# Use a private, predictable controller path, never execute a partially downloaded file.
"$CURL" --fail --silent --show-error --location --retry 3 \
  "https://raw.githubusercontent.com/Lixoy1/optimist-bot/$SHA/ops/nocturne_core_v2_deploy.py" \
  --output "$TEMP_CONTROLLER" || die "release controller download failed"
[[ -s "$TEMP_CONTROLLER" ]] || die "release controller download is empty"
mv -f -- "$TEMP_CONTROLLER" "$CONTROLLER"
chown root:root "$CONTROLLER"
chmod 0600 "$CONTROLLER"

printf 'NOCTURNE_DEPLOY_REQUESTED_SHA=%s\n' "$SHA"
exec "$PYTHON" "$CONTROLLER" --release-commit "$SHA"
