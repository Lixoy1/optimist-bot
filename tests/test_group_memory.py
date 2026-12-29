import asyncio
from collections import defaultdict
from types import SimpleNamespace

import pytest

import optimist_group_memory as gm


class _Logger:
    def info(self, *args, **kwargs):
        pass

    def warning(self, *args, **kwargs):
        pass


def _fake_app(mood="optimist"):
    now = gm.time.time()
    settings = defaultdict(dict)
    settings["-100"] = {
        "mood": mood,
        "response_length": "medium",
        "allow_profanity": False,
        "assistant_memory": [
            {
                "text": "@Алекс По TikTok-проекту тут много красных флагов.",
                "user": "Optimist Bot",
                "is_bot": True,
                "reply_to_user": "Алекс",
                "mood_key": mood,
                "ts": now - 1,
            }
        ],
    }
    humans = [
        {"user": "Лена", "text": "Там обещают 3 процента в день", "ts": now - 3},
        {"user": "Алекс", "text": "Что думаешь про TikTok проект?", "ts": now - 2},
        {"user": "Алекс", "text": "Живешь", "ts": now},
    ]
    moods = {
        "optimist": {"prompt": "Ты — жизнерадостный оптимист. Поддерживаешь, вдохновляешь, отвечаешь живо. Не повторяй вопрос пользователя."},
        "pessimist": {"prompt": "Ты — саркастичный пессимист с чёрным юмором. Предупреждаешь о рисках, но не токсично. Не повторяй вопрос пользователя."},
        "humor": {"prompt": "Ты — стендап-комик. Отвечаешь шутками и мемами, но по делу. Не повторяй запрос."},
        "mafioso": {"prompt": "Ты — старый дон в стиле классической игры в Мафию."},
    }

    async def generic_fallback(*args, **kwargs):
        return "generic fallback"

    return SimpleNamespace(
        chat_settings=settings,
        MOODS=moods,
        RESPONSE_LENGTHS={"medium": {"rule": "Ответь одним компактным абзацем: 4-7 предложений.", "max_tokens": 550}},
        get_recent_messages=lambda chat_id, limit=100: humans[-limit:],
        clean_user_text_for_llm=lambda text: text.replace("Оптимист", "").strip(),
        ask_llm=generic_fallback,
        save_settings=lambda: None,
        BOT_USERNAME="optimist_bot",
        BOT_ID=999,
        GROQ_API_KEY="test-key",
        logger=_Logger(),
    )


def test_legacy_brain_uses_one_broad_context_mode():
    for text in ["Как дела", "Живешь", "Что там?", "Ну чего", "Стендап любишь", "Привет", "Почему?"]:
        assert gm.group_context_mode(text) == "legacy"


def test_may_prompt_contract_is_preserved_without_classifier_bureaucracy():
    app = _fake_app("optimist")
    prompt = gm._legacy_system_prompt(app, "optimist", "Алекс", "Лена: привет")
    assert app.MOODS["optimist"]["prompt"] in prompt
    assert "Ты общаешься в Telegram. Начинай ответ строго с @Алекс" in prompt
    assert "НЕ повторяй фразу пользователя" in prompt
    assert "Отвечай сразу по существу, учитывая контекст" in prompt
    assert "Контекст последних сообщений" in prompt
    assert "Режим контекста" not in prompt
    assert "reset" not in prompt
    assert "ambient" not in prompt
    assert "followup" not in prompt


def test_all_personality_temperatures_keep_logic_and_humor_headroom():
    assert 0.65 <= gm.MODE_TEMPERATURES["optimist"] <= 0.80
    assert gm.MODE_TEMPERATURES["pessimist"] >= gm.MODE_TEMPERATURES["optimist"]
    assert gm.MODE_TEMPERATURES["mafioso"] >= gm.MODE_TEMPERATURES["optimist"]
    assert gm.MODE_TEMPERATURES["humor"] > gm.MODE_TEMPERATURES["optimist"]
    assert gm.MODE_TEMPERATURES["humor"] <= 0.90


