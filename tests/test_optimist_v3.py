from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from optimist_v3.deepseek import DeepSeekConfig, DeepSeekError, DeepSeekProvider
from optimist_v3.personality import build_system_prompt
from optimist_v3.runtime import OptimistV3Runtime


def test_deepseek_config_uses_only_optimist_specific_key():
    config = DeepSeekConfig.from_env({
        "DEEPSEEK_API_KEY": "nocturne-key-must-not-be-used",
        "DEEPSEEK_BASE_URL": "https://some-other-provider.example/v1",
        "NOCTURNE_DEEPSEEK_MODEL": "nocturne-model",
    })
    assert not config.enabled
    assert config.base_url == "https://api.deepseek.com"
    assert config.chat_model == "deepseek-flash"
    assert config.reasoning_model == "deepseek-v4-pro"
    assert "nocturne-key-must-not-be-used" not in repr(config)


def test_optimist_deepseek_key_and_endpoint_are_independent():
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "optimist-own-secret",
        "OPTIMIST_DEEPSEEK_BASE_URL": "https://gateway.optimist.example/v1",
        "OPTIMIST_DEEPSEEK_CHAT_MODEL": "custom-flash",
        "OPTIMIST_DEEPSEEK_REASONING_MODEL": "custom-pro",
        "DEEPSEEK_API_KEY": "different-secret",
        "NOCTURNE_DEEPSEEK_MODEL": "nocturne-model",
    })
    assert config.enabled
    assert config.api_key == "optimist-own-secret"
    assert config.base_url == "https://gateway.optimist.example/v1"
    assert config.chat_model == "custom-flash"
    assert config.reasoning_model == "custom-pro"
    assert "optimist-own-secret" not in repr(config)
    assert "optimist-own-secret" not in str(config.safe_summary())


def test_deepseek_config_supports_direct_official_endpoint_defaults():
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "secret",
        "OPTIMIST_DEEPSEEK_BASE_URL": "https://api.deepseek.com",
    })
    assert config.chat_model == "deepseek-flash"
    assert config.reasoning_model == "deepseek-v4-pro"


def test_deepseek_config_prefers_optimist_specific_key_and_models():
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "optimist-key",
        "DEEPSEEK_API_KEY": "shared-key",
        "OPTIMIST_DEEPSEEK_BASE_URL": "https://provider.example/v1",
        "OPTIMIST_DEEPSEEK_CHAT_MODEL": "chat-test",
        "OPTIMIST_DEEPSEEK_REASONING_MODEL": "reason-test",
    })
    assert config.api_key == "optimist-key"
    assert config.chat_model == "chat-test"
    assert config.reasoning_model == "reason-test"


def test_deepseek_config_rejects_non_http_base_url():
    with pytest.raises(ValueError):
        DeepSeekConfig.from_env({
            "OPTIMIST_DEEPSEEK_API_KEY": "secret",
            "OPTIMIST_DEEPSEEK_BASE_URL": "file:///tmp/key",
        })


