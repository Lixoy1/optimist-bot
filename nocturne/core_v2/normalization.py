from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from typing import Any


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def canonical_json(value: Any) -> str:
    """Canonical JSON serialization. NaN/Infinity are rejected."""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def parse_json_value(value: str | bytes | Any) -> Any:
    """Parse a previously serialized JSON value; preserve native values as-is."""
    if isinstance(value, bytes):
        value = value.decode("utf-8")
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    return value


def canonical_stored_json(value: str | Any) -> str:
    return canonical_json(parse_json_value(value))


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_name(value: str) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold().replace("ё", "е")
    text = re.sub(r"[\s_\-‐‑–—]+", "", text)
    return text


def require_nonempty(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field} must be a non-empty string")
    return text


def check_confidence(value: float | None, field: str = "confidence") -> float | None:
    if value is None:
        return None
    n = float(value)
    if not 0 <= n <= 1:
        raise ValueError(f"{field} must be between 0 and 1")
    return n
