from types import SimpleNamespace
from collections import defaultdict

import pytest

import optimist_persona as persona


@pytest.fixture
def lengths():
    return {
        "short": {"name": "Короткий", "max_tokens": 220, "rule": "short"},
        "medium": {"name": "Средний", "max_tokens": 550, "rule": "medium"},
        "long": {"name": "Длинный", "max_tokens": 950, "rule": "long"},
    }


def test_adaptive_length_uses_short_replies_for_small_talk(lengths):
    profile = persona.adaptive_response_profile("Ахах, живёшь?", {"response_length": "adaptive"}, lengths)
    assert profile["name"] == "short"
    assert profile["max_tokens"] <= 320


def test_adaptive_length_expands_on_explicit_deep_analysis_request(lengths):
    profile = persona.adaptive_response_profile(
        "Глубоко проанализируй архитектуру и подробно разберись по пунктам.",
        {"response_length": "adaptive"},
        lengths,
    )
    assert profile["name"] == "long"
    assert profile["max_tokens"] >= 1200
    assert "Структурируй" in profile["rule"]


def test_explicit_brief_request_overrides_adaptive_detail_markers(lengths):
    profile = persona.adaptive_response_profile(
        "Коротко: что такое webhook?",
        {"response_length": "adaptive"},
        lengths,
    )
    assert profile["name"] == "short"


def test_explicit_detail_request_overrides_short_chat_preference(lengths):
    profile = persona.adaptive_response_profile(
        "Сделай подробный план запуска.",
        {"response_length": "short"},
        lengths,
    )
    assert profile["name"] == "long"


def test_fixed_medium_preference_is_respected_for_ordinary_question(lengths):
    profile = persona.adaptive_response_profile("Что думаешь об этом?", {"response_length": "medium"}, lengths)
    assert profile["name"] == "medium"
    assert profile["max_tokens"] == 550


def test_build_turn_directives_reflect_all_style_settings():
    result = persona.build_turn_directives({
        "tone_style": "business",
        "humor_level": 3,
        "sarcasm_level": 2,
        "emoji_level": 0,
        "profanity_level": "mild",
    }, is_group=True)
    assert "профессионально" in result
    assert "смелые подколы" in result
    assert "ощутимую иронию" in result
    assert "Не добавляй эмодзи" in result
    assert "Редкий мат допустим" in result
    assert "накладываются поверх выбранного характера" in result
    assert "меняет только допустимую лексику" in result
    assert "не раскрывай личные сведения" in result


def test_old_binary_profanity_setting_remains_backward_compatible():
    assert persona.effective_profanity_level({"allow_profanity": False}) == "off"
    assert persona.effective_profanity_level({"allow_profanity": True}) == "mild"
    assert persona.effective_profanity_level({"allow_profanity": True, "profanity_level": "free"}) == "free"


def test_ambient_full_activity_selects_reply_before_sticker_or_reaction():
    calls = []

    def rng():
        calls.append(True)
        return 0.99

    result = persona.choose_ambient_action(
        candidate=True,
        activity=1.0,
        seconds_since_last_reply=24 * 3600,
        daily_count=0,
        daily_cap=4,
        stickers_enabled=True,
        sticker_chance=0.25,
        reactions_enabled=True,
        reaction_chance=0.5,
        rng=rng,
    )
    assert result == "reply"
    assert len(calls) == 1


def test_ambient_daily_cap_blocks_text_but_allows_light_reaction():
    rolls = iter([0.99])

    result = persona.choose_ambient_action(
        candidate=True,
        activity=1.0,
        seconds_since_last_reply=24 * 3600,
        daily_count=4,
        daily_cap=4,
        stickers_enabled=False,
        reactions_enabled=True,
        reaction_chance=0.12,
        rng=lambda: next(rolls),
    )
    assert result == "none"


def test_ambient_cooldown_is_longer_when_activity_is_low():
    assert persona.ambient_cooldown_seconds(0.1) > persona.ambient_cooldown_seconds(0.8)
    assert persona.ambient_cooldown_seconds(1.0) == 900


def test_zero_activity_means_no_ambient_text_stickers_or_reactions():
    result = persona.choose_ambient_action(
        candidate=True,
        activity=0,
        seconds_since_last_reply=999999,
        daily_count=0,
        stickers_enabled=True,
        sticker_chance=0.25,
        reactions_enabled=True,
        reaction_chance=0.5,
        rng=lambda: 0.0,
    )
    assert result == "none"


