"""Rare Optimist lore callbacks.

This is original Optimist-side flavor. It is not imported from NOCTURNE and
contains no real-world biographical details or copied private conversation.
"""
from __future__ import annotations

import random
import re
import time
from typing import Any, Callable, Dict, Optional


COOLDOWN_SECONDS = 12 * 60 * 60
RECENT_REPLY_LIMIT = 5

REPLIES = {
    "moon_01": "Некоторые имена не исчезают. Просто со временем произносятся тише. 🌙",
    "moon_02": "Луна сегодня снова красивая. У неё вообще странная память на старые истории.",
    "eyes_01": "Зелёные глаза… иногда одного оттенка хватает, чтобы вспомнить целую главу.",
    "eyes_02": "Есть взгляды, которые не нужно описывать. Достаточно один раз увидеть.",
    "poison_01": "Poison и Banshee. Красивые имена для истории, которую лучше не пересказывать целиком.",
    "poison_02": "Яд не всегда убивает. Иногда он просто остаётся названием старой главы.",
    "memory_01": "Бывает, прошлое не просит вернуться. Просто иногда проверяет, помнишь ли ты.",
    "memory_02": "Не все истории заканчиваются точкой. Некоторые просто перестают звучать вслух.",
    "polina_01": "Некоторые имена до сих пор звучат чуть тише остальных. И этого достаточно.",
}

POLINA_RE = re.compile(r"\bполин[а-яё]*\b", re.IGNORECASE)
EYES_RE = re.compile(r"\bзел[её]н(?:ые|ых|ыми|ым)?\s+глаз(?:а|ы|ах|ами)?\b", re.IGNORECASE)
POISON_RE = re.compile(r"\bpoison\b|\bяд(?:ом|а|у|е)?\b", re.IGNORECASE)
BANSHEE_RE = re.compile(r"\bbanshee\b|\bбанши\b", re.IGNORECASE)
MOON_RE = re.compile(r"\bлуна\b|\bлун[а-яё]*\b|\bmoon\b", re.IGNORECASE)
NOSTALGIA_RE = re.compile(
    r"\b(?:помнишь|снова|тогда|раньше|прошл\w*|люб\w*|скуч\w*|вспомина\w*|красивая снова)\b",
    re.IGNORECASE,
)
GAME_CONTEXT_RE = re.compile(
    r"\b(?:лудо|ludo|дурак|подкидн\w*|мафи[а-яё]*|шериф[а-яё]*|доктор[а-яё]*|"
    r"рол[а-яё]*|голосован\w*|кубик\w*|кост\w*|карт\w*|козыр\w*|ход игрока|"
    r"парт[а-яё]*|раунд\w*|вампир\w*|фамильяр\w*)\b",
    re.IGNORECASE,
)


def cue_strength(text: str, context: str = "") -> tuple[float, str]:
    """Return a rarity probability and response family; zero means no lore cue."""
    combined = f"{context or ''}\n{text or ''}"
    polina = bool(POLINA_RE.search(combined))
    eyes = bool(EYES_RE.search(combined))
    poison = bool(POISON_RE.search(combined))
    banshee = bool(BANSHEE_RE.search(combined))
    moon = bool(MOON_RE.search(combined))
    nostalgia = bool(NOSTALGIA_RE.search(combined))
    game_context = bool(GAME_CONTEXT_RE.search(text or ""))

    # Linked motifs increase confidence; each named cue also has a rare standalone trigger.
    if polina and (eyes or moon or poison or banshee):
        return 0.72, "memory" if moon else ("eyes" if eyes else "poison")
    if poison and banshee and (eyes or moon or nostalgia):
        return 0.62, "poison"
    if eyes and moon:
        return 0.48, "eyes"
    if polina:
        return (0.28 if nostalgia else 0.22), "polina"
    if eyes:
        return (0.22 if nostalgia else 0.14), "eyes"
    if poison:
        return (0.18 if nostalgia else 0.10), "poison"
    if banshee:
        return (0.18 if nostalgia else 0.10), "poison"
    if moon:
        return (0.16 if nostalgia else 0.07), "moon"
    if game_context:
        return 0.0, ""
    return 0.0, ""


def _reply_pool(family: str) -> list[str]:
    prefixes = {
        "moon": ("moon_", "memory_"),
        "eyes": ("eyes_", "memory_"),
        "poison": ("poison_", "memory_"),
        "polina": ("polina_", "memory_"),
        "memory": ("memory_", "moon_", "eyes_"),
    }.get(family, ("memory_",))
    return [
        key for key in REPLIES
        if key.startswith(prefixes)
    ]


def maybe_reply(
    chat_settings: Any,
    chat_id: int,
    thread_id: Optional[int],
    text: str,
    *,
    context: str = "",
    direct: bool = False,
    now: Optional[float] = None,
    roll: Optional[Callable[[], float]] = None,
    chooser: Optional[Callable[[list[str]], str]] = None,
) -> Optional[str]:
    """Return a shared chat-lore callback; intentionally has no owner/user-id filter.

    Any participant whose message contains a supported motif can trigger the
    same character easter egg. Cooldown and rotation belong to the chat/topic,
    not to the creator or an individual member.
    """
    settings = chat_settings[str(chat_id)]
    if not bool(settings.get("polina_lore_enabled", True)):
        return None

    probability, family = cue_strength(text, context)
    if probability <= 0 or not family:
        return None

    # A game role/name must not hijack a routine match discussion.
    game_context = bool(GAME_CONTEXT_RE.search(text or ""))
    explicit_personal_cluster = bool(
        POLINA_RE.search(f"{text or ''}\n{context or ''}")
        and (
            EYES_RE.search(f"{text or ''}\n{context or ''}")
            or MOON_RE.search(f"{text or ''}\n{context or ''}")
        )
    )
    if game_context and not explicit_personal_cluster:
        return None

    scope = str(int(thread_id or 0))
    lore = settings.get("polina_lore")
    state = lore.get(scope, {}) if isinstance(lore, dict) else {}
    if not isinstance(state, dict):
        state = {}

    current = time.time() if now is None else float(now)
    last_ts = float(state.get("last_ts") or 0.0)
    if last_ts and current - last_ts < COOLDOWN_SECONDS:
        return None

    # A direct question or direct mention raises the chance, but does not force
    # a scripted answer on every keyword match.
    threshold = min(0.9, probability + (0.12 if direct else 0.0))
    random_value = (roll or random.random)()
    if random_value >= threshold:
        return None

    recent = [str(x) for x in state.get("recent_reply_ids", [])]
    pool = [key for key in _reply_pool(family) if key not in recent]
    if not pool:
        pool = _reply_pool(family)
    if not pool:
        return None

    reply_id = (chooser or random.choice)(pool)
    response = REPLIES.get(reply_id)
    if not response:
        return None

    if not isinstance(lore, dict):
        lore = {}
        settings["polina_lore"] = lore
    state = lore.setdefault(scope, {})
    if not isinstance(state, dict):
        state = {}
        lore[scope] = state
    state["last_ts"] = current
    state["recent_reply_ids"] = (recent + [reply_id])[-RECENT_REPLY_LIMIT:]
    state["last_family"] = family
    return response
