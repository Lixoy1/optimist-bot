# NOCTURNE VPS read-only diagnostics

The SSH key for `nocturne-ops` remains restricted by OpenSSH to the forced command
`/usr/local/sbin/nocturne-ops`. This file describes the read-only program installed at
that path. It does not enable an interactive shell, arbitrary commands, forwarding,
or deployment.

## What it reports

- Host time, hostname, uptime, disk and memory availability.
- Selected non-secret systemd properties for `nocturne.service`.
- Process PID, elapsed time, CPU/memory usage, process state, executable and working directory.
- The configured virtualenv Python version.
- A SHA-256 fingerprint over source and knowledge files under `/opt/nocturne`.
- A 24-hour warning-level journal summary.

## Journal privacy

Raw journal lines are never printed. The summarizer emits only allowlisted categories,
exception class names, timestamps, and source basename/line locations. It intentionally
omits raw exception messages, user text, URLs, tokens, environment variables, process
arguments, database contents, and `.env` files.

If the restricted account cannot read the system journal, the output reports that
journal access is unavailable. It does not attempt sudo or change account permissions.

## Install on the VPS

After this change is merged, install the pinned script version as root. The command should
download from a fixed commit URL, verify the SHA-256 digest, and atomically install it at
`/usr/local/sbin/nocturne-ops` with owner `root:root` and mode `0755`.

The SSH forced-command entry in `authorized_keys` and the NOCTURNE systemd service are
not changed. No service restart is required to update the diagnostics command.