def test_context_contains_people_reply_edges_and_bot_turns():
    text = gm.build_group_context([
        {"user": "Лена", "text": "Этот проект обещает 3 процента в день", "ts": 1},
        {"user": "Алекс", "text": "Похоже на хайп", "reply_to_user": "Лена", "ts": 2},
        {"user": "Optimist Bot", "text": "Да, тут есть красные флаги", "is_bot": True, "reply_to_user": "Алекс", "mood_key": "optimist_noir", "ts": 3},
    ])
    assert "Лена: Этот проект" in text
    assert "Алекс → Лена" in text
    assert "Optimist Bot → Алекс [режим: optimist_noir; история, не образец стиля]" in text
    assert "красные флаги" in text


def test_gpt_oss_dialogue_payload_uses_supported_low_reasoning_contract():
    payload = gm._groq_payload("openai/gpt-oss-20b", "system", "user", 550, 0.72)
    assert payload["reasoning_effort"] == "low"
    assert payload["include_reasoning"] is False
    assert "reasoning_format" not in payload
    assert "top_p" not in payload
    assert payload["max_completion_tokens"] == 550


def test_gpt_oss_fallback_uses_supported_low_reasoning_contract():
    payload = gm._groq_payload("openai/gpt-oss-120b", "system", "user", 550, 0.72)
    assert payload["reasoning_effort"] == "low"
    assert payload["include_reasoning"] is False
    assert "reasoning_format" not in payload


def test_reasoning_payload_can_be_raised_for_analytical_work():
    payload = gm._groq_payload("openai/gpt-oss-120b", "system", "user", 550, 0.55, reasoning=True)
    assert payload["reasoning_effort"] == "medium"
    assert payload["include_reasoning"] is False


def test_old_style_short_phrase_gets_full_group_transcript(monkeypatch):
    app = _fake_app("optimist")
    captured = []

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False, on_delta=None, stop_event=None):
        captured.append((model, system_prompt, user_text, temperature, reasoning))
        return "@Алекс Ага, жив 😄 По TikTok-теме я всё ещё смотрю на эти 3% в день с прищуром."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Живешь", -100, "Алекс"))
    assert "TikTok" in result
    assert captured[0][0] == gm.LEGACY_DIALOGUE_MODEL
    system = captured[0][1]
    assert "Контекст последних сообщений" in system
    assert "Лена: Там обещают 3 процента в день" in system
    assert "Optimist Bot → Алекс" in system
    assert "Режим контекста" not in system


def test_adaptive_length_and_style_settings_reach_the_group_model(monkeypatch):
    app = _fake_app("optimist")
    profile_calls = []
    style_calls = []
    captured = {}

    def response_profile(user_text, settings):
        profile_calls.append((user_text, settings))
        return {"name": "long", "rule": "ADAPTIVE LONG RULE", "max_tokens": 1234}

    def turn_rules(settings, *, is_group=False):
        style_calls.append(is_group)
        return "STYLE RULES: dry humour; no emojis."

    app.get_response_profile = response_profile
    app.build_persona_turn_rules = turn_rules

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False, on_delta=None, stop_event=None):
        captured.update(system=system_prompt, max_tokens=max_tokens)
        return "@Алекс Принято."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(
        gm.legacy_get_llm_response(app, hotfixes, "Разбери подробно", -100, "Алекс")
    )

    assert result.endswith("Принято.")
    assert profile_calls and profile_calls[0][0] == "Разбери подробно"
    assert style_calls == [True]
    assert captured["max_tokens"] == 1234
    assert "ADAPTIVE LONG RULE" in captured["system"]
    assert "STYLE RULES: dry humour; no emojis." in captured["system"]


def test_investor_genius_requests_reasoning_in_v3_for_primary_and_fallback(monkeypatch):
    app = _fake_app("investor_genius")
    app._optimist_v3_runtime = object()
    app.MOODS["investor_genius"] = {
        "prompt": "Ты — аналитик финансовых схем. Разделяй факты и гипотезы."
    }
    calls = []

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False, on_delta=None, stop_event=None):
        calls.append((model, reasoning, system_prompt))
        if model == gm.LEGACY_DIALOGUE_MODEL:
            return None
        return "@Алекс Вижу механику выплат. Нужны данные о реальном источнике выручки."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(
        gm.legacy_get_llm_response(app, hotfixes, "Проверь эту схему", -100, "Алекс")
    )

    assert "механику выплат" in result
    assert [call[0] for call in calls] == [
        gm.LEGACY_DIALOGUE_MODEL,
        gm.GROUP_GROQ_FALLBACK_MODEL,
    ]
    assert all(call[1] is True for call in calls)
    assert "аналитик финансовых схем" in calls[0][2]