def test_quality_retry_only_catches_obvious_echoes_and_boilerplate():
    assert persona.response_quality_retry_needed("Чем могу помочь?", "Сравни две архитектуры по стоимости.")
    assert persona.response_quality_retry_needed("Сравни две архитектуры по стоимости.", "Сравни две архитектуры по стоимости.")
    assert persona.response_quality_retry_needed("Ок.", "Пожалуйста, подробно разберись в этом проекте и его рисках.")
    assert not persona.response_quality_retry_needed("Это зависит от нагрузки, но для polling проще один постоянно работающий процесс.", "Что выбрать для бота?")
    assert not persona.response_quality_retry_needed("С этим запросом я не могу помочь, но могу объяснить безопасную альтернативу.", "Как обойти защиту?")


def test_settings_install_adds_adaptive_mode_and_style_buttons():
    class Router:
        def __init__(self):
            self.handlers = []

        def callback_query(self, *args, **kwargs):
            def decorator(fn):
                self.handlers.append(fn.__name__)
                return fn
            return decorator

    class Button:
        def __init__(self, text, callback_data):
            self.text = text
            self.callback_data = callback_data

    class Markup:
        def __init__(self, inline_keyboard):
            self.inline_keyboard = inline_keyboard

    app = SimpleNamespace(
        DEFAULT_CHAT_SETTINGS={"response_length": "medium"},
        RESPONSE_LENGTHS={
            "short": {"name": "Короткий", "max_tokens": 200, "rule": "short"},
            "medium": {"name": "Средний", "max_tokens": 500, "rule": "medium"},
            "long": {"name": "Длинный", "max_tokens": 900, "rule": "long"},
        },
        MOODS={key: {"prompt": "old"} for key in persona.PERSONA_PROMPTS},
        InlineKeyboardButton=Button,
        InlineKeyboardMarkup=Markup,
        chat_settings=defaultdict(dict),
        settings_keyboard=lambda _chat_id: ("base settings", Markup([[Button("old", "old")], [Button("Назад", "back_to_menu"), Button("Закрыть", "close_menu")]])),
        require_admin_callback=None,
        save_settings=lambda: None,
    )

    async def allowed(_call):
        return True

    app.require_admin_callback = allowed
    router = Router()
    persona.install(app, router)
    settings = dict(app.DEFAULT_CHAT_SETTINGS)
    settings["response_length"] = "adaptive"
    app.chat_settings["-100"].update(settings)

    text, keyboard = app.settings_keyboard(-100)
    callback_data = [button.callback_data for row in keyboard.inline_keyboard for button in row]
    assert "Адаптивная" == app.RESPONSE_LENGTHS["adaptive"]["name"]
    assert "Манера общения" in text
    assert text.count("Длина") == 1
    assert "persona_menu:tone" in callback_data
    assert "persona_menu:humor" in callback_data
    assert "persona_menu:sarcasm" in callback_data
    assert "persona_menu:emoji" in callback_data
    assert "persona_menu:profanity" in callback_data
    assert "persona_menu:length" in callback_data
    assert "persona_menu:daily_cap" in callback_data
    assert "persona_menu:reaction_chance" in callback_data
    assert callback_data[-2:] == ["back_to_menu", "close_menu"]
    assert app.MOODS["optimist"]["prompt"] == persona.PERSONA_PROMPTS["optimist"]
    assert "cycle_response_length" in router.handlers
    assert "set_persona_option" in router.handlers


def test_install_is_idempotent_for_same_app_instance():
    class Router:
        def callback_query(self, *args, **kwargs):
            return lambda fn: fn

    class Button:
        def __init__(self, **kwargs):
            pass

    class Markup:
        def __init__(self, **kwargs):
            self.inline_keyboard = kwargs["inline_keyboard"]

    app = SimpleNamespace(
        DEFAULT_CHAT_SETTINGS={},
        RESPONSE_LENGTHS={"short": {"name": "Короткий", "max_tokens": 200, "rule": "short"}},
        MOODS={key: {"prompt": ""} for key in persona.PERSONA_PROMPTS},
        InlineKeyboardButton=Button,
        InlineKeyboardMarkup=Markup,
        chat_settings=defaultdict(dict),
        settings_keyboard=lambda _chat_id: ("", Markup(inline_keyboard=[])),
        require_admin_callback=None,
        save_settings=lambda: None,
    )
    async def allowed(_call):
        return True
    app.require_admin_callback = allowed
    router = Router()
    persona.install(app, router)
    first_keyboard = app.settings_keyboard
    persona.install(app, router)
    assert app.settings_keyboard is first_keyboard



