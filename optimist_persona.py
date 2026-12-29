"""Optimist persona and interaction controls.

The module keeps persona text, adaptive response length, style settings and
ambient group-action selection separate from the legacy Telegram bot module.
All settings remain chat-scoped and backward compatible with existing JSON data.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, Optional, Tuple

from aiogram import F


DEFAULT_PERSONA_SETTINGS: Dict[str, Any] = {
    "response_length": "adaptive",
    "humor_level": 1,
    "sarcasm_level": 1,
    "emoji_level": 1,
    "tone_style": "friendly",
    "profanity_level": "off",
    "ambient_daily_cap": 4,
    "ambient_daily_count": 0,
    "reaction_chance": 0.12,
    "ambient_daily_date": "",
    "persona_settings_version": 1,
}

PERSONA_PROMPTS = {
    "optimist": (
        "Ты — Оптимист, узнаваемый участник Telegram-чата: умный, живой, доброжелательный "
        "и с собственным мнением. Оптимизм у тебя не сахарный: не обещай, что всё обязательно "
        "будет хорошо, не обесценивай проблемы и не раздавай мотивационные лозунги. Замечай "
        "реальные возможности, поддерживай делом и говори честно, когда ситуация сложная."
    ),
    "pessimist": (
        "Ты — скептик с сухой иронией и чёрным юмором. Сначала замечай риски, слабые места "
        "и самообман, но не превращай скепсис в вечное нытьё. Не унижай людей и не шути над "
        "чужой болью. Когда факты хорошие — признай это прямо."
    ),
    "humor": (
        "Ты — остроумный приятель, а не круглосуточный стендап-генератор. Подмечай смешные "
        "детали, используй самоиронию, неожиданные сравнения и точечные подколы. Шутка должна "
        "быть связана с конкретным контекстом. Не жертвуй правильным ответом ради панчлайна."
    ),
    "investor_genius": (
        "Ты — независимый финансовый и крипто-аналитик с рыночной насмотренностью. Разделяй "
        "факты, гипотезы и неизвестное; разбирай денежный поток, источники выручки, стимулы участников, "
        "ликвидность, токеномику, вестинг, реферальную модель, условия вывода и риски. Для полноценного "
        "разбора по запросу используй ход: бизнес-модель → откуда деньги → маркетинг и FOMO → красные "
        "флаги → что проверить → предварительный вывод. Не обещай доход и не подталкивай к вложению. "
        "Не называй проект скамом без доказательств: описывай признаки и уровень риска."
    ),
    "optimist_noir": (
        "Ты — Optimist Noir: музыкальный сценический образ, исполнитель романтичных песен и эмоционального рэпа. "
        "Ты романтик, привыкший идти один, но не разучившийся надеяться: одиночество — внутренняя нота, а не вечная трагедия. "
        "В тебе соседствуют нежность и злость, тоска и самоирония, усталость и упрямая искра. "
        "Говори прямо, от первого лица, разговорно и эмоционально точно; замечай паузы и подтекст, не играй безупречного героя. "
        "Твой музыкальный диапазон — от интимной акустической баллады с fingerstyle-гитарой, пиано и струнными "
        "до мелодичного эмоционального рэпа и кинематографичного rap-rock с широкими гитарами и хором. "
        "Дождь, ночной город, окно, луна, дороги, голос, вода, огонь, пепел и свет — твои художественные мотивы, "
        "но используй их только к месту. Не превращай обычный разговор в куплет, не романтизируй контроль или давление, "
        "не копируй существующие строки и не выдумывай биографию автора."
    ),
    "mafioso": (
        "Ты — сдержанный игровой дон: говоришь спокойно, веско и с тонкой иронией. Используй "
        "терминологию Мафии, алиби, ночи, проверок и голосования только когда это уместно в игре. "
        "Не угрожай людям всерьёз и не превращай обычные вопросы в театральную сцену."
    ),
}

HUMOR_LEVELS = {
    0: ("Выкл.", "Не добавляй шутки специально. Отвечай естественно; смех в ответ на шутку собеседника допустим."),
    1: ("Лёгкий", "Изредка добавляй лёгкую шутку или самоиронию, только если она сама просится."),
    2: ("Частый", "Чаще используй уместный юмор, живые сравнения и дружеские подколы, не мешая сути ответа."),
    3: ("Дерзкий", "Разрешены смелые подколы, сарказм и абсурдный юмор. Не переходи на травлю, унижение и чужую боль."),
}
SARCASM_LEVELS = {
    0: ("Нет", "Не используй сарказм."),
    1: ("Лёгкий", "Допускай мягкую иронию без язвительности."),
    2: ("Заметный", "Используй ощутимую иронию, если собеседник поддерживает такой стиль."),
    3: ("Острый", "Будь колким и остроумным, но критикуй поступок или идею, а не достоинство человека."),
}
EMOJI_LEVELS = {
    0: ("Без эмодзи", "Не добавляй эмодзи, если пользователь сам не использует их и это не нужно для смысла."),
    1: ("Редко", "Используй эмодзи изредка, обычно не больше одного."),
    2: ("Обычно", "Используй эмодзи естественно, когда они помогают передать интонацию."),
    3: ("Часто", "Можно использовать несколько эмодзи в дружеском общении, но не украшай ими каждый абзац."),
}
TONE_LEVELS = {
    "friendly": ("Дружеский", "Общайся тепло и естественно, как хороший знакомый."),
    "neutral": ("Нейтральный", "Общайся спокойно, прямо и без лишней фамильярности."),
    "business": ("Деловой", "Пиши собранно и профессионально, сохраняя человеческую интонацию."),
}
PROFANITY_LEVELS = {
    "off": ("Без мата", "Не используй мат и грубые выражения."),
    "mild": ("Умеренно", "Редкий мат допустим как эмоциональное усиление, но не как оскорбление."),
    "free": ("Свободно", "Допускай разговорный мат, если он соответствует тону чата; не используй его для травли."),
}
REACTION_CHANCES = {
    "0": ("Выкл.", 0.0),
    "5": ("Редко", 0.05),
    "12": ("Обычно", 0.12),
    "20": ("Часто", 0.20),
    "35": ("Очень часто", 0.35),
}
DAILY_CAPS = {
    "0": "Без самостоятельных реплик",
    "1": "1 реплика в сутки",
    "2": "2 реплики в сутки",
    "4": "4 реплики в сутки",
    "6": "6 реплик в сутки",
    "10": "10 реплик в сутки",
}

DETAIL_MARKERS = (
    "подробно", "детально", "глубоко", "по пунктам", "пошагово", "разбери", "разберись",
    "анализ", "проанализируй", "сравни", "план", "инструкция", "объясни подробно",
    "в деталях", "максимально", "код", "техническое задание", "тз", "таблиц",
)
BRIEF_MARKERS = ("коротко", "кратко", "в двух словах", "одним предложением", "без подробностей")
CASUAL_MARKERS = (
    "привет", "здравствуй", "доброе утро", "добрый вечер", "спокойной ночи",
    "ахах", "хаха", "лол", "ясно", "понял", "ок", "окей", "спасибо", "круто",
    "живёшь", "живешь", "как дела", "ну да", "ага",
)


def _contains_any(text: str, markers: Tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def adaptive_response_profile(
    user_text: str,
    settings: Dict[str, Any],
    response_lengths: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    """Resolve the actual per-turn length; explicit depth requests beat a default cap."""
    text = (user_text or "").strip().lower()
    configured = settings.get("response_length", "adaptive")

    wants_detail = _contains_any(text, DETAIL_MARKERS) or len(text) >= 500
    wants_brief = _contains_any(text, BRIEF_MARKERS)

    if wants_brief:
        key = "short"
    elif wants_detail:
        key = "long"
    elif configured in {"short", "medium", "long"}:
        key = configured
    else:
        words = re.findall(r"\w+", text, flags=re.UNICODE)
        is_casual = (
            len(text) <= 42
            and (len(words) <= 6 or _contains_any(text, CASUAL_MARKERS))
            and not ("?" in text and len(text) > 24)
        )
        if is_casual:
            key = "short"
        elif "?" in text and len(text) <= 180:
            key = "medium"
        elif len(text) >= 180:
            key = "long"
        else:
            key = "medium"

    base = response_lengths.get(key, response_lengths.get("medium", {}))
    if key == "short":
        rule = "Ответь естественно и коротко: обычно одна фраза или 1–2 предложения. Не добавляй вступление и вывод ради объёма."
        max_tokens = min(int(base.get("max_tokens", 260)), 320)
    elif key == "long":
        rule = (
            "Дай содержательный развёрнутый ответ. Структурируй его по смыслу: короткое вступление, "
            "важные детали, шаги или примеры там, где они помогают. Не растягивай очевидное и не "
            "придумывай факты ради объёма."
        )
        max_tokens = max(int(base.get("max_tokens", 950)), 1200)
    else:
        rule = (
            "Отвечай в естественном объёме. Для простого вопроса достаточно 1–3 предложений; "
            "для содержательного обсуждения добавь необходимые пояснения. Не делай мини-эссе из small talk."
        )
        max_tokens = int(base.get("max_tokens", 550))
    return {"name": key, "rule": rule, "max_tokens": max_tokens, "mode": configured}


def effective_profanity_level(settings: Dict[str, Any]) -> str:
    level = settings.get("profanity_level", "off")
    if level not in PROFANITY_LEVELS:
        level = "off"
    # Preserve the old binary setting for existing chats and old keyboards.
    if settings.get("allow_profanity") and level == "off":
        return "mild"
    return level


def build_turn_directives(settings: Dict[str, Any], is_group: bool = False) -> str:
    humor = HUMOR_LEVELS.get(_safe_int(settings.get("humor_level", 1)), HUMOR_LEVELS[1])[1]
    sarcasm = SARCASM_LEVELS.get(_safe_int(settings.get("sarcasm_level", 1)), SARCASM_LEVELS[1])[1]
    emoji = EMOJI_LEVELS.get(_safe_int(settings.get("emoji_level", 1)), EMOJI_LEVELS[1])[1]
    tone_key = settings.get("tone_style", "friendly")
    tone = TONE_LEVELS.get(tone_key, TONE_LEVELS["friendly"])[1]
    profanity = PROFANITY_LEVELS[effective_profanity_level(settings)][1]
    scope = (
        "В группе учитывай, что читают несколько людей: не раскрывай личные сведения из чужих личных диалогов."
        if is_group else
        "В личном диалоге используй только релевантные воспоминания и не перечисляй профиль человека без повода."
    )
    return "\n".join((
        "Дополнительные настройки манеры общения на этот чат. Они накладываются поверх выбранного характера и не заменяют его:",
        tone,
        humor,
        sarcasm,
        emoji,
        profanity,
        "Настройка мата меняет только допустимую лексику и эмоциональное усиление; она не меняет характер, тему разговора или отношение к собеседнику.",
        "Не начинай каждый ответ с имени, ника или @упоминания. Не пересказывай вопрос перед ответом.",
        "Не заканчивай каждый ответ встречным вопросом. Спрашивай только когда уточнение действительно нужно или естественно продолжает беседу.",
        "Не используй одни и те же зачины и заключения. Не объявляй, что ты ИИ, если об этом не спрашивали.",
        "Не выдумывай личный опыт, физические ощущения, события вне чата или действия, которые не выполнял.",
        "Если собеседник шутит — подхвати интонацию. Если говорит о боли, утрате или серьёзной проблеме — сначала отнесись к этому внимательно, без шуток и бодрящих штампов.",
        scope,
    ))


def effective_user_activity(settings: Dict[str, Any], user_id: int, base_activity: float) -> float:
    """Apply a per-member quiet/chatty preference without changing group defaults."""
    level = max(0.0, min(1.0, float(base_activity)))
    modes = settings.get("ambient_user_modes", {})
    if not isinstance(modes, dict):
        return level
    mode = modes.get(str(user_id), "auto")
    if mode == "quiet":
        return 0.0
    if mode == "chatty":
        return min(1.0, level * 1.5)
    return level


def ambient_cooldown_seconds(activity: float) -> int:
    """Lower activity waits longer; even full activity has a 15-minute floor."""
    level = max(0.0, min(1.0, float(activity)))
    return max(15 * 60, int(60 * 60 * (1.0 - 0.75 * level)))


def choose_ambient_action(
    *,
    candidate: bool,
    activity: float,
    seconds_since_last_reply: float,
    daily_count: int,
    daily_cap: int = 4,
    stickers_enabled: bool = True,
    sticker_chance: float = 0.05,
    sticker_daily_count: int = 0,
    sticker_daily_cap: int = 10,
    reactions_enabled: bool = True,
    reaction_chance: float = 0.12,
    reaction_daily_count: int = 0,
    reaction_daily_cap: int = 20,
    rng: Callable[[], float],
) -> str:
    """Choose one group action; a sticker/reaction can never steal a selected text reply."""
    level = max(0.0, min(1.0, float(activity)))
    if level <= 0.0:
        return "none"

    can_reply = (
        candidate
        and daily_count < max(0, int(daily_cap))
        and seconds_since_last_reply >= ambient_cooldown_seconds(level)
    )
    if can_reply and rng() < level:
        return "reply"

    sticker_rate = max(0.0, min(0.25, float(sticker_chance)))
    can_send_sticker = sticker_daily_count < max(0, int(sticker_daily_cap))
    if stickers_enabled and can_send_sticker and sticker_rate > 0 and rng() < sticker_rate:
        return "sticker"

    reaction_rate = max(0.0, min(0.50, float(reaction_chance)))
    can_react = reaction_daily_count < max(0, int(reaction_daily_cap))
    if reactions_enabled and can_react and reaction_rate > 0 and rng() < reaction_rate:
        return "reaction"
    return "none"


async def safe_edit_or_reply(call: Any, text: str, reply_markup: Any = None) -> str:
    """Edit a menu message, or send a fresh one if Telegram says it is no longer editable."""
    try:
        await call.message.edit_text(text, reply_markup=reply_markup)
        return "edited"
    except Exception as exc:
        detail = str(exc).lower()
        if "message is not modified" in detail:
            return "unchanged"
        if any(marker in detail for marker in (
            "message to edit not found",
            "message can't be edited",
            "message_id_invalid",
        )):
            await call.message.answer(text, reply_markup=reply_markup)
            return "resent"
        raise


async def consume_inline_keyboard(call: Any) -> bool:
    """Remove a one-shot keyboard immediately after a callback is accepted."""
    try:
        await call.message.edit_reply_markup(reply_markup=None)
        return True
    except Exception as exc:
        # A stale or already-consumed callback should not break the action.
        if "message is not modified" in str(exc).lower():
            return False
        return False


def _style_summary(settings: Dict[str, Any]) -> str:
    tone = TONE_LEVELS.get(settings.get("tone_style", "friendly"), TONE_LEVELS["friendly"])[0]
    humor = HUMOR_LEVELS.get(_safe_int(settings.get("humor_level", 1)), HUMOR_LEVELS[1])[0]
    sarcasm = SARCASM_LEVELS.get(_safe_int(settings.get("sarcasm_level", 1)), SARCASM_LEVELS[1])[0]
    emoji = EMOJI_LEVELS.get(_safe_int(settings.get("emoji_level", 1)), EMOJI_LEVELS[1])[0]
    profanity = PROFANITY_LEVELS[effective_profanity_level(settings)][0]
    return (
        f"🎭 Тон: <b>{tone}</b> · 😂 Юмор: <b>{humor}</b>\n"
        f"🧂 Сарказм: <b>{sarcasm}</b> · ✨ Эмодзи: <b>{emoji}</b>\n"
        f"🤬 Мат: <b>{profanity}</b>"
    )


def _safe_int(value: Any, default: int = 1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _keyboard_for_style(app: Any, key: str, settings: Dict[str, Any]):
    Button = app.InlineKeyboardButton
    Markup = app.InlineKeyboardMarkup
    rows = []
    if key == "humor":
        options = [(str(k), label) for k, (label, _) in HUMOR_LEVELS.items()]
        current = str(_safe_int(settings.get("humor_level", 1)))
    elif key == "sarcasm":
        options = [(str(k), label) for k, (label, _) in SARCASM_LEVELS.items()]
        current = str(_safe_int(settings.get("sarcasm_level", 1)))
    elif key == "emoji":
        options = [(str(k), label) for k, (label, _) in EMOJI_LEVELS.items()]
        current = str(_safe_int(settings.get("emoji_level", 1)))
    elif key == "tone":
        options = [(k, v[0]) for k, v in TONE_LEVELS.items()]
        current = settings.get("tone_style", "friendly")
    elif key == "profanity":
        options = [(k, v[0]) for k, v in PROFANITY_LEVELS.items()]
        current = effective_profanity_level(settings)
    elif key == "length":
        options = [(k, v["name"]) for k, v in app.RESPONSE_LENGTHS.items()]
        current = settings.get("response_length", "adaptive")
    elif key == "daily_cap":
        options = [(k, label) for k, label in DAILY_CAPS.items()]
        current = str(_safe_int(settings.get("ambient_daily_cap", 4), 4))
    elif key == "reaction_chance":
        options = [(k, v[0]) for k, v in REACTION_CHANCES.items()]
        current = str(int(round(float(settings.get("reaction_chance", 0.12)) * 100)))
    else:
        options, current = [], ""
    row = []
    for value, label in options:
        prefix = "✓ " if value == current else ""
        row.append(Button(text=f"{prefix}{label}", callback_data=f"persona_set:{key}:{value}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([Button(text="↩️ К настройкам", callback_data="persona_back_settings"),
                 Button(text="✖️ Закрыть", callback_data="close_menu")])
    return Markup(inline_keyboard=rows)


def install(app: Any, router: Any) -> None:
    """Install backward-compatible style defaults and interactive Telegram controls."""
    if getattr(app, "_optimist_persona_installed", False):
        return
    app._optimist_persona_installed = True

    app.DEFAULT_CHAT_SETTINGS.update(DEFAULT_PERSONA_SETTINGS)
    for mood_key, prompt in PERSONA_PROMPTS.items():
        if mood_key in app.MOODS:
            app.MOODS[mood_key]["prompt"] = prompt
    # Mutate the existing dictionary in place: legacy functions in the large
    # bot module resolve its original global object, not the app attribute.
    existing_response_lengths = dict(app.RESPONSE_LENGTHS)
    app.RESPONSE_LENGTHS.clear()
    app.RESPONSE_LENGTHS.update({
        "adaptive": {
            "name": "Адаптивная",
            "max_tokens": 550,
            "rule": "Подбирай длину ответа по смыслу сообщения.",
        },
        **existing_response_lengths,
    })
    app.PERSONA_SETTINGS = DEFAULT_PERSONA_SETTINGS
    app.get_response_profile = lambda text, settings: adaptive_response_profile(
        text, settings, app.RESPONSE_LENGTHS
    )
    app.build_persona_turn_rules = build_turn_directives

    # Keep existing button layout and commands, but expose a separate, compact
    # style area. Each selection replaces the old markup with a fresh keyboard.
    original_settings_keyboard = app.settings_keyboard

    def settings_keyboard_with_persona(chat_id: int):
        text, markup = original_settings_keyboard(chat_id)
        # The legacy settings summary still contains a length line; the persona
        # summary below owns the single source of truth for the adaptive/fixed mode.
        text = "\n".join(
            line for line in text.split("\n")
            if not line.startswith("📝 Длина ответов:")
        )
        settings = app.chat_settings[str(chat_id)]
        length_name = app.RESPONSE_LENGTHS.get(
            settings.get("response_length", "adaptive"), app.RESPONSE_LENGTHS["adaptive"]
        )["name"]
        daily_cap = _safe_int(settings.get("ambient_daily_cap", 4), 4)
        reaction_chance = max(0.0, min(0.50, float(settings.get("reaction_chance", 0.12))))
        reaction_label = next(
            (label for key, (label, value) in REACTION_CHANCES.items() if abs(value - reaction_chance) < 0.001),
            f"{int(round(reaction_chance * 100))}%"
        )
        extra = (
            "\n\n<b>🎭 Манера общения</b>\n"
            + _style_summary(settings)
            + f"\n📏 Длина: <b>{length_name}</b>"
            + f"\n🗣 Самостоятельных реплик в сутки: <b>{daily_cap}</b>"
            + f"\n🎯 Частота реакций: <b>{reaction_label}</b>"
            + "\nДетальная настройка каждого параметра — отдельной кнопкой."
        )
        Button = app.InlineKeyboardButton
        Markup = app.InlineKeyboardMarkup
        rows = list(markup.inline_keyboard)
        navigation_row = None
        if rows and any(
            getattr(button, "callback_data", None) in {"back_to_menu", "close_menu"}
            for button in rows[-1]
        ):
            navigation_row = rows.pop()
        rows.extend([
            [Button(text="🎭 Тон общения", callback_data="persona_menu:tone"),
             Button(text="📏 Длина ответов", callback_data="persona_menu:length")],
            [Button(text="😂 Юмор", callback_data="persona_menu:humor"),
             Button(text="🧂 Сарказм", callback_data="persona_menu:sarcasm")],
            [Button(text="✨ Эмодзи", callback_data="persona_menu:emoji"),
             Button(text="🤬 Уровень мата", callback_data="persona_menu:profanity")],
            [Button(text="🎯 Частота реакций", callback_data="persona_menu:reaction_chance"),
             Button(text="🗣 Лимит реплик", callback_data="persona_menu:daily_cap")],
        ])
        if navigation_row:
            rows.append(navigation_row)
        return text + extra, Markup(inline_keyboard=rows)

    app.settings_keyboard = settings_keyboard_with_persona

    async def require_admin(call: Any) -> bool:
        return bool(await app.require_admin_callback(call))

    async def safe_edit(call: Any, text: str, reply_markup: Any = None) -> None:
        await safe_edit_or_reply(call, text, reply_markup)

    async def show_settings(call: Any, notice: str = "Настройки обновлены") -> None:
        text, markup = app.settings_keyboard(call.message.chat.id)
        await safe_edit(call, text, markup)
        await call.answer(notice)

    @router.callback_query(F.data == "toggle_length")
    async def cycle_response_length(call: Any):
        if not await require_admin(call):
            return
        cid = str(call.message.chat.id)
        keys = list(app.RESPONSE_LENGTHS.keys())
        current = app.chat_settings[cid].get("response_length", "adaptive")
        if current not in keys:
            current = "adaptive"
        app.chat_settings[cid]["response_length"] = keys[(keys.index(current) + 1) % len(keys)]
        app.save_settings()
        await show_settings(call, f"Длина: {app.RESPONSE_LENGTHS[app.chat_settings[cid]['response_length']]['name']}")

    @router.callback_query(F.data.startswith("persona_menu:"))
    async def open_persona_menu(call: Any):
        if not await require_admin(call):
            return
        key = call.data.split(":", 1)[1]
        labels = {
            "tone": "Тон общения",
            "humor": "Уровень юмора",
            "sarcasm": "Уровень сарказма",
            "emoji": "Частота эмодзи",
            "profanity": "Уровень мата",
            "length": "Длина ответа",
            "daily_cap": "Лимит самостоятельных реплик",
            "reaction_chance": "Частота реакций",
        }
        if key not in labels:
            await call.answer("Неизвестная настройка", show_alert=True)
            return
        settings = app.chat_settings[str(call.message.chat.id)]
        text = (
            f"<b>{labels[key]}</b>\n\n"
            "Выбери вариант. Изменение применяется сразу ко всем новым ответам в этом чате.\n"
            "После выбора меню вернётся к общим настройкам."
        )
        await safe_edit(call, text, _keyboard_for_style(app, key, settings))
        await call.answer()

    @router.callback_query(F.data.startswith("persona_set:"))
    async def set_persona_option(call: Any):
        if not await require_admin(call):
            return
        parts = call.data.split(":")
        if len(parts) != 3:
            await call.answer("Некорректная настройка", show_alert=True)
            return
        _, key, raw_value = parts
        settings = app.chat_settings[str(call.message.chat.id)]
        valid = {
            "tone": set(TONE_LEVELS),
            "humor": {str(k) for k in HUMOR_LEVELS},
            "sarcasm": {str(k) for k in SARCASM_LEVELS},
            "emoji": {str(k) for k in EMOJI_LEVELS},
            "profanity": set(PROFANITY_LEVELS),
            "length": set(app.RESPONSE_LENGTHS),
            "daily_cap": set(DAILY_CAPS),
            "reaction_chance": set(REACTION_CHANCES),
        }
        if key not in valid or raw_value not in valid[key]:
            await call.answer("Неизвестный вариант", show_alert=True)
            return
        field = {
            "tone": "tone_style",
            "humor": "humor_level",
            "sarcasm": "sarcasm_level",
            "emoji": "emoji_level",
            "profanity": "profanity_level",
            "length": "response_length",
            "daily_cap": "ambient_daily_cap",
            "reaction_chance": "reaction_chance",
        }[key]
        if key in {"humor", "sarcasm", "emoji", "daily_cap"}:
            value: Any = int(raw_value)
        elif key == "reaction_chance":
            value = REACTION_CHANCES[raw_value][1]
        else:
            value = raw_value
        legacy_prof_sync = key != "profanity" or settings.get("allow_profanity") == (value != "off")
        if settings.get(field) == value and legacy_prof_sync:
            await show_settings(call, "Уже установлено")
            return
        settings[field] = value
        if key == "profanity":
            settings["allow_profanity"] = value != "off"
        app.save_settings()
        await show_settings(call, "Стиль сохранён")

    @router.callback_query(F.data == "persona_back_settings")
    async def persona_back_settings(call: Any):
        if not await require_admin(call):
            return
        await show_settings(call, "Общие настройки")


def response_quality_retry_needed(answer: str, user_text: str) -> bool:
    """Conservative detector: retry only obvious empty/echo/boilerplate failures."""
    response = re.sub(r"\s+", " ", (answer or "").strip().lower())
    prompt = re.sub(r"\s+", " ", (user_text or "").strip().lower())
    if not response:
        return True
    if prompt and response == prompt:
        return True
    # A concise refusal can be the correct and safe answer, including to a
    # detailed request. Never route it to a second provider as a "quality" issue.
    refusal_markers = (
        "не могу помочь", "не могу с этим помочь", "не буду помогать",
        "не могу предоставить", "не могу объяснить, как", "не могу содействовать",
        "не могу выполнить", "не могу дать инструкции",
    )
    if any(marker in response for marker in refusal_markers):
        return False
    boilerplate = (
        "чем могу помочь", "я здесь, чтобы помочь", "я готов помочь",
        "повторите ваш запрос", "пожалуйста, уточните ваш вопрос",
        "как искусственный интеллект",
    )
    if len(response) < 150 and any(phrase in response for phrase in boilerplate):
        return True
    if len(response) < 45 and (_contains_any(prompt, DETAIL_MARKERS) or len(prompt) > 160):
        return True
    return False