def test_clear_new_topic_keeps_history_available_but_current_message_is_separate(monkeypatch):
    app = _fake_app("optimist")
    captured = {}

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False, on_delta=None, stop_event=None):
        captured["system"] = system_prompt
        captured["user"] = user_text
        return "@Алекс Да, стендап люблю. Особенно когда панч приходит быстрее, чем уведомление о выводе."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Стендап любишь", -100, "Алекс"))
    assert "стендап" in result.lower()
    assert captured["user"] == "Стендап любишь"
    # The model still sees prior chat and decides semantic relevance itself.
    assert "TikTok" in captured["system"]


def test_humor_mode_is_hotter_and_has_contextual_standup_contract(monkeypatch):
    app = _fake_app("humor")
    captured = {}

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False, on_delta=None, stop_event=None):
        captured["model"] = model
        captured["system"] = system_prompt
        captured["temperature"] = temperature
        return "@Алекс Конечно. Мой стендап уже пережил два API и одну подписку Railway — публика пока держится."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Анекдот", -100, "Алекс"))
    assert result.startswith("@Алекс")
    assert captured["model"] == gm.LEGACY_DIALOGUE_MODEL
    assert captured["temperature"] == gm.MODE_TEMPERATURES["humor"]
    assert captured["temperature"] > gm.MODE_TEMPERATURES["optimist"]
    assert "подкол" in captured["system"]
    assert "Не объясняй шутку" in captured["system"]


def test_each_non_investor_mode_uses_legacy_dialogue_model_first(monkeypatch):
    for mood in ["optimist", "pessimist", "humor", "mafioso"]:
        app = _fake_app(mood)
        calls = []

        async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False, on_delta=None, stop_event=None):
            calls.append((model, temperature, system_prompt))
            return f"@Алекс {mood} ответ"

        monkeypatch.setattr(gm, "groq_chat", fake_groq)
        hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")
        result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Проверка", -100, "Алекс"))
        assert result.startswith("@Алекс")
        assert calls[0][0] == gm.LEGACY_DIALOGUE_MODEL
        assert calls[0][1] == gm.MODE_TEMPERATURES[mood]
        assert app.MOODS[mood]["prompt"] in calls[0][2]


def test_primary_dialogue_model_falls_back_to_gpt_oss(monkeypatch):
    app = _fake_app("optimist")
    calls = []

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False, on_delta=None, stop_event=None):
        calls.append(model)
        if model == gm.LEGACY_DIALOGUE_MODEL:
            return None
        return "@Алекс Второй Groq сработал."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")
    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Что там?", -100, "Алекс"))
    assert result.endswith("сработал.")
    assert calls == [gm.LEGACY_DIALOGUE_MODEL, gm.GROUP_GROQ_FALLBACK_MODEL]


def test_assistant_reply_is_persisted_for_future_context():
    settings = defaultdict(dict)
    calls = []
    settings["-100"]["mood"] = "optimist_noir"
    app = SimpleNamespace(
        chat_settings=settings,
        BOT_USERNAME="optimist_bot",
        BOT_ID=999,
        save_settings=lambda: calls.append("saved"),
        logger=_Logger(),
    )
    asyncio.run(gm._record_assistant_turn(app, -100, "Алекс", "@Алекс Вот мой ответ"))
    memory = settings["-100"]["assistant_memory"]
    assert len(memory) == 1
    assert memory[0]["is_bot"] is True
    assert memory[0]["reply_to_user"] == "Алекс"
    assert memory[0]["mood_key"] == "optimist_noir"
    assert calls == ["saved"]


@pytest.mark.parametrize(
    "user_text",
    [
        "Ты кто сейчас",
        "Ты сегодня какой характер",
        "А теперь какая",
        "Привет, Optimist! Кто ты?",
        "Здравствуйте! Ты кто сейчас?",
        "ОПТИМИСТ: Привет, Optimist! Кто ты?",
    ],
)
def test_identity_questions_return_the_active_chat_persona_without_llm(monkeypatch, user_text):
    app = _fake_app("optimist_noir")

    async def unexpected_model_call(*args, **kwargs):
        raise AssertionError("Identity questions must be answered from the stored chat mode")

    monkeypatch.setattr(gm, "groq_chat", unexpected_model_call)
    app.ask_llm = unexpected_model_call
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(
        gm.legacy_get_llm_response(app, hotfixes, user_text, -100, "Алекс")
    )

    assert "Optimist Noir" in result
    assert "режиме" in result




