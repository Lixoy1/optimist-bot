#!/usr/bin/env python3
"""Restricted SSH command dispatcher for the existing NOCTURNE ops keys."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

CONFIG = Path("/usr/local/lib/nocturne-actions/legacy_gateway.json")
DEPLOY = Path("/usr/local/sbin/nocturne-deploy-v2")
PLAYER_QA = Path("/usr/local/sbin/nocturne-player-answer-qa")
PLAYER_QA_COMMAND = "qa-player-answers"
READ_ONLY_COMMANDS = {"", "diagnostics", "backup-live-db", "rehearse-core-v2"}
SHA_COMMAND = re.compile(r"deploy-core-v2 ([0-9a-f]{40})\Z")
PROFILE_ARGUMENT = re.compile(r"--profile=([0-9a-f]{16})\Z")


def reject(message: str, code: int = 126) -> int:
    print("NOCTURNE_GATEWAY_REFUSED=" + message, file=sys.stderr)
    return code


def load_legacy_argv(profile: str | None) -> list[str] | None:
    try:
        config = json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None

    if profile is not None:
        profiles = config.get("legacy_argv_by_profile")
        if not isinstance(profiles, dict):
            return None
        argv = profiles.get(profile)
    else:
        # Backward compatibility for the original single-command gateway config.
        argv = config.get("legacy_argv")
        if argv is None:
            profiles = config.get("legacy_argv_by_profile")
            if isinstance(profiles, dict) and len(profiles) == 1:
                argv = next(iter(profiles.values()))

    if (
        not isinstance(argv, list)
        or not argv
        or not all(isinstance(item, str) and item for item in argv)
    ):
        return None
    executable = Path(argv[0])
    if not executable.is_absolute() or not executable.is_file():
        return None
    return argv


def main() -> int:
    profile: str | None = None
    args = sys.argv[1:]
    if args:
        if len(args) != 1:
            return reject("invalid forced-command profile arguments", 2)
        match_profile = PROFILE_ARGUMENT.fullmatch(args[0])
        if not match_profile:
            return reject("invalid forced-command profile", 2)
        profile = match_profile.group(1)

    original = os.environ.get("SSH_ORIGINAL_COMMAND", "").strip()
    if original == "ssh-gateway-check":
        print("NOCTURNE_SSH_GATEWAY=ready")
        print("FORCED_COMMAND_DISPATCH=verified")
        print("DYNAMIC_RELEASE_SHA=enabled")
        qa_ready = PLAYER_QA.is_file() and not PLAYER_QA.is_symlink() and os.access(PLAYER_QA, os.X_OK)
        print("PLAYER_QA=enabled" if qa_ready else "PLAYER_QA=disabled")
        return 0

    match = SHA_COMMAND.fullmatch(original)
    if match:
        sha = match.group(1)
        os.execv("/usr/bin/sudo", ["/usr/bin/sudo", "-n", str(DEPLOY), sha])
        return 126

    if original == "deploy-core-v2":
        return reject("deploy-core-v2 now requires the exact 40-character tested commit SHA")

    if original == PLAYER_QA_COMMAND:
        if PLAYER_QA.is_symlink() or not PLAYER_QA.is_file() or not os.access(PLAYER_QA, os.X_OK):
            return reject("the fixed player-answer QA helper is not installed", 2)
        os.execv("/usr/bin/sudo", ["/usr/bin/sudo", "-n", str(PLAYER_QA)])
        return 126

    if original not in READ_ONLY_COMMANDS:
        return reject("unsupported command")

    argv = load_legacy_argv(profile)
    if argv is None:
        return reject("legacy diagnostic helper configuration is unavailable or invalid", 2)

    os.execvpe(argv[0], argv, os.environ.copy())
    return 126


if __name__ == "__main__":
    raise SystemExit(main())
