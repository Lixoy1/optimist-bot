# Optimist VPS migration runbook

This is a preparation guide, not a deployment. Do not start a second bot process with the same Telegram token while the old instance is still polling.

## 1. Host layout

Optimist must have its own Unix account, code tree, virtual environment, secrets, SQLite database and backups. Do not reuse NOCTURNE's service account, Python environment, directories, `.env`, Telegram token or database.

Use:

- application: `/opt/optimist/app` (owned by root, group-readable by `optimist`)
- virtual environment: `/opt/optimist/venv` (owned by root, group-readable/executable)
- secrets: `/opt/optimist/app/.env` (root-owned, readable only by the `optimist` group)
- persistent data: `/opt/optimist/data` (owned by `optimist`, mode 0700)
- backups: `/opt/optimist/data/backups` (owned by `optimist`, mode 0700)

Create the dedicated service account and persistent data path:

```bash
id optimist >/dev/null 2>&1 || sudo useradd --system --home /opt/optimist --shell /usr/sbin/nologin optimist
sudo install -d -o root -g optimist -m 0750 /opt/optimist
sudo install -d -o optimist -g optimist -m 0700 /opt/optimist/data/backups
```

Clone the audited feature branch, not `main`. The application release is pinned to commit `beb8b60d48d37d33e3bdd5fd21ac6a977366f777` (CI run 252, 126 tests passed). Keep this SHA fixed for the initial VPS rehearsal:

```bash
sudo git clone --single-branch --branch feature/optimist-v3-conversation-edges https://github.com/Lixoy1/optimist-bot.git /opt/optimist/app
sudo git -C /opt/optimist/app checkout --detach 24449a529e0f609a2a5cd2884e13eebbbef86647
sudo chown -R root:optimist /opt/optimist/app
sudo chmod -R g+rX /opt/optimist/app
sudo chmod -R o-rwx /opt/optimist/app
```

The service account must not be able to modify application code or dependencies. It writes runtime state only under `/opt/optimist/data`. Optimist fails startup if the configured data directory is unavailable; it does not silently switch to the current working directory.

## 2. Python environment

Use Python 3.12, which is pinned in `.python-version` and used by CI. Install the project-specific dependency set, not the repository-wide legacy `requirements.txt`:

```bash
sudo python3.12 -m venv /opt/optimist/venv
sudo /opt/optimist/venv/bin/python -m pip install --upgrade pip
sudo /opt/optimist/venv/bin/pip install -r /opt/optimist/app/requirements-optimist-v3.txt
sudo chown -R root:optimist /opt/optimist/venv
sudo chmod -R g+rX /opt/optimist/venv
sudo chmod -R o-rwx /opt/optimist/venv
```

The Optimist v3 dependency file pins the complete runtime dependency set to the exact versions resolved by CI. Do not install the repository-wide legacy `requirements.txt`; NOCTURNE continues to use that independent dependency profile.

## 3. Environment file

Install the reviewed template as a root-owned file that only the service group can read. Edit it locally on the server; do not put real API keys into GitHub or this chat.

```bash
sudo install -o root -g optimist -m 0640 /opt/optimist/app/.env.example /opt/optimist/app/.env
sudoedit /opt/optimist/app/.env
sudo chown root:optimist /opt/optimist/app/.env
sudo chmod 0640 /opt/optimist/app/.env
```

Set at least:

- `TG_TOKEN`
- `OPTIMIST_DEEPSEEK_API_KEY` (required primary dialogue key)
- `DATA_DIR=/opt/optimist/data`
- `HEALTH_HOST=127.0.0.1`
- `PORT=8091` (use a different free local port if 8091 is already occupied)
- `OPTIMIST_REQUIRE_AI_READY=1`
- `OPTIMIST_REQUIRE_SQLITE=1`
- `OPTIMIST_ALLOW_LEGACY_MODELS=0`

Do not add `GROQ_API_KEY`: Groq has been removed from the runtime and is not part of this migration. `GEMINI_API_KEY` and `OPENROUTER_API_KEY` are optional secondary text fallbacks. `GEMINI_IMAGE_API_KEY` is a separate, optional paid Nano Banana 3 key; leaving it blank prevents Gemini image requests even when the text Gemini key is set. Other image provider keys are optional. GitHub Models was retired on July 30, 2026 and is not used. Nano Banana 3 defaults to 1K when explicitly enabled. The template pins DeepSeek Flash for normal dialogue and V4 Pro for reasoning. Do not paste secrets into GitHub files, chat logs, deployment scripts, or this runbook. Do not create a real `.env` in the repository.

## 4. Preflight before switching traffic