def test_creator_memory_auto_retrieves_a_saved_song_by_title_only_in_owner_private_chat(monkeypatch):
    monkeypatch.setenv("OPTIMIST_OWNER_ID", "123")
    app = _fake_app("optimist")
    app.chat_settings["123"] = {
        "mood": "optimist",
        "response_length": "medium",
        "humor_level": 1,
        "allow_profanity": False,
    }
    calls = []

    class CreatorRepository:
        def creator_search(self, owner_user_id, query, *, limit=5):
            calls.append(("search", owner_user_id, query))
            if owner_user_id == 123 and query == "омут":
                return [{"id": 41, "title": "Омут", "excerpt": "Авторский сингл"}]
            return []

        def creator_get(self, owner_user_id, entry_id):
            calls.append(("get", owner_user_id, entry_id))
            if owner_user_id == 123 and entry_id == 41:
                return {
                    "id": 41,
                    "title": "Омут",
                    "content": "Текст сохранённого авторского трека о любви, риске и глубине чувств.",
                }
            return None

    app._optimist_v3_state_repository = CreatorRepository()
    captured = {}

    async def fake_groq(_app, _model, system_prompt, _user_text, _tokens, _temperature, **kwargs):
        captured["system"] = system_prompt
        return "Узнала: «Омут» — твой сохранённый трек."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(
        gm.legacy_get_llm_response(
            app, hotfixes, "А я в тебя как в омут вниз", 123, "Вася"
        )
    )
    assert "Омут" in result
    assert "owner_only_creator_match" in captured["system"]
    assert "сохранённого авторского трека" in captured["system"]
    assert ("search", 123, "омут") in calls
    assert ("get", 123, 41) in calls

    # A group chat must never query the owner's private creator library.
    calls.clear()
    assert gm.owner_creator_retrieval_context(
        app, -100, {}, "А я в тебя как в омут вниз"
    ) == ""
    assert calls == []


def test_creator_memory_auto_retrieval_does_not_guess_from_unmatched_words(monkeypatch):
    monkeypatch.setenv("OPTIMIST_OWNER_ID", "123")
    calls = []

    class CreatorRepository:
        def creator_search(self, owner_user_id, query, *, limit=5):
            calls.append(query)
            return []

        def creator_get(self, *_args):
            raise AssertionError("No matching search result should be fetched")

    app = SimpleNamespace(
        _optimist_v3_state_repository=CreatorRepository(),
        logger=_Logger(),
    )
    assert gm.owner_creator_retrieval_context(
        app, 123, {}, "Случайная непохожая фраза"
    ) == ""
    assert calls


def test_game_and_humor_reference_packs_are_injected_into_the_live_model_prompt(monkeypatch):
    app = _fake_app("mafioso")
    captured = {}

    async def fake_groq(_app, _model, system_prompt, _user_text, _tokens, _temperature, **kwargs):
        captured["system"] = system_prompt
        return "Шерифу стоит объяснить чек, а не просто эффектно вскрыться."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")
    result = asyncio.run(
        gm.legacy_get_llm_response(
            app, hotfixes, "Мафия: шериф вскрылся, сравни алиби и номинации 😂",
            -100, "Алекс"
        )
    )

    assert "объяснить чек" in result
    assert "онлайн-Мафия" in captured["system"]
    assert "телохранитель" in captured["system"].casefold()
    assert "ЛОКАЛЬНАЯ БАЗА ЮМОРА OPTIMIST" in captured["system"]
    assert "не копируй эти строки" in captured["system"]


def test_optimist_noir_has_a_dedicated_temperature():
    assert 0.72 <= gm.MODE_TEMPERATURES["optimist_noir"] <= 0.84