def test_deepseek_stream_emits_only_answer_deltas_and_honours_stop(monkeypatch):
    import json
    from optimist_v3 import deepseek as deepseek_module

    class FakeContent:
        def __init__(self, lines):
            self.lines = lines

        def __aiter__(self):
            async def iterator():
                for line in self.lines:
                    yield line.encode("utf-8")
            return iterator()

    class FakeResponse:
        status = 200

        def __init__(self, lines):
            self.content = FakeContent(lines)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class FakeSession:
        def __init__(self, lines, **kwargs):
            self.lines = lines

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            return FakeResponse(self.lines)

    payloads = [
        {"choices": [{"delta": {"content": "Привет"}}]},
        {"choices": [{"delta": {"reasoning_content": "этот внутренний текст не показывать"}}]},
        {"choices": [{"delta": {"content": "!"}}]},
        {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    ]
    lines = [f"data: {json.dumps(item, ensure_ascii=False)}\n" for item in payloads] + ["data: [DONE]\n"]
    monkeypatch.setattr(
        deepseek_module.aiohttp,
        "ClientSession",
        lambda **kwargs: FakeSession(lines, **kwargs),
    )
    config = DeepSeekConfig.from_env({"OPTIMIST_DEEPSEEK_API_KEY": "test-key"})
    provider = DeepSeekProvider(config)
    deltas = []

    async def on_delta(piece):
        deltas.append(piece)

    result = asyncio.run(provider.complete_stream(
        "system", "hello", on_delta=on_delta
    ))
    assert result.text == "Привет!"
    assert deltas == ["Привет", "!"]
    assert result.cancelled is False

    stopped = asyncio.Event()
    stopped_deltas = []

    async def stop_after_first_delta(piece):
        stopped_deltas.append(piece)
        stopped.set()

    result = asyncio.run(provider.complete_stream(
        "system", "hello", on_delta=stop_after_first_delta, stop_event=stopped
    ))
    assert result.text == "Привет"
    assert result.cancelled is True
    assert stopped_deltas == ["Привет"]


def test_deepseek_response_text_parser_handles_string_and_rich_content():
    assert DeepSeekProvider._extract_text({
        "choices": [{"message": {"content": "  hello  "}}]
    }) == "hello"
    assert DeepSeekProvider._extract_text({
        "choices": [{"message": {"content": [
            {"type": "text", "text": "first"},
            {"type": "image", "image_url": "ignored"},
            {"type": "output_text", "text": "second"},
        ]}}]
    }) == "first\nsecond"


def test_personality_has_optimist_voice_and_keeps_context_without_owner_biography():
    prompt = build_system_prompt(
        mood_key="humor",
        user_name="Алекс",
        context="Лена: привет\nOptimist Bot → Лена: живой, как всегда",
        legacy_mode_prompt="Ты — стендап-комик.",
    )
    assert "Ты — Оптимист" in prompt
    assert "не ходячая открытка" in prompt
    assert "Текущий режим: humor" in prompt
    assert "Лена: привет" in prompt
    assert "собственные реплики" in prompt
    assert "Алекс" in prompt
    normalized_prompt = " ".join(prompt.casefold().split())
    assert "не раскрывай его личные обстоятельства" in normalized_prompt
    assert "Начинай ответ строго с @" not in prompt


def test_v3_runtime_routes_primary_to_deepseek_and_retains_groq_fallback():
    class FakeLogger:
        def __init__(self):
            self.messages = []

        def info(self, *args, **kwargs):
            self.messages.append(("info", args))

        def warning(self, *args, **kwargs):
            self.messages.append(("warning", args))

    class FakeProvider:
        def __init__(self):
            self.calls = []

        async def complete(self, system, user, *, max_tokens, reasoning=False):
            self.calls.append((user, reasoning))
            return SimpleNamespace(
                text="DeepSeek answer",
                model="deepseek-v4-pro" if reasoning else "deepseek-flash",
                latency_ms=27,
            )

        async def probe(self):
            return SimpleNamespace(
                text="OK",
                model="deepseek-flash",
                latency_ms=9,
            )

    groq_calls = []

    async def old_groq_chat(*args, **kwargs):
        groq_calls.append(args[1])
        return "Groq fallback"

    fake_group_memory = SimpleNamespace(
        groq_chat=old_groq_chat,
        LEGACY_DIALOGUE_MODEL="qwen/qwen3.6-27b",
        GROUP_GROQ_FALLBACK_MODEL="openai/gpt-oss-120b",
        AI_DIAGNOSTICS={
            "startup_ready": False,
            "startup_detail": "not checked",
            "last_status": None,
            "last_error": "",
        },
        REQUIRE_GROQ_READY=True,
        MOODS={},
        _set_ai_diag=lambda *args: None,
    )

    fake_app = SimpleNamespace(
        GROQ_API_KEY="groq-key",
        GROQ_FAST_MODEL="openai/gpt-oss-20b",
        GROQ_MODEL="openai/gpt-oss-120b",
        logger=FakeLogger(),
        MOODS={
            "optimist": {"prompt": "Ты — позитивный собеседник."},
            "humor": {"prompt": "Ты — стендап-комик."},
        },
    )
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "test-key",
        "OPTIMIST_DEEPSEEK_BASE_URL": "https://api.deepseek.com",
    })
    fake_provider = FakeProvider()
    runtime = OptimistV3Runtime(config, fake_provider)
    runtime.install(fake_app, fake_group_memory)

    answer = asyncio.run(fake_group_memory.groq_chat(
        fake_app,
        fake_group_memory.LEGACY_DIALOGUE_MODEL,
        "system prompt",
        "Поговорим?",
        300,
        0.7,
        reasoning=False,
    ))
    assert answer == "DeepSeek answer"
    assert fake_provider.calls == [("Поговорим?", False)]
    reasoning_answer = asyncio.run(fake_group_memory.groq_chat(
        fake_app,
        fake_group_memory.LEGACY_DIALOGUE_MODEL,
        "system prompt",
        "Разбери финансовую схему по шагам",
        500,
        0.55,
        reasoning=True,
    ))
    assert reasoning_answer == "DeepSeek answer"
    assert fake_provider.calls == [
        ("Поговорим?", False),
        ("Разбери финансовую схему по шагам", True),
    ]
    assert groq_calls == []
    assert fake_group_memory.LEGACY_DIALOGUE_MODEL == "deepseek-flash"
    assert fake_app.OPTIMIST_V3_CONFIG["configured"] is True