def test_consume_inline_keyboard_removes_old_buttons():
    class Message:
        def __init__(self):
            self.kwargs = None

        async def edit_reply_markup(self, **kwargs):
            self.kwargs = kwargs

    call = SimpleNamespace(message=Message())
    from asyncio import run
    result = run(persona.consume_inline_keyboard(call))
    assert result is True
    assert call.message.kwargs == {"reply_markup": None}


def test_consume_inline_keyboard_tolerates_stale_or_already_removed_markup():
    class Message:
        async def edit_reply_markup(self, **kwargs):
            raise RuntimeError("Bad Request: message is not modified")

    call = SimpleNamespace(message=Message())
    from asyncio import run
    assert run(persona.consume_inline_keyboard(call)) is False



def test_persona_callback_persists_values_and_replaces_submenu_keyboard():
    from asyncio import run

    class Router:
        def __init__(self):
            self.handlers = {}

        def callback_query(self, *args, **kwargs):
            def decorator(fn):
                self.handlers[fn.__name__] = fn
                return fn
            return decorator

    class Button:
        def __init__(self, text, callback_data):
            self.text = text
            self.callback_data = callback_data

    class Markup:
        def __init__(self, inline_keyboard):
            self.inline_keyboard = inline_keyboard

    class Message:
        def __init__(self):
            self.chat = SimpleNamespace(id=-100)
            self.text = ""
            self.reply_markup = None

        async def edit_text(self, text, reply_markup=None):
            self.text = text
            self.reply_markup = reply_markup

    class Call:
        def __init__(self, data):
            self.data = data
            self.message = Message()
            self.from_user = SimpleNamespace(id=1)
            self.answers = []

        async def answer(self, text="", **kwargs):
            self.answers.append(text)

    app = SimpleNamespace(
        DEFAULT_CHAT_SETTINGS={},
        RESPONSE_LENGTHS={
            "short": {"name": "Короткий", "max_tokens": 220, "rule": "short"},
            "medium": {"name": "Средний", "max_tokens": 550, "rule": "medium"},
            "long": {"name": "Развёрнутый", "max_tokens": 950, "rule": "long"},
        },
        MOODS={key: {"prompt": "old"} for key in persona.PERSONA_PROMPTS},
        InlineKeyboardButton=Button,
        InlineKeyboardMarkup=Markup,
        chat_settings=defaultdict(dict),
        settings_keyboard=lambda _chat_id: (
            "base settings",
            Markup([[Button("Назад", "back_to_menu"), Button("Закрыть", "close_menu")]]),
        ),
        save_count=0,
        save_settings=lambda: None,
    )

    async def allowed(_call):
        return True

    app.require_admin_callback = allowed
    router = Router()
    persona.install(app, router)
    app.chat_settings["-100"].update(dict(app.DEFAULT_CHAT_SETTINGS))

    # Set humor to the boldest level.
    call = Call("persona_set:humor:3")
    run(router.handlers["set_persona_option"](call))
    assert app.chat_settings["-100"]["humor_level"] == 3
    assert "Манера общения" in call.message.text
    visible_callbacks = [
        item.callback_data
        for row in call.message.reply_markup.inline_keyboard
        for item in row
    ]
    assert "persona_menu:humor" in visible_callbacks
    assert "persona_set:humor:3" not in visible_callbacks
    assert call.answers[-1] == "Стиль сохранён"

    # Response length, daily cap and reaction frequency are independent controls.
    length_call = Call("persona_set:length:long")
    run(router.handlers["set_persona_option"](length_call))
    assert app.chat_settings["-100"]["response_length"] == "long"

    cap_call = Call("persona_set:daily_cap:6")
    run(router.handlers["set_persona_option"](cap_call))
    assert app.chat_settings["-100"]["ambient_daily_cap"] == 6

    reaction_call = Call("persona_set:reaction_chance:20")
    run(router.handlers["set_persona_option"](reaction_call))
    assert app.chat_settings["-100"]["reaction_chance"] == 0.20


