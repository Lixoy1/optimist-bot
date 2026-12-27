"""Fail-closed resolution of Optimist runtime storage paths."""
from __future__ import annotations

import os
from pathlib import Path


class RuntimePathError(ValueError):
    """Raised when Optimist storage paths are unsafe or unavailable."""


def resolve_settings_path(data_dir: str, data_file_name: str) -> Path:
    raw_dir = str(data_dir or "").strip()
    raw_name = str(data_file_name or "").strip()
    if not raw_dir:
        raise RuntimePathError("DATA_DIR must be configured")
    directory = Path(raw_dir).expanduser()
    if not directory.is_absolute():
        raise RuntimePathError("DATA_DIR must be an absolute path")
    if (
        not raw_name
        or raw_name in {".", ".."}
        or Path(raw_name).name != raw_name
        or "/" in raw_name
        or "\\" in raw_name
    ):
        raise RuntimePathError("DATA_FILE_NAME must be a plain filename")

    try:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as exc:
        raise RuntimePathError(
            f"DATA_DIR is unavailable: {type(exc).__name__}"
        ) from exc
    if not directory.is_dir():
        raise RuntimePathError("DATA_DIR is not a directory")

    return (directory / raw_name).resolve()
