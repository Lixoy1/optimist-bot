"""Deterministic extraction of explicitly stated game facts for opt-in memory."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class MemoryCandidate:
    memory_type: str
    content: str
    label: str


_PATTERNS: tuple[tuple[str, str, str, re.Pattern[str], Callable[[str], str]], ...] = (
    (
        "server",
        "Игровой сервер",
        "server",
        re.compile(
            r"(?:мой\s+сервер|играю\s+на\s+сервере|я\s+играю\s+на\s+сервере|я\s+на)\s*[:#№]?\s*(\d{1,6})\s*(?:сервере?)?\b",
            re.IGNORECASE,
        ),
        lambda value: f"Сервер: {value}",
    ),
    (
        "level",
        "Уровень аккаунта",
        "level",
        re.compile(
            r"(?:мой\s+уровень(?:\s+аккаунта)?|у\s+меня\s+уровень)\s*[:#№]?\s*(\d{1,5})\b",
            re.IGNORECASE,
        ),
        lambda value: f"Уровень аккаунта: {value}",
    ),
    (
        "focus",
        "Основной атрибут",
        "focus",
        re.compile(
            r"(?:мой\s+основной\s+атрибут|мой\s+основной\s+фокус|мой\s+фокус|основной\s+фокус)\s*[:=—-]?\s*"
            r"(интеллект|сила|харизма|воля|intellect|strength|allure|spirit)\b",
            re.IGNORECASE,
        ),
        lambda value: f"Основной фокус: {value}",
    ),
    (
        "warden",
        "Основной Смотритель",
        "warden",
        re.compile(
            r"(?:мой\s+основной\s+смотритель|у\s+меня\s+основной\s+смотритель)\s*[:=—-]?\s*"
            r"([A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё'’ -]{1,35})",
            re.IGNORECASE,
        ),
        lambda value: f"Основной Смотритель: {value.strip(' .,!?:;')}",
    ),
    (
        "goal",
        "Игровая цель",
        "goal",
        re.compile(
            r"(?:моя\s+цель\s*(?:в\s+игре)?|"
            r"коплю|собираю|откладываю|хочу\s+накопить)\s*[:=—-]?\s*"
            r"([^.!?\n]{3,180})",
            re.IGNORECASE,
        ),
        lambda value: f"Цель: {value.strip(' .,!?:;')}",
    ),
)


def extract_game_memory_candidates(text: str, *, limit: int = 5) -> list[MemoryCandidate]:
    """Extract only clear game-profile statements; never save anything automatically."""
    value = (text or "").strip()
    if not value or value.startswith("/"):
        return []

    candidates: list[MemoryCandidate] = []
    seen: set[str] = set()
    for memory_type, label, _key, pattern, formatter in _PATTERNS:
        match = pattern.search(value)
        if not match:
            continue
        # A bare "я на 104" is too ambiguous to treat as a server claim.
        # Keep the shorthand only when the sentence itself gives game context.
        if memory_type == "server" and match.group(0).casefold().startswith("я на"):
            if not re.search(r"(сервер|играю|в игре|игров)", value, re.IGNORECASE):
                continue
        raw = " ".join(match.group(1).split())
        if memory_type == "level":
            try:
                number = int(raw)
            except ValueError:
                continue
            if not 1 <= number <= 100_000:
                continue
        if memory_type == "focus":
            # A bare "основной фокус" is only accepted alongside an explicit
            # game-account marker. Avoid turning general work/life goals into game memory.
            bare_focus = bool(re.search(r"основной\s+фокус", value, re.IGNORECASE))
            explicitly_owned = bool(
                re.search(r"мой\s+основной\s+фокус", value, re.IGNORECASE)
            )
            has_game_context = bool(re.search(
                r"(сервер|уровень\s+аккаунта|играю|в\s+игре|смотрител|партнер|кровь|конклав)",
                value,
                re.IGNORECASE,
            ))
            if bare_focus and not explicitly_owned and not has_game_context:
                continue
        if memory_type == "warden":
            raw = raw.strip(" .,!?:;")
            raw = re.split(
                r"\s+(?:и|но|а|сейчас|теперь|потому\s+что)\s+",
                raw,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0]
        if memory_type == "goal":
            # "Коплю" is useful only when the phrase clearly concerns the game.
            if not re.search(
                r"(кров|ресурс|предмет|событ|талант|смотрител|партнер|питом|"
                r"уров|прокач|ивент|конклав|двор|атрибут)",
                raw,
                re.IGNORECASE,
            ):
                continue
            raw = raw[:160]
        content = formatter(raw)
        normalized = re.sub(r"\s+", " ", content.casefold()).strip()
        if normalized in seen:
            continue
        seen.add(normalized)
        candidates.append(
            MemoryCandidate(
                memory_type=memory_type,
                content=content[:300],
                label=label,
            )
        )
        if len(candidates) >= max(1, min(limit, 5)):
            break
    return candidates