def test_v3_runtime_streams_only_the_primary_deepseek_dialogue():
    class FakeLogger:
        def info(self, *args, **kwargs):
            pass

        def warning(self, *args, **kwargs):
            pass

    class FakeProvider:
        async def complete(self, *args, **kwargs):
            raise AssertionError("stream path should not call complete()")

        async def complete_stream(self, system, user, *, max_tokens, reasoning, on_delta, stop_event=None):
            await on_delta("Живой ")
            await on_delta("ответ")
            return SimpleNamespace(
                text="Живой ответ",
                model="deepseek-flash",
                latency_ms=15,
                cancelled=False,
            )

        async def probe(self):
            return SimpleNamespace(text="OK", model="deepseek-flash", latency_ms=5)

    fallback_calls = []

    async def old_groq_chat(*args, **kwargs):
        fallback_calls.append(args[1])
        return "Groq fallback"

    gm = SimpleNamespace(
        groq_chat=old_groq_chat,
        LEGACY_DIALOGUE_MODEL="legacy-model",
        GROUP_GROQ_FALLBACK_MODEL="openai/gpt-oss-120b",
        AI_DIAGNOSTICS={
            "startup_ready": False,
            "startup_detail": "not checked",
            "last_status": None,
            "last_error": "",
        },
        REQUIRE_GROQ_READY=True,
        MOODS={"optimist": {"prompt": "prompt"}},
        _set_ai_diag=lambda *args: None,
    )
    app = SimpleNamespace(
        GROQ_API_KEY="groq-key",
        GROQ_FAST_MODEL="openai/gpt-oss-20b",
        GROQ_MODEL="openai/gpt-oss-120b",
        logger=FakeLogger(),
        MOODS={"optimist": {"prompt": "prompt"}},
    )
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "test-key",
        "OPTIMIST_DEEPSEEK_BASE_URL": "https://api.deepseek.com",
    })
    runtime = OptimistV3Runtime(config, FakeProvider())
    runtime.install(app, gm)

    deltas = []
    stop_event = asyncio.Event()

    async def on_delta(piece):
        deltas.append(piece)

    answer = asyncio.run(gm.groq_chat(
        app,
        gm.LEGACY_DIALOGUE_MODEL,
        "system prompt",
        "Привет",
        300,
        0.7,
        reasoning=False,
        on_delta=on_delta,
        stop_event=stop_event,
    ))
    assert answer == "Живой ответ"
    assert deltas == ["Живой ", "ответ"]
    assert fallback_calls == []


def test_deepseek_failure_returns_none_so_existing_groq_chain_can_fallback():
    class FakeLogger:
        def info(self, *args, **kwargs):
            pass

        def warning(self, *args, **kwargs):
            pass

    class BrokenProvider:
        async def complete(self, *args, **kwargs):
            raise DeepSeekError("HTTP 503", status=503)

        async def probe(self):
            raise DeepSeekError("HTTP 503", status=503)

    async def old_groq_chat(*args, **kwargs):
        return "Groq fallback"

    gm = SimpleNamespace(
        groq_chat=old_groq_chat,
        LEGACY_DIALOGUE_MODEL="qwen/qwen3.6-27b",
        GROUP_GROQ_FALLBACK_MODEL="openai/gpt-oss-120b",
        AI_DIAGNOSTICS={
            "startup_ready": False,
            "startup_detail": "not checked",
            "last_status": None,
            "last_error": "",
        },
        REQUIRE_GROQ_READY=True,
        MOODS={"optimist": {"prompt": "prompt"}},
        _set_ai_diag=lambda *args: None,
    )
    app = SimpleNamespace(
        GROQ_API_KEY="groq-key",
        GROQ_FAST_MODEL="openai/gpt-oss-20b",
        GROQ_MODEL="openai/gpt-oss-120b",
        logger=FakeLogger(),
        MOODS={"optimist": {"prompt": "prompt"}},
    )
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "test-key",
        "OPTIMIST_DEEPSEEK_BASE_URL": "https://api.deepseek.com",
    })
    runtime = OptimistV3Runtime(config, BrokenProvider())
    runtime.install(app, gm)

    answer = asyncio.run(gm.groq_chat(
        app, gm.LEGACY_DIALOGUE_MODEL, "system", "hello", 100, 0.7
    ))
    assert answer is None

