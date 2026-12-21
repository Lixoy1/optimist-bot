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
    r"(?:подробн\w*|развернут\w*|пошагов\w*|по шагам|по пунктам|с примерами|"
    r"полный разбор|максимально детально|объясни подробнее|расшифруй|систематизируй|"
    r"не сокращай|по каждому пункту|детально разобрать)",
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
    setting_names = {
        "profanity": {"off": "без мата", "adaptive": "мат по ситуации", "open": "свободнее"},
        "tone": {"calm": "спокойная", "classic": "обычная", "banter": "дружеские подколы"},
        "length": {"short": "кратко", "normal": "обычно", "detailed": "подробно"},
        "humor": {"low": "меньше юмора", "normal": "обычный юмор", "high": "больше юмора"},
    }
    active_profile = (
        f"Активный профиль: мат — {setting_names['profanity'][prefs['profanity']]}; "
        f"манера — {setting_names['tone'][prefs['tone']]}; "
        f"длина — {setting_names['length'][prefs['length']]}; "
        f"юмор — {setting_names['humor'][prefs['humor']]}."
    )
    instructions = [
        "Это обязательные индивидуальные настройки текущего собеседника. Ставь их выше стандартной манеры ответа и заметно применяй в каждом обычном ответе.",
        active_profile,
        "Меняется подача, а не новая личность: настройки не затрагивают игровые факты, характер Ноктюрна, его отношения с Полиной, публичный канон или правила приватной хроники.",
        "Не переноси настройки одного участника на других людей в группе.",
    ]

    profanity = prefs["profanity"]
    if profanity == "off":
        instructions.append("Полностью исключи мат и обсценную лексику, включая междометия.")
    elif profanity == "adaptive":
        instructions.append("Используй умеренный разговорный мат, когда он действительно естественен для контекста; не ругайся ради украшения фразы.")
    else:
        instructions.append("В лёгких, игровых и бытовых темах используй заметно более свободную русскую обсценную лексику и крепкие междометия. Не избегай мата излишней вежливостью, но не ругайся в каждой фразе и никогда не направляй оскорбления на собеседника.")

    tone = prefs["tone"]
    if tone == "calm":
        instructions.append("Говори спокойнее и мягче, без суеты, но не становись безликим или канцелярским.")
    elif tone == "banter":
        instructions.append("В лёгких и игровых темах говори живее и фамильярнее: добавляй дружеские подколы, быструю реакцию и иронию, а не только нейтральную справку. Серьёзный вопрос сначала решай по существу.")
    else:
        instructions.append("Сохраняй привычную манеру Ноктюрна без дополнительного стилистического усиления или приглушения.")

    length = prefs["length"]
    if length == "short":
        instructions.append("Отвечай компактно, но полностью. Сохраняй главный вывод, обязательные шаги, важные условия и риск ошибки. Если механика или задача многоэтапная, можно выйти за пределы 1–3 предложений: сокращай повторы, а не содержание. Не обрывай пункт или мысль ради формального лимита.")
    elif length == "detailed":
        instructions.append("Для игровых и стратегических вопросов давай полный разбор: приоритеты, последовательность действий, причины, ограничения и полезные альтернативы. Не растягивай простую беседу.")
    else:
        instructions.append("Используй естественную среднюю длину. Для обычного игрового вопроса дай законченный ответ с объяснением нужных условий; для сложной механики или стратегии раскрой всю последовательность действий, не превращая её в поверхностную выжимку.")

    humor = prefs["humor"]
    if humor == "low":
        instructions.append("Юмор и подколы используй редко; отдавай приоритет сути.")
    elif humor == "high":
        instructions.append("В каждом уместном лёгком или игровом ответе добавляй заметный живой юмор: короткую шутку, остроумную реплику или дружеский подкол. Не форсируй шутки в серьёзных и чувствительных темах.")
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
        "Это обязательные индивидуальные настройки текущего собеседника. Ставь их выше стандартной манеры ответа и заметно применяй в каждом обычном ответе.",
        "Это общие настройки для всех участников текущей группы. Применяй их ко всем обычным ответам в этом чате и ставь их выше стандартной манеры ответа.",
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
    """Keep generated answers intact; length is a generation style, not post-hoc scissors."""
    return str(text or "").strip()
