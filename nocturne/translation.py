"""Safety helpers for Russian localization of approved English game guides.

The original source remains immutable and authoritative for provenance. A Russian
adaptation is a searchable derivative, never an independent supporting source.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

URL_RE = re.compile(r"https?://[^\s<>()\[\]{}]+", re.IGNORECASE)
NUMBER_RE = re.compile(r"(?<![\w])\d+(?:[.,]\d+)?\s*%?", re.UNICODE)
TRAILING_URL_PUNCTUATION = ".,;:!?)]}'\""


def detect_text_language(text: str) -> str:
    """Return ru/en/mixed using a conservative Cyrillic/Latin letter ratio."""
    value = str(text or "")
    # Short approved snippets and compact test fixtures still need a language label.
    # URLs are excluded because Latin hostnames do not make a Russian guide bilingual.
    value = URL_RE.sub(" ", value)
    cyrillic = len(re.findall(r"[а-яё]", value, flags=re.IGNORECASE))
    latin = len(re.findall(r"[a-z]", value, flags=re.IGNORECASE))
    if cyrillic >= 12 and cyrillic > latin * 1.15:
        return "ru"
    if latin >= 12 and latin > cyrillic * 1.15:
        return "en"
    return "mixed"


def _numbers(text: str) -> Counter[str]:
    values = []
    for match in NUMBER_RE.findall(str(text or "")):
        normalized = re.sub(r"\s+", "", match).replace(",", ".")
        values.append(normalized)
    return Counter(values)


def _urls(text: str) -> list[str]:
    return [
        match.rstrip(TRAILING_URL_PUNCTUATION)
        for match in URL_RE.findall(str(text or ""))
    ]


def translation_integrity_errors(original: str, translated: str) -> list[str]:
    """Reject adaptations that silently change numeric claims, URLs or language."""
    errors: list[str] = []
    if not str(translated or "").strip():
        return ["empty_translation"]
    if _numbers(original) != _numbers(translated):
        errors.append("numeric_tokens_changed")
    if _urls(original) != _urls(translated):
        errors.append("urls_changed")
    if detect_text_language(translated) != "ru":
        errors.append("translation_is_not_russian")
    return errors


def source_is_eligible_for_translation(source: dict[str, Any] | None, body: str) -> bool:
    """Only translate approved, English, article-like content of bounded size."""
    if not isinstance(source, dict):
        return False
    language = str(source.get("language") or "").casefold()
    if language != "en" and detect_text_language(body) != "en":
        return False
    if detect_text_language(body) != "en":
        return False
    source_type = str(source.get("source_type") or source.get("type") or "").casefold()
    excluded = {
        "store_listing", "official_store", "official_app_store_release_notes",
        "official_community", "telegram_community_channel", "telegram_channel",
        "community_video", "community_video_channel", "spoiler_channel",
    }
    if source_type in excluded:
        return False
    return bool(str(body or "").strip()) and len(body) <= 18_000
