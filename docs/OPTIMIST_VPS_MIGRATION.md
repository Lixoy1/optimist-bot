# Optimist VPS migration runbook

This is a preparation and controlled-rehearsal guide, not an instruction to start the bot immediately. Never run two polling processes with the same Telegram token.

## 1. Isolation and host layout

Optimist is a separate application. Do not reuse NOCTURNE's Unix account, Python environment, directories, secrets, Telegram token, SQLite database, service or deployment scripts.

The dedicated VPS layout is:

- service account/group: `optimist-app` / `optimist-app`
- application: `/opt/optimist-app/app` (root-owned, read-only to the service)
- virtual environment: `/opt/optimist-app/venv` (root-owned, read/execute only)
- secrets: `/etc/optimist/optimist.env` (root:root, mode 0600; parent directory mode 0700)
- persistent state: `/opt/optimist-app/data` (optimist-app:optimist-app, mode 0750)
- logs: systemd journal; the application does not need a writable log directory
- health endpoint: `127.0.0.1:8091`

The dedicated account must not have a login shell or sudo access. The current VPS has already been provisioned with this account and directory structure. Do not recreate it or recursively change ownership.

For a fresh host, the intended account and directory setup is:

```bash
sudo groupadd --system optimist-app
sudo useradd --system --gid optimist-app --home-dir /nonexistent --no-create-home --shell /usr/sbin/nologin optimist-app

sudo install -d -o root -g optimist-app -m 0750 \
  /opt/optimist-app /opt/optimist-app/app /opt/optimist-app/venv
sudo install -d -o optimist-app -g optimist-app -m 0750 \
  /opt/optimist-app/data /opt/optimist-app/logs
sudo install -d -o root -g root -m 0700 /etc/optimist
```

## 2. Application release and Python environment

Use the audited feature branch, not `main`:

```bash
sudo git clone --no-tags --single-branch \
  --branch feature/optimist-v3-conversation-edges \
  https://github.com/Lixoy1/optimist-bot.git \
  /opt/optimist-app/app
```

The current VPS rehearsal snapshot is pinned to commit `e53c5519948a95ddeb45d5f832ed649a5c9388bf`. Confirm its CI result before treating it as a production release. Do not merge this branch into `main` as part of the VPS rehearsal.

Use Python 3.12 and the project-specific pinned runtime requirements:

```bash
sudo /usr/bin/python3.12 -m venv /opt/optimist-app/venv
sudo /opt/optimist-app/venv/bin/python -m pip install \
  --no-cache-dir \
  -r /opt/optimist-app/app/requirements-optimist-v3.txt
sudo /opt/optimist-app/venv/bin/python -m pip check
```

Do not install the repository-wide legacy `requirements.txt`. Do not reuse the old mixed `/opt/optimist` tree or its virtual environment. Do not run recursive `chown` or `chmod` commands against that old tree.

## 3. Environment and secrets

The repository contains only the non-secret template `.env.example`. The real environment file belongs outside the repository:

```bash
sudo install -o root -g root -m 0600 \
  /opt/optimist-app/app/.env.example \
  /etc/optimist/optimist.env
sudoedit /etc/optimist/optimist.env
sudo chown root:root /etc/optimist/optimist.env
sudo chmod 0600 /etc/optimist/optimist.env
sudo chmod 0700 /etc/optimist
```

Set at least:

- `TG_TOKEN`
- `OPTIMIST_DEEPSEEK_API_KEY`
- `DATA_DIR=/opt/optimist-app/data`
- `HEALTH_HOST=127.0.0.1`
- `PORT=8091`
- `OPTIMIST_REQUIRE_AI_READY=1`
- `OPTIMIST_REQUIRE_SQLITE=1`
- `OPTIMIST_ALLOW_LEGACY_MODELS=0`

DeepSeek is the required primary inference provider for startup readiness. The current readiness probe tests DeepSeek with a real inference request. Optional Gemini and OpenRouter text fallbacks are not part of the startup readiness probe; they can be configured separately and verified through diagnostics. Do not assume a fallback key makes a failed DeepSeek startup acceptable.

Groq is disabled and must not be configured. Do not copy any old Groq key. `GEMINI_IMAGE_API_KEY` is separate from the text Gemini key and enables a separately billed image provider only when explicitly supplied. Other image-provider keys are optional.