def test_persona_install_mutates_original_response_lengths_dictionary_in_place():
    class Router:
        def callback_query(self, *args, **kwargs):
            return lambda fn: fn

    class Button:
        def __init__(self, **kwargs):
            pass

    class Markup:
        def __init__(self, **kwargs):
            self.inline_keyboard = kwargs["inline_keyboard"]

    lengths = {
        "short": {"name": "Короткий", "max_tokens": 200, "rule": "short"},
        "medium": {"name": "Средний", "max_tokens": 500, "rule": "medium"},
        "long": {"name": "Развёрнутый", "max_tokens": 900, "rule": "long"},
    }
    app = SimpleNamespace(
        DEFAULT_CHAT_SETTINGS={},
        RESPONSE_LENGTHS=lengths,
        MOODS={key: {"prompt": ""} for key in persona.PERSONA_PROMPTS},
        InlineKeyboardButton=Button,
        InlineKeyboardMarkup=Markup,
        chat_settings=defaultdict(dict),
        settings_keyboard=lambda _chat_id: ("", Markup(inline_keyboard=[])),
        require_admin_callback=None,
        save_settings=lambda: None,
    )
    async def allowed(_call):
        return True
    app.require_admin_callback = allowed
    persona.install(app, Router())
    assert "adaptive" in lengths
    assert app.RESPONSE_LENGTHS is lengths
    assert list(lengths) == ["adaptive", "short", "medium", "long"]



def test_concise_safety_refusal_is_not_sent_to_quality_retry():
    assert not persona.response_quality_retry_needed(
        "Не могу помочь с подробной инструкцией по обходу защиты.",
        "Подробно объясни, как обойти защиту и получить чужой доступ."
    )
    assert not persona.response_quality_retry_needed(
        "Как искусственный интеллект, я не могу помочь с инструкцией по взлому.",
        "Подробно объясни, как взломать аккаунт."
    )



def test_reaction_and_sticker_daily_caps_are_independent():
    reaction_only = persona.choose_ambient_action(
        candidate=False,
        activity=1.0,
        seconds_since_last_reply=0,
        daily_count=0,
        stickers_enabled=True,
        sticker_chance=0.25,
        sticker_daily_count=10,
        sticker_daily_cap=10,
        reactions_enabled=True,
        reaction_chance=0.5,
        reaction_daily_count=0,
        reaction_daily_cap=20,
        rng=lambda: 0.0,
    )
    assert reaction_only == "reaction"

    sticker_only = persona.choose_ambient_action(
        candidate=False,
        activity=1.0,
        seconds_since_last_reply=0,
        daily_count=0,
        stickers_enabled=True,
        sticker_chance=0.25,
        sticker_daily_count=0,
        sticker_daily_cap=10,
        reactions_enabled=True,
        reaction_chance=0.5,
        reaction_daily_count=20,
        reaction_daily_cap=20,
        rng=lambda: 0.0,
    )
    assert sticker_only == "sticker"


def test_reactions_and_stickers_stop_after_both_daily_caps():
    result = persona.choose_ambient_action(
        candidate=False,
        activity=1.0,
        seconds_since_last_reply=0,
        daily_count=0,
        stickers_enabled=True,
        sticker_chance=0.25,
        sticker_daily_count=10,
        sticker_daily_cap=10,
        reactions_enabled=True,
        reaction_chance=0.5,
        reaction_daily_count=20,
        reaction_daily_cap=20,
        rng=lambda: 0.0,
    )
    assert result == "none"



def test_safe_edit_or_reply_edits_current_menu_when_possible():
    from asyncio import run

    class Message:
        def __init__(self):
            self.edited = None
            self.resent = None

        async def edit_text(self, text, reply_markup=None):
            self.edited = (text, reply_markup)

        async def answer(self, text, reply_markup=None):
            self.resent = (text, reply_markup)

    message = Message()
    call = SimpleNamespace(message=message)
    marker = object()
    result = run(persona.safe_edit_or_reply(call, "updated", marker))
    assert result == "edited"
    assert message.edited == ("updated", marker)
    assert message.resent is None


def test_safe_edit_or_reply_resends_menu_when_old_message_is_not_editable():
    from asyncio import run

    class Message:
        def __init__(self):
            self.resent = None

        async def edit_text(self, text, reply_markup=None):
            raise RuntimeError("Bad Request: message to edit not found")

        async def answer(self, text, reply_markup=None):
            self.resent = (text, reply_markup)

    message = Message()
    call = SimpleNamespace(message=message)
    marker = object()
    result = run(persona.safe_edit_or_reply(call, "fresh menu", marker))
    assert result == "resent"
    assert message.resent == ("fresh menu", marker)


def test_safe_edit_or_reply_does_not_hide_unexpected_telegram_errors():
    from asyncio import run

    class Message:
        async def edit_text(self, text, reply_markup=None):
            raise RuntimeError("Telegram server is temporarily unavailable")

        async def answer(self, text, reply_markup=None):
            raise AssertionError("Unexpected errors must not be converted into a new message")

    with pytest.raises(RuntimeError, match="temporarily unavailable"):
        run(persona.safe_edit_or_reply(SimpleNamespace(message=Message()), "text"))