\n\ndef test_groq_probe_is_transparent_without_key():
    app = SimpleNamespace(GROQ_API_KEY=None)
    result = asyncio.run(gm.probe_groq_inference(app))
    assert result["Groq inference"]["ok"] is False
    assert result["Groq inference"]["status"] is None


def test_startup_readiness_accepts_one_real_working_model(monkeypatch):
    app = SimpleNamespace(GROQ_API_KEY="test-key", logger=_Logger())

    async def fake_probe(_app):
        return {
            "Groq inference openai/gpt-oss-20b": {"ok": True, "status": 200, "detail": "OK"},
            "Groq inference openai/gpt-oss-120b": {"ok": False, "status": 429, "detail": "rate limited"},
        }

    monkeypatch.setattr(gm, "probe_groq_inference", fake_probe)
    result = asyncio.run(gm.verify_startup_readiness(app))
    assert result["Groq inference openai/gpt-oss-20b"]["ok"] is True
    assert gm.AI_DIAGNOSTICS["startup_ready"] is True


def test_startup_readiness_fails_when_required_and_key_missing(monkeypatch):
    app = SimpleNamespace(GROQ_API_KEY=None, logger=_Logger())
    monkeypatch.setattr(gm, "REQUIRE_GROQ_READY", True)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        asyncio.run(gm.verify_startup_readiness(app))


def test_startup_readiness_fails_when_all_models_fail(monkeypatch):
    app = SimpleNamespace(GROQ_API_KEY="test-key", logger=_Logger())

    async def fake_probe(_app):
        return {
            "Groq inference openai/gpt-oss-20b": {"ok": False, "status": 401, "detail": "bad key"},
            "Groq inference openai/gpt-oss-120b": {"ok": False, "status": 401, "detail": "bad key"},
        }

    monkeypatch.setattr(gm, "probe_groq_inference", fake_probe)
    monkeypatch.setattr(gm, "REQUIRE_GROQ_READY", True)
    with pytest.raises(RuntimeError, match="Groq readiness failed"):
        asyncio.run(gm.verify_startup_readiness(app))


def test_creator_memory_reference_is_owner_private_only(monkeypatch):
    monkeypatch.setenv("OPTIMIST_OWNER_ID", "123")
    calls = []

    class CreatorRepository:
        def creator_get(self, owner_user_id, entry_id):
            calls.append((owner_user_id, entry_id))
            if owner_user_id == 123 and entry_id == 7:
                return {
                    "title": "Optimist Noir",
                    "content": "Ночь, дождь и тонкая самоирония.",
                }
            return None

    app = SimpleNamespace(
        _optimist_v3_state_repository=CreatorRepository(),
        logger=_Logger(),
    )
    settings = {"creator_memory_context_id": 7}

    private_context = gm.owner_creator_memory_context(app, 123, settings)
    assert "Optimist Noir" in private_context
    assert "Ночь, дождь" in private_context
    assert "owner_only_creator_reference" in private_context

    # Group chats and other private chats must not even query the library.
    assert gm.owner_creator_memory_context(app, -100, settings) == ""
    assert gm.owner_creator_memory_context(app, 456, settings) == ""
    assert calls == [(123, 7)]


def test_creator_memory_reference_requires_explicit_selection(monkeypatch):
    monkeypatch.setenv("OPTIMIST_OWNER_ID", "123")

    class CreatorRepository:
        def creator_get(self, *_args):
            raise AssertionError("unselected creator memory must not be queried")

    app = SimpleNamespace(
        _optimist_v3_state_repository=CreatorRepository(),
        logger=_Logger(),
    )
    assert gm.owner_creator_memory_context(app, 123, {}) == ""
    assert gm.owner_creator_memory_context(app, 123, {"creator_memory_context_id": 0}) == ""