Never paste secrets into chat, GitHub, source files, shell history, deployment scripts or this runbook. Do not create a real `.env` file inside the repository.

## 4. Storage and state transfer

The durable state is SQLite at:

```text
/opt/optimist-app/data/optimist_v3.sqlite3
```

The JSON file is a compatibility mirror, not the authoritative store. The recovery journal and SQLite backups also live under `DATA_DIR`. Preserve these files when transferring an existing Optimist installation:

- `optimist_v3.sqlite3`
- `bot_settings_complete_final.json`
- `optimist_state_recovery.json` if present
- the latest verified backup in `backups/`

For a consistent snapshot, stop the old polling process cleanly before copying live files, or use SQLite's online backup API. Do not copy only the main database file while writes are active and assume the WAL sidecar is irrelevant. Keep an untouched source backup until the new instance passes all smoke checks.

On first startup, Optimist checks the recovery journal and restores a newer journal into SQLite before refreshing the JSON mirror. Do not remove a recovery journal during an incident until the recovered state is verified.

The service account must be able to write to `DATA_DIR`. SQLite, its WAL/SHM files, JSON mirror, recovery journal and backups all remain inside this directory. The systemd unit grants no other persistent write location.

## 5. Preflight checks

Before starting the service:

1. Confirm the application branch and pinned commit.
2. Run `pip check` in the runtime environment.
3. Run Python compilation checks.
4. Run the test suite in CI or a separate temporary test environment. Do not install pytest into the production runtime venv.
5. Confirm that the Telegram token belongs to the intended Optimist bot.
6. Confirm the DeepSeek key and base URL/model configuration.
7. Confirm that `optimist-app` can write to `/opt/optimist-app/data`.
8. Confirm that port 8091 is free.
9. Confirm that no old process is polling with the same Telegram token.

Useful read-only checks:

```bash
sudo -u optimist-app /opt/optimist-app/venv/bin/python --version
sudo -u optimist-app test -r /opt/optimist-app/app/optimist_entrypoint.py
sudo -u optimist-app test -w /opt/optimist-app/data
sudo ss -ltnp
systemctl is-active nocturne.service
```

The entrypoint binds the health socket synchronously before Telegram startup. A bind failure aborts startup. The configured VPS endpoint listens only on loopback and is not exposed publicly.

## 6. systemd service

The repository unit is now aligned with the actual VPS account and paths. Review it before installation:

```bash
sudo install -o root -g root -m 0644 \
  /opt/optimist-app/app/deploy/optimist.service.example \
  /etc/systemd/system/optimist.service
sudo systemd-analyze verify /etc/systemd/system/optimist.service
sudo systemctl daemon-reload
```

The unit runs as `optimist-app`, reads `/etc/optimist/optimist.env`, executes the isolated virtual environment, keeps the code tree read-only, and allows persistent writes only under `/opt/optimist-app/data`. Logs go to the systemd journal. It uses `UMask=0077`, restricted address families and standard systemd filesystem/kernel hardening.

Do not enable or start the service until the environment file, state-transfer decision, token ownership and old polling process have all been verified. The unit installation itself does not start the bot.

When explicitly approved for the controlled first start:

```bash
sudo systemctl enable optimist
sudo systemctl start optimist
sudo systemctl status optimist --no-pager
journalctl -u optimist -n 100 --no-pager
```

## 7. Smoke checks and rollback

After an approved start:

1. Confirm the service remains active.
2. `curl -fsS http://127.0.0.1:8091/healthz` must return HTTP 200 for process liveness.
3. `curl -fsS http://127.0.0.1:8091/readyz` must return HTTP 200 only after startup readiness is complete.
4. Inspect logs for successful SQLite initialization/restore and successful DeepSeek inference readiness.
5. In a private chat, verify `/menu`, settings, direct replies and image requests.
6. In a test group, verify per-group settings, context isolation, reactions, stickers, replies to bot messages, welcome opt-in, rules, moderation permissions and admin diagnostics.
7. Check timezone and chat-level switches before allowing scheduled tasks to deliver messages.

Rollback: stop the new service, preserve its logs, restore the untouched data snapshot if a migration changed state, then start the old instance only after confirming the new polling process is stopped. Never run both polling processes for the same token.

The Railway deployment workflow targets `main` and the Railway production service. This runbook does not invoke that workflow, modify `main`, or deploy to Railway.
