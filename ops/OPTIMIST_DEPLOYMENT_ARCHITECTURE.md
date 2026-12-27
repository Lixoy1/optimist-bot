# Optimist v3 — VPS deployment architecture

Status: design and preflight only. No VPS files or services have been changed.

## Target layout

```text
/opt/optimist/
  releases/
    <git-sha>/
  current -> releases/<active-git-sha>/
  venv/

/var/lib/optimist/                 # StateDirectory, owner optimist, mode 0700
  bot_settings_complete_final.json # temporary compatibility store
  optimist.sqlite3                 # introduced after repository integration
  backups/
  exports/

/etc/optimist/
  optimist.env                     # root:root, mode 0600; never in Git

/etc/systemd/system/
  optimist-bot.service

journald:
  optimist-bot.service logs
```

The existing checkout `/opt/optimist/repo` must be inventoried before any layout changes. Do not delete, move, rename or repurpose it during preflight.

## Isolation rules

- Linux service account: `optimist`.
- NOCTURNE remains under its existing service account, unit, data paths and environment.
- Separate Telegram token, provider configuration, SQLite database, backups, logs and systemd unit.
- No shared `.env`, writable data directory, database, Unix account or systemd unit.
- A shared VPS does not imply shared secrets or shared application state.
- The systemd unit uses `ProtectSystem=strict`, `NoNewPrivileges`, a private tmp directory and only the Optimist state directory as writable storage.
- CPU and memory limits must be set only after read-only capacity and peak-usage measurements. Do not guess them.

## Release strategy

1. Build/test a release in CI.
2. Upload or clone the exact tested commit to `/opt/optimist/releases/<sha>`.
3. Install dependencies into the dedicated `/opt/optimist/venv`.
4. Run compile checks, migration dry-run and import checks without starting Telegram polling.
5. Keep the existing `current` symlink and service untouched until the release passes.
6. Activate with an atomic symlink replacement, then restart only `optimist-bot.service`.
7. Keep at least two previous release directories and a verified database backup.
8. Rollback by stopping Optimist, restoring the previous symlink and starting Optimist. Never touch NOCTURNE.

The systemd example is a template, not an instruction to install it before the VPS inventory and runtime path are verified.

## Telegram polling cutover

One Telegram bot token must have exactly one active long-polling consumer. A Railway and VPS process using the same token must not run simultaneously.

For a zero-ambiguity cutover:
1. Prepare VPS release and database without the production token being active.
2. Test behavior using a separate test bot token and test group.
3. Back up the Railway JSON and record its deployed commit/deployment ID.
4. Stop the Railway Optimist polling process.
5. Start the VPS Optimist service with the production token.
6. Verify one polling consumer, Telegram API health, storage writes and all critical commands.
7. If rollback is needed, stop the VPS service first, then restart the old Railway deployment.
8. Do not delete Railway or its data until the VPS has passed a defined stability window and backup restore has been tested.

## Shared DeepSeek account and quota

A local monthly budget in Optimist cannot enforce a combined limit across Optimist and NOCTURNE if both use the same provider key. If the historical 12M/3M allocation is still desired, use one of:
- separate provider credentials with enforceable per-key limits; or
- a small shared quota broker that atomically reserves tokens per bot scope.

Do not rely on two independent SQLite ledgers to protect one shared provider balance. They cannot see each other's reservations.

## Preflight workflow

Run `.github/workflows/optimist-vps-readonly-preflight.yml` only after installing the server-side forced-command script and configuring the dedicated `optimist-audit` account with a verified host fingerprint.

Required GitHub settings:
- Secret: `OPTIMIST_VPS_AUDIT_SSH_PRIVATE_KEY`
- Secret: `OPTIMIST_VPS_KNOWN_HOSTS`
- Variable: `OPTIMIST_VPS_HOST`

The audit key has no interactive shell and is restricted by `authorized_keys` to `/usr/local/sbin/optimist-vps-preflight`. Do not reuse the Optimist runtime account's key or NOCTURNE's forced-command SSH credentials.

## Not yet decided

- Actual VPS memory/CPU headroom and resource limits.
- Whether the current `/opt/optimist/repo` checkout is still needed or can become a release source.
- Test bot availability.
- Exact production cutover window.
- Whether DeepSeek will use a separate credential or a shared quota broker.
- The stability window before Railway is retired.
