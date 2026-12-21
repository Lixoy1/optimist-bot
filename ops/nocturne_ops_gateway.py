#!/usr/bin/env python3
"""Restricted SSH command dispatcher for the existing NOCTURNE ops key."""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

CONFIG = Path("/usr/local/lib/nocturne-actions/legacy_gateway.json")
DEPLOY = Path("/usr/local/sbin/nocturne-deploy-v2")
READ_ONLY_COMMANDS = {"", "diagnostics", "backup-live-db", "rehearse-core-v2"}
SHA_COMMAND = re.compile(r"deploy-core-v2 ([0-9a-f]{40})\\Z")


def reject(message: str, code: int = 126) -> int:
    print("NOCTURNE_GATEWAY_REFUSED=" + message, file=sys.stderr)
    return code


def main() -> int:
    original = os.environ.get("SSH_ORIGINAL_COMMAND", "").strip()
    if original == "ssh-gateway-check":
        print("NOCTURNE_SSH_GATEWAY=ready")
        print("FORCED_COMMAND_DISPATCH=verified")
        print("DYNAMIC_RELEASE_SHA=enabled")
        return 0

    match = SHA_COMMAND.fullmatch(original)
    if match:
        sha = match.group(1)
        os.execv("/usr/bin/sudo", ["/usr/bin/sudo", "-n", str(DEPLOY), sha])
        return 126

    if original == "deploy-core-v2":
        return reject("deploy-core-v2 now requires the exact 40-character tested commit SHA")

    if original not in READ_ONLY_COMMANDS:
        return reject("unsupported command")

    try:
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
        argv = config.get("legacy_argv")
        if not isinstance(argv, list) or not argv or not all(isinstance(item, str) for item in argv):
            return reject("legacy diagnostic command configuration is invalid", 2)
        executable = Path(argv[0])
        if not executable.is_absolute() or not executable.is_file():
            return reject("legacy diagnostic helper is unavailable", 2)
    except (OSError, ValueError, TypeError):
        return reject("legacy diagnostic helper configuration is unavailable", 2)

    os.execvpe(argv[0], argv, os.environ.copy())
    return 126


if __name__ == "__main__":
    raise SystemExit(main())
