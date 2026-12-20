"""Per-user presentation preferences; the NOCTURNE character canon remains immutable."""
from __future__ import annotations

import re
from typing import Any

PREFERENCE_CHOICES = {
    "profanity": ("off", "adaptive", "open"),
    "tone": ("calm", "classic", "banter"),
    "length": ("short", "normal", "detailed"),
    "humor": ("low", "normal", "high"),
}
DEFAULT_USER_PREFERENCES = {
    "profanity": "adaptive",
    "tone": "classic",
    "length": "normal",
    "humor": "normal",
}
PREFERENCE_LABELS = {
    "profanity": {
        "off": "Без мата",
        "adaptive": "По ситуации",
        "open": "Свободнее",
    },
    "tone": {
        "calm": "Спокойнее",
        "classic": "Как сейчас",
        "banter": "Больше подколов",
    },
    "length": {
        "short": "Кратко",
        "normal": "Обычно",
        "detailed": "Подробно",
    },
    "humor": {
        "low": "Меньше юмора",
        "normal": "Обычно",
        "high": "Больше юмора",
    },
}

_DETAIL_REQUEST_RE = re.compile(
    r"(?:подробн\w*|развернут\w*|пошагов\w*|по пунктам|с примерами|"
    r"полный разбор|максимально детально|объясни подробнее)",
    re.IGNORECASE,
)


def normalize_user_preferences(value: Any) -> dict[str, str]:
    result = dict(DEFAULT_USER_PREFERENCES)
    if not isinstance(value, dict):
        return result
    for key, choices in PREFERENCE_CHOICES.items():
        candidate = str(value.get(key, "")).casefold()
        if candidate in choices:
            result[key] = candidate
    return result


def validate_user_preference(key: str, value: str) -> tuple[str, str]:
    normalized_key = str(key or "").casefold()
    normalized_value = str(value or "").casefold()
    if normalized_key not in PREFERENCE_CHOICES:
        raise ValueError("Неизвестная настройка.")
    if normalized_value not in PREFERENCE_CHOICES[normalized_key]:
        raise ValueError("Недопустимое значение настройки.")
    return normalized_key, normalized_value


def format_user_preference_context(value: Any) -> str:
    """Return a mandatory per-user style overlay without changing the character canon."""
    prefs = normalize_user_preferences(value)
    instructions = [
        "Это обязательные индивидуальные настройки текущего собеседника. Их нужно заметно применять в каждом обычном ответе, а не считать необязательной подсказкой.",
        "Меняется подача, а не новая личность: настройки не затрагивают игровые факты, характер Ноктюрна, его отношения с Полиной, публичный канон или правила приватной хроники.",
        "Не переноси настройки одного участника на других людей в группе.",
    ]

    profanity = prefs["profanity"]
    if profanity == "off":
        instructions.append("Полностью исключи мат и обсценную лексику, включая междометия.")
    elif profanity == "adaptive":
        instructions.append("Используй умеренный разговорный мат, когда он действительно естественен для контекста; не ругайся ради украшения фразы.")
    else:
        instructions.append("В непринуждённом разговоре допускается свободная русская обсценная лексика и крепкие междометия к месту. Не направляй оскорбления на собеседника и не ругайся в каждой фразе.")

    tone = prefs["tone"]
    if tone == "calm":
        instructions.append("Говори спокойнее и мягче, без суеты, но не становись безликим или канцелярским.")
    elif tone == "banter":
        instructions.append("Говори заметно живее и фамильярнее: дружеские подколы, быстрая реакция, ирония и разговорные формулировки должны быть видны в ответе.")
    else:
        instructions.append("Сохраняй привычную манеру Ноктюрна без дополнительного стилистического усиления или приглушения.")

    length = prefs["length"]
    if length == "short":
        instructions.append("Отвечай кратко: обычно 1–3 предложения или до 3 коротких пунктов. Не добавляй справочные разделы и повторные выводы, если их не просили.")
    elif length == "detailed":
        instructions.append("Для игровых и стратегических вопросов давай полный разбор: приоритеты, последовательность действий, причины, ограничения и полезные альтернативы. Не растягивай простую беседу.")
    else:
        instructions.append("Используй естественную среднюю длину ответа: вывод и необходимые пояснения, без длинной статьи.")

    humor = prefs["humor"]
    if humor == "low":
        instructions.append("Юмор и подколы используй редко; отдавай приоритет сути.")
    elif humor == "high":
        instructions.append("В лёгких и игровых темах добавляй заметно больше живого юмора, остроумных замечаний и коротких подколов. Не вставляй шутки в серьёзные темы.")
    else:
        instructions.append("Сохраняй обычный баланс юмора и практической пользы.")

    return "ОБЯЗАТЕЛЬНЫЕ НАСТРОЙКИ ПОДАЧИ ЭТОГО ПОЛЬЗОВАТЕЛЯ:\n- " + "\n- ".join(instructions)


def format_group_preference_context(value: Any) -> str:
    """Describe preferences as chat-wide rules, not as the last speaker's personal style."""
    context = format_user_preference_context(value)
    context = context.replace(
        "ОБЯЗАТЕЛЬНЫЕ НАСТРОЙКИ ПОДАЧИ ЭТОГО ПОЛЬЗОВАТЕЛЯ:",
        "ОБЯЗАТЕЛЬНЫЕ НАСТРОЙКИ ПОДАЧИ ЭТОЙ ГРУППЫ:",
    )
    context = context.replace(
        "Это обязательные индивидуальные настройки текущего собеседника. Их нужно заметно применять в каждом обычном ответе, а не считать необязательной подсказкой.",
        "Это общие настройки для всех участников текущей группы. Применяй их ко всем обычным ответам в этом чате.",
    )
    context = context.replace(
        "Не переноси настройки одного участника на других людей в группе.",
        "Не переноси эти групповые настройки в личные чаты или другие группы.",
    )
    return context


def apply_response_preferences(
    text: str,
    preferences: Any,
    *,
    user_text: str = "",
) -> str:
    """Enforce the short-answer preference after generation while respecting explicit detail requests."""
    value = str(text or "").strip()
    prefs = normalize_user_preferences(preferences)
    if (
        not value
        or prefs["length"] != "short"
        or _DETAIL_REQUEST_RE.search(str(user_text or ""))
    ):
        return value

    # Split on sentence boundaries and paragraph breaks so both prose and lists
    # are shortened without cutting a word in half.
    chunks = [
        part.strip()
        for part in re.split(r"(?<=[.!?])\s+|\n+", value)
        if part.strip()
    ]
    if len(chunks) <= 3 and len(value) <= 560:
        return value

    kept: list[str] = []
    for part in chunks:
        candidate = " ".join([*kept, part])
        if len(kept) >= 3 or len(candidate) > 560:
            break
        kept.append(part)
    if not kept:
        clipped = value[:557].rsplit(" ", 1)[0].rstrip(" ,;:-")
        return (clipped or value[:557].rstrip()) + "…"

    result = " ".join(kept).rstrip(" ,;:-")
    if len(result) < len(value):
        result += "…"
    return result
