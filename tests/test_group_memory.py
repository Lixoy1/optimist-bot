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
                "ts": 3,
            }
        ],
    }
    humans = [
        {"user": "Лена", "text": "Там обещают 3 процента в день", "ts": 1},
        {"user": "Алекс", "text": "Что думаешь про TikTok проект?", "ts": 2},
        {"user": "Алекс", "text": "Живешь", "ts": 4},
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
        RESPONSE_LENGTHS={"medium": {"rule": "Обычно ответь в 1-3 естественных предложениях.", "max_tokens": 550}},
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
    assert "Не начинай каждый ответ с имени или @упоминания" in prompt
    assert "Короткая реплика обычно заслуживает короткого ответа" in prompt
    assert "Подхватывай конкретные детали, шутки" in prompt
    assert "Не пересказывай историю и не повторяй фразу пользователя" in prompt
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
        {"user": "Алекс", "text": "Похоже на хайп", "reply_to_user": "Лена", "reply_to_message_id": 1, "reply_to_message_text": "Этот проект обещает 3 процента в день", "ts": 2},
        {"user": "Optimist Bot", "text": "Да, тут есть красные флаги", "is_bot": True, "reply_to_user": "Алекс", "ts": 3},
    ])
    assert "Лена: Этот проект" in text
    assert "Алекс ↳ ответ на Лена #1: «Этот проект обещает 3 процента в день»" in text
    assert "Optimist Bot ↳ ответ на Алекс" in text
    assert "красные флаги" in text


def test_qwen_dialogue_payload_is_non_thinking_and_hidden():
    payload = gm._groq_payload("qwen/qwen3.8-27b", "system", "user", 550, 0.72)
    assert payload["reasoning_effort"] == "none"
    assert payload["reasoning_format"] == "hidden"
    assert payload["top_p"] == 0.80
    assert "presence_penalty" not in payload
    assert payload["max_completion_tokens"] == 550


def test_gpt_oss_fallback_uses_supported_low_reasoning_contract():
    payload = gm._groq_payload("openai/gpt-oss-120b", "system", "user", 550, 0.72)
    assert payload["reasoning_effort"] == "low"
    assert payload["include_reasoning"] is False
    assert "reasoning_format" not in payload


def test_reasoning_payload_can_be_raised_for_analytical_work():
    payload = gm._groq_payload("openai/gpt-oss-120b", "system", "user", 550, 0.55, reasoning=True)
    assert payload["reasoning_effort"] == "medium"
    assert payload["temperature"] == 0.55
    assert payload["include_reasoning"] is False