def test_creator_reference_is_injected_only_into_owner_private_llm_prompt(monkeypatch):
    monkeypatch.setenv("OPTIMIST_OWNER_ID", "123")
    app = _fake_app("optimist")
    app.chat_settings["123"] = {
        "mood": "optimist",
        "response_length": "medium",
        "allow_profanity": False,
        "creator_memory_context_id": 7,
    }

    class CreatorRepository:
        def creator_get(self, owner_user_id, entry_id):
            if owner_user_id == 123 and entry_id == 7:
                return {
                    "title": "Noir style reference",
                    "content": "Only-private creator reference marker.",
                }
            return None

    app._optimist_v3_state_repository = CreatorRepository()
    prompts = []

    async def fake_groq(_app, _model, system_prompt, _user_text, _max_tokens, _temperature, *, reasoning=False, on_delta=None, stop_event=None):
        prompts.append(system_prompt)
        return "Ответ получен."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    private_result = asyncio.run(
        gm.legacy_get_llm_response(app, hotfixes, "Помоги с текстом", 123, "Владелец")
    )
    group_result = asyncio.run(
        gm.legacy_get_llm_response(app, hotfixes, "Помоги с текстом", -100, "Участник")
    )

    assert private_result == "Ответ получен."
    assert group_result == "Ответ получен."
    assert "Only-private creator reference marker." in prompts[0]
    assert "Only-private creator reference marker." not in prompts[1]


def test_polina_easter_egg_is_global_but_does_not_trigger_on_random_substrings():
    assert "пасхалка Optimist" in gm.polina_easter_egg_hint("Полина")
    assert gm.polina_easter_egg_hint("Polina, green eyes")
    assert gm.polina_easter_egg_hint("Poison")
    assert gm.polina_easter_egg_hint("Banshee")
    assert gm.polina_easter_egg_hint("Зелёные глаза и Луна")
    assert gm.polina_easter_egg_hint("Moon")
    assert gm.polina_easter_egg_hint("Полине давно не писал")
    assert gm.polina_easter_egg_hint("") == ""

    # A math word that merely starts with the same letters is not a trigger.
    assert gm.polina_easter_egg_hint("Полиномиальное уравнение") == ""
    assert gm.polina_easter_egg_hint("Лунатик") == ""
    assert gm.polina_easter_egg_hint("Обычный разговор о погоде") == ""


def test_polina_easter_egg_hint_is_injected_into_the_current_prompt_only(monkeypatch):
    app = _fake_app("optimist")
    prompts = []

    async def fake_groq(_app, _model, system_prompt, _user_text, _max_tokens, _temperature, *, reasoning=False, on_delta=None, stop_event=None):
        prompts.append(system_prompt)
        return "Ответ."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Зелёные глаза и луна", -100, "Алекс"))
    asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Поговорим о погоде", -100, "Алекс"))

    assert "пасхалка Optimist" in prompts[0]
    assert "пасхалка Optimist" not in prompts[1]



def test_rolling_history_excludes_other_personas_and_stale_bot_replies(monkeypatch):
    app = _fake_app("humor")
    now = 10_000.0
    app.chat_settings["-100"]["assistant_memory"] = [
        {"text": "old humor reply", "is_bot": True, "thread_id": None, "mood_key": "humor", "ts": now - 7200},
        {"text": "pessimist reply", "is_bot": True, "thread_id": None, "mood_key": "pessimist", "ts": now - 10},
        {"text": "first current humor reply", "is_bot": True, "thread_id": None, "mood_key": "humor", "ts": now - 20},
        {"text": "latest current humor reply", "is_bot": True, "thread_id": None, "mood_key": "humor", "ts": now - 5},
        {"text": "legacy reply without mode", "is_bot": True, "thread_id": None, "ts": now - 2},
    ]
    app.get_recent_messages = lambda chat_id, limit=100, **kwargs: [
        {"user": "Вася", "text": "текущая реплика", "ts": now}
    ]

    history = gm._rolling_history(app, -100, mood_key="humor", now=now)
    bot_texts = [item["text"] for item in history if item.get("is_bot")]

    assert bot_texts == ["latest current humor reply"]


def test_rolling_history_can_disable_assistant_context(monkeypatch):
    app = _fake_app("optimist")
    app.get_recent_messages = lambda chat_id, limit=100, **kwargs: [
        {"user": "Вася", "text": "текущая реплика", "ts": 100}
    ]
    app.chat_settings["-100"]["assistant_memory"] = [
        {"text": "не добавлять старые ответы", "is_bot": True, "thread_id": None, "mood_key": "optimist", "ts": 99}
    ]
    monkeypatch.setattr(gm, "ASSISTANT_CONTEXT_MAX_TURNS", 0)

    history = gm._rolling_history(app, -100, mood_key="optimist", now=100)
    assert not any(item.get("is_bot") for item in history)
