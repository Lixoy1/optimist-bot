# NOCTURNE VPS read-only diagnostics

The SSH key for `nocturne-ops` remains restricted by OpenSSH to one forced command.
After the one-time root setup, the authorized key invokes only:

```text
sudo -n /usr/local/sbin/nocturne-ops
```

The matching sudoers rule must permit this exact root-owned script with no arguments:

```sudoers
nocturne-ops ALL=(root) NOPASSWD: /usr/local/sbin/nocturne-ops ""
```

The script is installed as `root:root` mode `0755`. The SSH account cannot modify it.
No shell, arbitrary command, PTY, forwarding, deployment, or service mutation is enabled.
The script uses fixed command arguments and prints only allowlisted systemd properties,
sanitized process/systemd entrypoint identifiers, metadata-only file inventory, a content
fingerprint, and a sanitized journal summary. Raw journal messages, environment variables,
process arguments, tokens, user text, and database contents are never printed.

## Root execution safety

The diagnostics script itself runs as root only to read protected system metadata and
systemd journal records. It never invokes the application's virtualenv interpreter as
root. The Python version check is explicitly dropped to the unprivileged `optimist`
account with `runuser`. Application source files are read only for SHA-256 hashing;
file contents are never printed or executed.

## What it reports

- Host time, hostname, uptime, disk and memory availability.
- Selected non-secret systemd properties for `nocturne.service`.
- Process PID, elapsed time, CPU/memory usage, process state, executable, working directory, and sanitized Python entrypoint/module identifiers parsed independently from process argv and systemd ExecStart. Raw process arguments and inline code are never printed.
- The configured virtualenv Python version and identity (`sys.prefix`, executable, and venv status), checked as `optimist`.
- A SHA-256 fingerprint over source and knowledge files under `/opt/nocturne`, including hidden knowledge directories while excluding virtualenvs, Git metadata, caches, logs, backups, and environment files. Aggregate inventory counters show why files were included or skipped.
- Metadata-only checks for the expected NOCTURNE entrypoint, runtime module, knowledge package, guide corpus, virtualenvs, persistent SQLite path, and known environment-file locations. Environment contents are never opened.
- Aggregate file layout counts by approved top-level category and extension.
- A bounded, metadata-only file inventory showing relative filenames, byte size, ownership, permissions, and modification time. Environment files, sensitive-looking paths, symlinks, and excluded runtime directories are skipped. No file contents are opened or printed.
- A separate procfs file-descriptor probe identifies SQLite database/WAL/SHM files actually held open by the running service. It reports descriptor number and filesystem metadata only; it never reads database contents or rows, and filters sensitive-looking or unsafe paths.
- A 24-hour journal summary across all priorities (up to 500 entries), with severity totals and recognized signatures only; raw messages are omitted.

## One-time VPS setup

Install the sudoers entry only after validating it with `visudo -cf`. Update only the
public-key line belonging to the current `nocturne_github_actions` key so its forced
command is the fixed `sudo -n` invocation above. Keep the existing `restrict` option.

Updating the diagnostics script does not restart or modify the NOCTURNE service.


## File inventory safety boundary

The bounded file inventory uses lstat and does not follow symlinks. It lists paths only
after filtering environment and sensitive-looking filenames. It reports no file contents,
database rows, schema, SQL values, environment values, process arguments, or embedded
inline Python code. SQLite database, WAL, and SHM paths may be identified by name and
metadata so their location can be matched to the application configuration without
opening the database.


## Active SQLite handle probe

The diagnostic script scans the running service's procfs file-descriptor links and reports only regular files whose path ends in a SQLite database, WAL, SHM, or journal suffix. It follows the descriptor link only for stat metadata, never reads file bytes, and filters sensitive-looking or unsafe paths. This can identify which database the live process currently has open without querying or modifying that database.