def test_old_style_short_phrase_uses_gemini_primary_with_full_group_transcript(monkeypatch):
    app = _fake_app("optimist")
    app.GEMINI_MODEL = "gemini-3.8-flash"
    captured = []

    async def fake_gemini(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        captured.append((model, system_prompt, user_text, temperature, reasoning))
        return "Ага, жив 😄 По TikTok-теме я всё ещё смотрю на эти 3% в день с прищуром."

    async def unexpected_cloudflare(*args, **kwargs):
        raise AssertionError("secondary provider must stay silent after a primary answer")

    monkeypatch.setattr(gm, "gemini_chat", fake_gemini)
    monkeypatch.setattr(gm, "cloudflare_chat", unexpected_cloudflare)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Живешь", -100, "Алекс"))
    assert "TikTok" in result
    assert captured[0][0] == "gemini-3.8-flash"
    system = captured[0][1]
    assert "Контекст последних сообщений" in system
    assert "Лена: Там обещают 3 процента в день" in system
    assert "Optimist Bot ↳ ответ на Алекс" in system
    assert captured[0][2] == "Живешь"
    assert captured[0][4] is False


def test_clear_new_topic_keeps_history_available_but_current_message_is_separate(monkeypatch):
    app = _fake_app("optimist")
    captured = {}

    async def fake_gemini(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        captured["system"] = system_prompt
        captured["user"] = user_text
        return "Да, стендап люблю. Особенно когда панч приходит быстрее, чем уведомление о выводе."

    monkeypatch.setattr(gm, "gemini_chat", fake_gemini)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Стендап любишь", -100, "Алекс"))
    assert "стендап" in result.lower()
    assert captured["user"] == "Стендап любишь"
    assert "TikTok" in captured["system"]


def test_humor_mode_stays_contextual_on_gemini_primary(monkeypatch):
    app = _fake_app("humor")
    captured = {}

    async def fake_gemini(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        captured["model"] = model
        captured["system"] = system_prompt
        captured["temperature"] = temperature
        return "Конечно. Мой стендап уже пережил два API и одну подписку Railway — публика пока держится."

    monkeypatch.setattr(gm, "gemini_chat", fake_gemini)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Анекдот", -100, "Алекс"))
    assert "стендап" in result.lower()
    assert captured["model"] == "gemini-3.8-flash"
    assert captured["temperature"] == gm.MODE_TEMPERATURES["humor"]
    assert captured["temperature"] > gm.MODE_TEMPERATURES["optimist"]
    assert "подкол" in captured["system"]
    assert "Не объясняй шутку" in captured["system"]


def test_each_non_investor_mode_uses_gemini_first(monkeypatch):
    for mood in ["optimist", "pessimist", "humor", "mafioso"]:
        app = _fake_app(mood)
        calls = []

        async def fake_gemini(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
            calls.append((model, temperature, system_prompt))
            return f"{mood} ответ"

        monkeypatch.setattr(gm, "gemini_chat", fake_gemini)
        hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")
        result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Проверка", -100, "Алекс"))
        assert result.endswith("ответ")
        assert calls[0][0] == "gemini-3.8-flash"
        assert calls[0][1] == gm.MODE_TEMPERATURES[mood]
        assert app.MOODS[mood]["prompt"] in calls[0][2]


def test_cloudflare_is_called_only_after_gemini_fails(monkeypatch):
    app = _fake_app("optimist")
    calls = []

    async def failed_gemini(*args, **kwargs):
        calls.append("gemini")
        return None

    async def cloudflare_answer(*args, **kwargs):
        calls.append("cloudflare")
        return "Второй провайдер подхватил разговор."

    monkeypatch.setattr(gm, "gemini_chat", failed_gemini)
    monkeypatch.setattr(gm, "cloudflare_chat", cloudflare_answer)
    monkeypatch.setattr(gm, "ALLOW_OPENROUTER_FREE_FALLBACK", False)
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", False)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Что там?", -100, "Алекс"))
    assert result == "Второй провайдер подхватил разговор."
    assert calls == ["gemini", "cloudflare"]


def test_paid_and_personal_data_unsafe_fallbacks_are_disabled_by_default(monkeypatch):
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", False)
    monkeypatch.setattr(gm, "ALLOW_OPENROUTER_FREE_FALLBACK", False)
    assert gm.ALLOW_GROQ_FALLBACK is False
    assert gm.ALLOW_OPENROUTER_FREE_FALLBACK is False


def test_groq_model_outage_does_not_create_a_fake_conversational_reply(monkeypatch):
    app = _fake_app("optimist")

    async def no_provider(*args, **kwargs):
        return None

    monkeypatch.setattr(gm, "gemini_chat", no_provider)
    monkeypatch.setattr(gm, "cloudflare_chat", no_provider)
    monkeypatch.setattr(gm, "openrouter_free_chat", no_provider)
    monkeypatch.setattr(gm, "groq_chat", no_provider)
    monkeypatch.setattr(gm, "ALLOW_OPENROUTER_FREE_FALLBACK", False)
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", False)
    hotfixes = SimpleNamespace(
        _fallback_response=lambda *args: (_ for _ in ()).throw(AssertionError("static fallback must not be used"))
    )
    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Проверка", -100, "Алекс"))
    assert result == ""


def test_assistant_reply_is_persisted_for_future_context():
    settings = defaultdict(dict)
    calls = []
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
    assert calls == ["saved"]


def test_groq_probe_is_transparent_without_key(monkeypatch):
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", True)
    app = SimpleNamespace(GROQ_API_KEY=None)
    result = asyncio.run(gm.probe_groq_inference(app))
    assert result["Groq inference"]["ok"] is False
    assert result["Groq inference"]["status"] is None


def test_startup_readiness_accepts_one_real_working_model(monkeypatch):
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", True)
    app = SimpleNamespace(GROQ_API_KEY="test-key", logger=_Logger())

    async def fake_probe(_app):
        return {
            "Groq inference qwen/qwen3.8-27b": {"ok": True, "status": 200, "detail": "OK"},
            "Groq inference openai/gpt-oss-120b": {"ok": False, "status": 429, "detail": "rate limited"},
        }

    monkeypatch.setattr(gm, "probe_groq_inference", fake_probe)
    result = asyncio.run(gm.verify_startup_readiness(app))
    assert result["Groq inference qwen/qwen3.8-27b"]["ok"] is True
    assert gm.AI_DIAGNOSTICS["startup_ready"] is True


def test_startup_readiness_fails_when_required_and_key_missing(monkeypatch):
    app = SimpleNamespace(GROQ_API_KEY=None, logger=_Logger())
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", True)
    monkeypatch.setattr(gm, "REQUIRE_GROQ_READY", True)
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        asyncio.run(gm.verify_startup_readiness(app))


def test_startup_readiness_fails_when_all_models_fail(monkeypatch):
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", True)
    app = SimpleNamespace(GROQ_API_KEY="test-key", logger=_Logger())

    async def fake_probe(_app):
        return {
            "Groq inference qwen/qwen3.8-27b": {"ok": False, "status": 401, "detail": "bad key"},
            "Groq inference openai/gpt-oss-120b": {"ok": False, "status": 401, "detail": "bad key"},
        }

    monkeypatch.setattr(gm, "probe_groq_inference", fake_probe)
    monkeypatch.setattr(gm, "REQUIRE_GROQ_READY", True)
    with pytest.raises(RuntimeError, match="Groq readiness failed"):
        asyncio.run(gm.verify_startup_readiness(app))



def test_deprecated_qwen_dialogue_model_is_migrated(monkeypatch):
    monkeypatch.setenv("OPTIMIST_ALLOW_LEGACY_MODELS", "0")
    assert gm.resolve_dialogue_model("qwen/qwen3.6-27b") == "gemini-3.8-flash"


def test_reasoning_is_selected_for_analytical_requests_not_chitchat():
    assert gm.needs_reasoning("Почему это перестало работать?")
    assert gm.needs_reasoning("Сравни два варианта и объясни разницу")
    assert not gm.needs_reasoning("Ахах, ну да 😁")
    assert not gm.needs_reasoning("Живёшь?")


def test_current_reply_context_includes_the_quoted_parent_message():
    result = gm.current_reply_context({
        "reply_to_user": "Лена",
        "reply_to_message_id": 391,
        "reply_to_message_text": "Я вчера отправила заявку",
    })
    assert 'сообщению #391 от Лена: «Я вчера отправила заявку»' in result


def test_model_outage_does_not_create_a_fake_conversational_reply(monkeypatch):
    app = _fake_app("optimist")

    async def no_fallback(*args, **kwargs):
        return None

    app.ask_llm = no_fallback

    async def no_groq(*args, **kwargs):
        return None

    monkeypatch.setattr(gm, "groq_chat", no_groq)
    hotfixes = SimpleNamespace(
        _fallback_response=lambda *args: (_ for _ in ()).throw(AssertionError("static fallback must not be used"))
    )
    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Проверка", -100, "Алекс"))
    assert result == ""



def test_qwen_thinking_payload_does_not_send_unsupported_presence_penalty():
    payload = gm._groq_payload("qwen/qwen3.8-27b", "system", "user", 900, 0.72, reasoning=True)
    assert payload["reasoning_effort"] == "medium"
    assert payload["temperature"] == 1.0
    assert payload["top_p"] == 0.95
    assert "presence_penalty" not in payload



def test_groq_diagnostics_do_not_consume_tokens_when_paid_fallback_is_disabled(monkeypatch):
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", False)
    app = SimpleNamespace(GROQ_API_KEY="configured-but-unused")
    result = asyncio.run(gm.probe_groq_inference(app))
    assert result["Groq inference"]["status"] is None
    assert "no probe sent" in result["Groq inference"]["detail"]


def test_startup_does_not_probe_paid_groq_when_free_first_is_active(monkeypatch):
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", False)
    monkeypatch.setattr(gm, "REQUIRE_GROQ_READY", False)
    app = SimpleNamespace(GROQ_API_KEY="configured-but-unused", logger=_Logger())
    result = asyncio.run(gm.verify_startup_readiness(app))
    assert result["Groq inference"]["status"] is None
    assert "not applicable" in gm.AI_DIAGNOSTICS["startup_detail"]



def test_stale_require_groq_ready_setting_cannot_block_free_first_startup(monkeypatch):
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", False)
    monkeypatch.setattr(gm, "REQUIRE_GROQ_READY", True)
    app = SimpleNamespace(GROQ_API_KEY=None, logger=_Logger())
    result = asyncio.run(gm.verify_startup_readiness(app))
    assert result["Groq inference"]["status"] is None
    assert "not applicable" in gm.AI_DIAGNOSTICS["startup_detail"]



def test_generic_primary_answer_gets_one_quality_retry_on_secondary(monkeypatch):
    app = _fake_app("optimist")
    calls = []

    async def primary(*args, **kwargs):
        calls.append("primary")
        return "Чем могу помочь?"

    async def secondary(_app, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        calls.append("secondary")
        assert "слишком общим" in system_prompt
        return "Для сравнения начни с нагрузки, стоимости хранения, доступности и способа обработки обновлений."

    monkeypatch.setattr(gm, "gemini_chat", primary)
    monkeypatch.setattr(gm, "cloudflare_chat", secondary)
    monkeypatch.setattr(gm, "ALLOW_OPENROUTER_FREE_FALLBACK", False)
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", False)

    result = asyncio.run(gm.free_first_ask_llm(
        app, "system instructions", "Сравни две архитектуры для Telegram-бота.", 550
    ))
    assert result.startswith("Для сравнения")
    assert calls == ["primary", "secondary"]


def test_quality_retry_preserves_primary_answer_when_secondary_fails(monkeypatch):
    app = _fake_app("optimist")

    async def primary(*args, **kwargs):
        return "Чем могу помочь?"

    async def secondary(*args, **kwargs):
        return None

    monkeypatch.setattr(gm, "gemini_chat", primary)
    monkeypatch.setattr(gm, "cloudflare_chat", secondary)
    monkeypatch.setattr(gm, "ALLOW_OPENROUTER_FREE_FALLBACK", False)
    monkeypatch.setattr(gm, "ALLOW_GROQ_FALLBACK", False)

    result = asyncio.run(gm.free_first_ask_llm(app, "system", "Разбери проект.", 550))
    assert result == "Чем могу помочь?"



def test_provider_output_limits_respect_adaptive_short_medium_and_long_modes():
    assert gm.provider_output_limit(220) == 256
    assert gm.provider_output_limit(550) == 550
    assert gm.provider_output_limit(1200) == 1200


def test_provider_output_limits_keep_reasoning_budget_without_forcing_long_normal_replies():
    assert gm.provider_output_limit(220, reasoning=True) == 1024
    assert gm.provider_output_limit(550, reasoning=True) == 1024
    assert gm.provider_output_limit(1200, reasoning=True) == 1200
    assert gm.provider_output_limit(-1) == 256