Run these checks from the application directory. Pytest is needed only for this preflight; it is not a runtime dependency:

```bash
sudo /opt/optimist/venv/bin/pip install pytest
sudo /opt/optimist/venv/bin/python -m compileall -q optimist_v3
sudo /opt/optimist/venv/bin/python -m py_compile optimist_entrypoint.py optimist_bot_complete_final.py
sudo /opt/optimist/venv/bin/python -m pytest -q tests/test_optimist_v3.py tests/test_optimist_v3_storage.py tests/test_ai_runtime_health.py tests/test_group_memory.py tests/test_production_upgrade.py
```

The hosted CI run #252 compiled the v3 package and legacy entrypoint, then passed 126 targeted Optimist v3 and compatibility tests. Before a live move, run the same preflight commands on the target VPS and complete the Telegram smoke tests below.

Check that the Telegram token belongs to the intended bot, the DeepSeek key is valid, any optional fallback/image keys are valid, and the service account can write to `DATA_DIR`. Before starting, run `sudo ss -ltnp` and confirm port 8091 (or your selected `PORT`) is free. The entrypoint binds the health socket synchronously before Telegram startup; a bind failure aborts startup rather than leaving a false-green service. The VPS template binds the endpoint to `127.0.0.1`, so it is not exposed on the public network. No Groq key is expected. Only one process should poll updates for the token.

## 5. Transfer state safely

The durable state is SQLite; the JSON file is a compatibility mirror. Passive group history is flushed periodically (30 seconds by default, configurable with `OPTIMIST_STATE_FLUSH_SECONDS`) even when Optimist does not answer. Preserve both during handover:

- `optimist_v3.sqlite3`
- `bot_settings_complete_final.json`
- `optimist_state_recovery.json` (if present after a storage interruption)
- the latest verified SQLite backup from `backups/`

For a consistent snapshot, stop the old polling process cleanly before copying the live files, or use SQLite's online backup API while the process is running. Do not copy only the main SQLite file while writes are active and assume the WAL sidecar is irrelevant. Keep an untouched source backup until the new instance has passed its smoke checks.

Copy the snapshot into `/opt/optimist/data` and preserve ownership and restrictive permissions. On first startup, Optimist compares SQLite with the recovery journal and replays a newer journal before refreshing the JSON mirror. Keep this journal during a recovery or migration incident; remove it only after confirming the state is present in SQLite.

## 6. systemd service example

Install the repository's reviewed unit example (kept in sync with this runbook):

```bash
sudo install -o root -g root -m 0644 /opt/optimist/app/deploy/optimist.service.example /etc/systemd/system/optimist.service
sudo chown -R root:optimist /opt/optimist/app /opt/optimist/venv
sudo chmod -R g+rX /opt/optimist/app /opt/optimist/venv
sudo chown -R optimist:optimist /opt/optimist/data
sudo chmod 700 /opt/optimist/data
sudo chown root:optimist /opt/optimist/app/.env
sudo chmod 640 /opt/optimist/app/.env
sudo systemctl daemon-reload
sudo systemctl enable optimist
```

The unit runs as the dedicated `optimist` user, keeps the root-owned code and virtual-environment trees read-only, allows writes only to `/opt/optimist/data`, disables Python bytecode writes, limits rapid restart loops, and uses `UMask=0077`. The `.env` file is root-owned and group-readable only by the service group. Review the unit before installing it.

After reviewing file permissions and confirming that the old polling process is stopped:

```bash
sudo systemctl start optimist
sudo systemctl status optimist
journalctl -u optimist -n 100 --no-pager
```

## 7. Smoke checks and rollback

After startup:

1. Verify the service stays active; from the VPS, `curl -fsS http://127.0.0.1:8091/healthz` must return HTTP 200 for process liveness, and `curl -fsS http://127.0.0.1:8091/readyz` must return HTTP 200 only after storage and DeepSeek startup checks have passed. Replace 8091 if you selected another port.
2. Check startup logs for a successful SQLite initialization/restore and a working AI inference provider.
3. In a private chat, verify `/menu`, settings, direct replies, image requests.
4. In a test group, verify menu sections, per-group isolation, reactions, stickers, replies to bot messages, welcome opt-in, rules, moderation permissions, and the admin-panel status/AI diagnostics buttons.
5. Verify the first scheduled tasks only after checking timezone and chat-level switches.

Rollback: stop the new service, restore the untouched data snapshot if any migration altered it, then start the old instance. Never run both polling processes for the same token.

The repository's Railway deploy workflow targets `main` and the Railway production service. This runbook does not invoke it, modify `main`, or deploy anything.
