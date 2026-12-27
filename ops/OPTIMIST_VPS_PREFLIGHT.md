# Optimist VPS preflight

This workflow is manual-only and uses a dedicated forced-command audit account. It is not a general shell connection.

## One-time server setup

1. Create a separate unprivileged Linux account named `optimist-audit`. Do not use the Optimist runtime account and never reuse the NOCTURNE forced-command account/key.
2. Install `ops/optimist-vps-preflight.sh` from the reviewed feature branch as `/usr/local/sbin/optimist-vps-preflight`, owned by `root:root`, mode `0755`.
3. Create `~optimist-audit/.ssh/authorized_keys`, owned by `optimist-audit`, mode `0600`.
4. Add a dedicated Ed25519 public key with the forced-command restriction below. Replace the key body with the public key generated for this audit account:

```text
restrict,command="/usr/local/sbin/optimist-vps-preflight" ssh-ed25519 AAAA... optimist-vps-audit
```

5. The script runs as the unprivileged audit user. It does not use sudo. It reads only general host metrics, process names/resource summaries, service state properties, and metadata for selected Optimist paths. If the Git checkout is not readable, it reports that and continues.
6. Verify the VPS host key fingerprint out-of-band before adding it to GitHub's known_hosts secret.

## GitHub configuration

Configure these Optimist-specific repository secrets/variables:

- Secret `OPTIMIST_VPS_AUDIT_SSH_PRIVATE_KEY`: private key matching the restricted public key above (multiline OpenSSH key or base64).
- Secret `OPTIMIST_VPS_KNOWN_HOSTS`: verified known_hosts line for the VPS.
- Variable `OPTIMIST_VPS_HOST`: VPS hostname or IP.

Do not reuse `NOCTURNE_SSH_PRIVATE_KEY`, `NOCTURNE_KNOWN_HOSTS`, the `nocturne-ops` account, or the `optimist` runtime user's SSH key.

## What the workflow does

It logs in as `optimist-audit` without a remote command or interactive shell. The SSH authorized_keys forced command runs the server-installed read-only script.

The script reports:
- host name, account and uptime;
- CPU count and memory totals;
- filesystem and block-device metadata;
- top processes by resource usage without command-line arguments;
- listening TCP ports;
- metadata for `/opt/optimist`, `/opt/optimist/repo`, `/var/lib/optimist` and `/etc/optimist`;
- Optimist repository HEAD/status if readable;
- matching Optimist/NOCTURNE service names and selected non-secret systemd properties.

It does not read .env contents, print command-line arguments, run sudo, install packages, create directories, change permissions, start/stop/restart services, or modify files.

No SSH connection has been made and no server account/script has been installed yet.
