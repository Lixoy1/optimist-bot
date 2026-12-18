"""Per-user presentation preferences; the NOCTURNE character canon remains immutable."""
from __future__ import annotations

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
    """Return a small style overlay; never rewrites personality or memory instructions."""
    prefs = normalize_user_preferences(value)
    instructions = [
        "Это индивидуальные настройки подачи ответа текущему собеседнику, а не новая личность.",
        "Сохраняй неизменными характер Ноктюрна, его отношения с Полиной, публичный канон и все правила приватной хроники.",
        "Не переноси настройки одного участника на других людей в группе.",
    ]

    profanity = prefs["profanity"]
    if profanity == "off":
        instructions.append("Не используй мат и обсценную лексику.")
    elif profanity == "adaptive":
        instructions.append("Используй умеренный разговорный мат только когда он естественен для контекста; не ругайся ради украшения фразы.")
    else:
        instructions.append("Допускается более свободная и выразительная обсценная лексика к месту, но не направляй оскорбления на собеседника и не ругайся в каждой фразе.")

    tone = prefs["tone"]
    if tone == "calm":
        instructions.append("Подавай мысли спокойнее и мягче, но не становись безликим или канцелярским.")
    elif tone == "banter":
        instructions.append("Чуть чаще используй дерзкую дружескую иронию и игровые подколы, не превращая их в хамство.")
    else:
        instructions.append("Сохраняй привычную манеру Ноктюрна без стилистического усиления или приглушения.")

    length = prefs["length"]
    if length == "short":
        instructions.append("Предпочитай короткие ответы: обычно 1–3 предложения; разворачивай детали, только если пользователь просит или задача действительно сложная.")
    elif length == "detailed":
        instructions.append("При сложных игровых вопросах давай подробные объяснения, последовательность действий и важные оговорки; не растягивай простые беседы.")
    else:
        instructions.append("Используй естественную среднюю длину ответа; не превращай каждую реплику в длинный гайд.")

    humor = prefs["humor"]
    if humor == "low":
        instructions.append("Юмор и подколы используй реже, отдавай приоритет сути.")
    elif humor == "high":
        instructions.append("Добавляй больше живого юмора, когда ситуация располагает; в серьёзных темах юмор отключается.")
    else:
        instructions.append("Сохраняй обычный баланс юмора и практической пользы.")

    return "ИНДИВИДУАЛЬНЫЕ НАСТРОЙКИ ПОДАЧИ:\n- " + "\n- ".join(instructions)