def test_optimist_noir_is_distinct_and_not_a_poem_generator():
    prompt = build_system_prompt(
        mood_key="optimist_noir",
        user_name="Алекс",
        context="Лена: сегодня опять дождь.",
    )
    assert "Optimist Noir" in prompt
    assert "Текущий режим: optimist_noir (Optimist Noir)" in prompt
    assert "харизматичный, чуть загадочный" in prompt
    assert "исполнитель романтичных песен и эмоционального рэпа" in prompt
    assert "привык идти один" in prompt
    assert "обычные подколы, приветствия и бытовые вопросы не превращай в поэзию" in prompt
    assert "Если пользователь спрашивает" in prompt
    assert "предыдущие реплики Optimist Bot" in prompt
    assert "не копируй" in prompt
    assert "Лена: сегодня опять дождь." in prompt


def test_short_banter_uses_natural_comeback_not_random_metaphor():
    prompt = build_system_prompt(
        mood_key="optimist",
        user_name="Вася",
        context="Вася: Петушок",
    )
    assert "воспринимай это как социальный сигнал, а не как загадку" in prompt
    assert "Отвечай коротко и естественно" in prompt
    assert "случайные метафоры" in prompt
    assert "Текущий собеседник: Вася" in prompt
    assert "не начинай каждый ответ с обязательного @упоминания" in prompt


def test_noir_keeps_its_voice_without_turning_banter_into_poetry():
    prompt = build_system_prompt(
        mood_key="optimist_noir",
        user_name="Вася",
        context="Вася: Петушок",
    )
    assert "Optimist Noir" in prompt
    assert "харизматичный" in prompt
    assert "обычные подколы, приветствия и бытовые вопросы не превращай в поэзию" in prompt
    assert "воспринимай это как социальный сигнал" in prompt


def test_investor_genius_personality_keeps_financial_risk_analysis():
    prompt = build_system_prompt(
        mood_key="investor_genius",
        user_name="Алекс",
        context="Обсуждаем проект с ежедневными выплатами.",
    )
    assert "специалист по финансовым схемам и пирамидам" in prompt
    assert "денежный поток" in prompt
    assert "Не рекламируй схему" in prompt



def test_selected_personality_changes_delivery_not_conversation_topic():
    humor = build_system_prompt(
        mood_key="humor",
        user_name="Вася",
        context="Вася: Какой сегодня курс?",
        legacy_mode_prompt="Ты — остроумный приятель.",
    )
    pessimist = build_system_prompt(
        mood_key="pessimist",
        user_name="Вася",
        context="Вася: Какой сегодня курс?",
    )
    assert "способ подачи, а не тема разговора" in humor
    assert "не превращай каждый ответ в стендап" in humor
    assert "здоровый скепсис" in pessimist
    assert "не ищи негатив там, где его нет" in pessimist
    assert "Какой сегодня курс?" in humor
    assert "Дополнительные поведенческие ориентиры" in humor
    assert "не задают отдельную тему разговора" in humor



def test_deepseek_interactive_defaults_are_bounded():
    config = DeepSeekConfig.from_env({"OPTIMIST_DEEPSEEK_API_KEY": "test-key"})
    assert config.timeout_seconds == 18
    assert config.retry_attempts == 0


def test_deepseek_timeout_is_not_retried_even_when_status_retries_are_enabled(monkeypatch):
    from optimist_v3 import deepseek as deepseek_module

    calls = {"count": 0}

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            calls["count"] += 1
            raise asyncio.TimeoutError()

    monkeypatch.setattr(
        deepseek_module.aiohttp,
        "ClientSession",
        lambda **kwargs: FakeSession(),
    )
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "test-key",
        "OPTIMIST_DEEPSEEK_RETRIES": "1",
        "OPTIMIST_DEEPSEEK_TIMEOUT": "9",
    })
    provider = DeepSeekProvider(config)

    with pytest.raises(DeepSeekError):
        asyncio.run(provider.complete("system", "hello"))

    assert calls["count"] == 1
    assert provider.last_error == "TimeoutError"


