# Optimist VPS preflight

This workflow is intentionally manual and read-only.

Before running it, configure these repository/environment settings for the Optimist project only:

- Secret `OPTIMIST_VPS_SSH_PRIVATE_KEY`: a dedicated SSH private key for the Linux user `optimist` (multiline OpenSSH key or base64).
- Secret `OPTIMIST_VPS_KNOWN_HOSTS`: a verified known_hosts entry for the VPS.
- Variable `OPTIMIST_VPS_HOST`: VPS hostname or IP address.

Do not reuse the NOCTURNE forced-command key or its `nocturne-ops` account. This workflow logs in as `optimist` and does not request sudo.

It collects host capacity, disk/filesystem metadata, process resource summaries without command-line arguments, listening TCP ports, Optimist path metadata, Git HEAD/status, and selected systemd state properties. It does not read any .env file, print secret values, install packages, create directories, change permissions, start/stop/restart services, or modify files.

Run it from GitHub Actions only after the Optimist-specific SSH key and host fingerprint have been configured and verified.