def test_failed_deepseek_stream_is_not_replayed_and_enters_cooldown():
    class FakeLogger:
        def info(self, *args, **kwargs):
            pass

        def warning(self, *args, **kwargs):
            pass

    class BrokenStreamProvider:
        def __init__(self):
            self.stream_calls = 0
            self.complete_calls = 0

        async def complete_stream(self, *args, **kwargs):
            self.stream_calls += 1
            raise DeepSeekError("TimeoutError")

        async def complete(self, *args, **kwargs):
            self.complete_calls += 1
            raise AssertionError("a failed stream must not be replayed as complete()")

    async def old_groq_chat(*args, **kwargs):
        return "Groq fallback"

    gm = SimpleNamespace(
        groq_chat=old_groq_chat,
        LEGACY_DIALOGUE_MODEL="legacy-model",
        GROUP_GROQ_FALLBACK_MODEL="openai/gpt-oss-120b",
        AI_DIAGNOSTICS={
            "startup_ready": False,
            "startup_detail": "not checked",
            "last_status": None,
            "last_error": "",
        },
        REQUIRE_GROQ_READY=True,
        MOODS={"optimist": {"prompt": "prompt"}},
        _set_ai_diag=lambda *args: None,
    )
    app = SimpleNamespace(
        GROQ_API_KEY=None,
        GROQ_FAST_MODEL="openai/gpt-oss-20b",
        GROQ_MODEL="openai/gpt-oss-120b",
        logger=FakeLogger(),
        MOODS={"optimist": {"prompt": "prompt"}},
    )
    config = DeepSeekConfig.from_env({"OPTIMIST_DEEPSEEK_API_KEY": "test-key"})
    provider = BrokenStreamProvider()
    runtime = OptimistV3Runtime(config, provider)
    runtime.install(app, gm)

    async def on_delta(piece):
        pass

    async def run_twice():
        first = await gm.groq_chat(
            app, gm.LEGACY_DIALOGUE_MODEL, "system", "hello", 100, 0.7,
            on_delta=on_delta,
        )
        second = await gm.groq_chat(
            app, gm.LEGACY_DIALOGUE_MODEL, "system", "hello again", 100, 0.7,
            on_delta=on_delta,
        )
        return first, second

    first, second = asyncio.run(run_twice())
    assert first is None
    assert second is None
    assert provider.stream_calls == 1
    assert provider.complete_calls == 0
    assert runtime._primary_cooldown_until > 0


def test_provider_fallback_runner_enforces_a_total_deadline():
    from optimist_ai_runtime import run_with_budget

    class FakeLogger:
        def info(self, *args, **kwargs):
            pass

        def warning(self, *args, **kwargs):
            pass

    async def slow_provider():
        await asyncio.sleep(0.1)
        return "too late"

    async def run():
        loop = asyncio.get_running_loop()
        return await run_with_budget(
            "slow provider",
            slow_provider,
            deadline=loop.time() + 0.01,
            timeout_seconds=1,
            logger=FakeLogger(),
        )

    assert asyncio.run(run()) is None


def test_gemini_diagnostics_parse_full_catalog_and_probe_real_inference(monkeypatch):
    import json
    import optimist_ai_runtime

    catalog = {
        "models": [{"name": f"models/retired-model-{index}"} for index in range(40)]
        + [
            {"name": "models/gemini-3.8-flash"},
            {"name": "models/gemini-nano-banana-3"},
        ]
    }
    catalog_body = json.dumps(catalog)
    assert len(catalog_body) > 500

    class FakeResponse:
        def __init__(self, status, body):
            self.status = status
            self.body = body

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def text(self):
            return self.body

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def get(self, *args, **kwargs):
            return FakeResponse(200, catalog_body)

        def post(self, *args, **kwargs):
            return FakeResponse(
                200,
                json.dumps({
                    "candidates": [{
                        "content": {"parts": [{"text": "OK"}]}
                    }]
                }),
            )

    monkeypatch.setattr(
        optimist_ai_runtime.aiohttp,
        "ClientSession",
        lambda: FakeSession(),
    )
    app = SimpleNamespace(
        GROQ_API_KEY=None,
        GEMINI_API_KEY="test-key",
        GEMINI_MODEL="gemini-3.8-flash",
        GEMINI_IMAGE_MODEL="gemini-nano-banana-3",
        OPENROUTER_API_KEY=None,
        GITHUB_MODELS_TOKEN=None,
    )

    result = asyncio.run(optimist_ai_runtime.probe_apis(app))
    assert result["Gemini catalogue"]["ok"] is True
    assert "text=listed" in result["Gemini catalogue"]["detail"]
    assert "image=listed" in result["Gemini catalogue"]["detail"]
    assert result["Gemini inference"]["ok"] is True
    assert result["Gemini inference"]["status"] == 200
