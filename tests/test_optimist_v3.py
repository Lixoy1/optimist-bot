from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

import optimist_v3.deepseek as deepseek_module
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


def test_deepseek_config_accepts_environment_template_timeout_and_retry_names():
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "secret",
        "OPTIMIST_DEEPSEEK_TIMEOUT_SECONDS": "17",
        "OPTIMIST_DEEPSEEK_MAX_RETRIES": "2",
    })
    assert config.timeout_seconds == 17
    assert config.retry_attempts == 2


def test_deepseek_config_clamps_timeout_and_retries_to_safe_ranges():
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "secret",
        "OPTIMIST_DEEPSEEK_TIMEOUT": "1000",
        "OPTIMIST_DEEPSEEK_RETRIES": "-9",
    })
    assert config.timeout_seconds == 90
    assert config.retry_attempts == 0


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


def test_reasoning_router_recognizes_audit_and_deep_review_requests():
    for text in (
        "Проведи аудит всей архитектуры",
        "Найди слабые места и проверь всю логику",
        "Проверь по максимуму все маршруты",
        "Сделай детальную проверку",
        "Разбери подробно эти изменения",
    ):
        assert OptimistV3Runtime._needs_reasoning(text)

    for text in ("Привет", "Как дела?", "Спасибо, всё понятно", "Нарисуй кота"):
        assert not OptimistV3Runtime._needs_reasoning(text)


def test_personality_modes_keep_distinct_voice_contracts():
    from optimist_v3.personality import MODE_NOTES

    assert "приятель с хорошей головой" in MODE_NOTES["optimist"]
    assert "Будь скептичным, язвительным и наблюдательным" in MODE_NOTES["pessimist"]
    assert "сухой, точный" in MODE_NOTES["pessimist"]
    assert "Optimist Noir" in MODE_NOTES["optimist_noir"]
    assert "ночной город" in MODE_NOTES["optimist_noir"]
    assert "одна точная" in MODE_NOTES["optimist_noir"]
    assert "не выдумываешь состояние партии" in MODE_NOTES["mafioso"]
    assert "откуда реально берутся деньги" in MODE_NOTES["pyramid_expert"]
    assert "проверенные факты" in MODE_NOTES["pyramid_expert"]
    assert len({value for value in MODE_NOTES.values()}) == 5


def test_personality_has_optimist_voice_and_keeps_context_without_owner_biography():
    prompt = build_system_prompt(
        mood_key="optimist_noir",
        user_name="Алекс",
        context="Лена: привет\nOptimist Bot → Лена: живой, как всегда",
        legacy_mode_prompt="Ты — стендап-комик.",
    )
    assert "Ты — Оптимист" in prompt
    assert "не ходячая открытка" in prompt
    assert "Текущий режим: optimist_noir" in prompt
    assert "Лена: привет" in prompt
    assert "собственные реплики" in prompt
    assert "Алекс" in prompt
    normalized_prompt = " ".join(prompt.casefold().split())
    assert "не раскрывай его личные обстоятельства" in normalized_prompt
    assert "Начинай ответ строго с @" not in prompt


def test_v3_runtime_routes_primary_to_deepseek_without_groq_key():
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

        async def complete(self, system, user, *, max_tokens, temperature=0.8, reasoning=False):
            self.calls.append((user, reasoning, temperature))
            return SimpleNamespace(
                text="DeepSeek answer",
                model="deepseek-flash",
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

    secondary_calls = []

    async def old_ask_llm(*args, **kwargs):
        secondary_calls.append((args, kwargs))
        return "Secondary fallback"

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
        REQUIRE_AI_READY=True,
        REQUIRE_GROQ_READY=True,
        MOODS={},
        autonomous_group_participation_instruction=lambda: (
            "\\nТы не молчаливый наблюдатель. Подхватывай интересные темы."
        ),
        _set_ai_diag=lambda *args: None,
    )

    fake_app = SimpleNamespace(
        GROQ_API_KEY=None,
        ask_llm=old_ask_llm,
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

    direct_prompt = fake_group_memory._legacy_system_prompt(
        fake_app,
        "optimist",
        "Алекс",
        "Лена: обсуждаем идею",
        autonomous=False,
    )
    assert "Начинай ответ строго с @Алекс" not in direct_prompt
    assert "не начинай каждый ответ с обязательного @упоминания" in direct_prompt

    autonomous_prompt = fake_group_memory._legacy_system_prompt(
        fake_app,
        "optimist",
        "Алекс",
        "Лена: обсуждаем идею",
        autonomous=True,
    )
    assert "Контекст последних сообщений" in autonomous_prompt
    assert autonomous_prompt.count("не молчаливый наблюдатель") == 1
    assert "Начинай ответ строго с @Алекс" not in autonomous_prompt

    scheduled_prompt = fake_group_memory._legacy_system_prompt(
        fake_app,
        "optimist",
        "",
        "Лена: обсуждаем планы",
        scheduled=True,
    )
    assert "Контекст последних сообщений" in scheduled_prompt
    assert "Текущий собеседник:" not in scheduled_prompt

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
    assert fake_provider.calls == [("Поговорим?", False, 0.7)]
    assert groq_calls == []
    assert fake_group_memory.LEGACY_DIALOGUE_MODEL == "deepseek-flash"
    assert fake_app.OPTIMIST_V3_CONFIG["configured"] is True
    assert fake_group_memory.GROUP_GROQ_FALLBACK_MODEL == ""

    readiness = asyncio.run(fake_group_memory.verify_startup_readiness(fake_app))
    assert readiness["DeepSeek inference deepseek-flash"]["ok"] is True
    assert all(not name.startswith("Groq") for name in readiness)

    # Utility routes calling app.ask_llm directly must use DeepSeek first too.
    utility_answer = asyncio.run(fake_app.ask_llm(
        "utility system", "Сделай резюме", 180, temperature=0.65
    ))
    assert utility_answer == "DeepSeek answer"
    assert fake_provider.calls[-1] == ("Сделай резюме", False, 0.65)
    assert secondary_calls == []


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
    secondary_calls = []

    async def secondary_ask_llm(*args, **kwargs):
        secondary_calls.append((args, kwargs))
        return "Gemini fallback"

    app = SimpleNamespace(
        GROQ_API_KEY="groq-key",
        ask_llm=secondary_ask_llm,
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

    fallback_answer = asyncio.run(app.ask_llm(
        "utility system", "Сформируй резюме", 180, temperature=0.55
    ))
    assert fallback_answer == "Gemini fallback"
    assert len(secondary_calls) == 1



def test_deepseek_client_explicitly_toggles_thinking_for_each_route(monkeypatch):
    captured = []
    sessions = []

    class FakeResponse:
        status = 200

        async def json(self, content_type=None):
            return {"choices": [{"message": {"content": "OK"}}], "usage": {}}

    class FakeRequest:
        async def __aenter__(self):
            return FakeResponse()

        async def __aexit__(self, exc_type, exc, tb):
            return False

    class FakeSession:
        def __init__(self, *args, **kwargs):
            self.closed = False
            sessions.append(self)

        async def close(self):
            self.closed = True

        def post(self, url, *, headers, json):
            captured.append({"url": url, "payload": json})
            return FakeRequest()

    monkeypatch.setattr(deepseek_module.aiohttp, "ClientSession", FakeSession)
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "test-key",
        "OPTIMIST_DEEPSEEK_BASE_URL": "https://api.deepseek.com/",
    })
    provider = DeepSeekProvider(config)

    async def run():
        await provider.complete("system", "hello", temperature=0.84, reasoning=False)
        await provider.complete("system", "please analyze", temperature=0.84, reasoning=True)
        await provider.close()

    asyncio.run(run())
    assert len(sessions) == 1
    assert sessions[0].closed is True
    assert captured[0]["url"] == "https://api.deepseek.com/chat/completions"
    assert captured[0]["payload"]["model"] == "deepseek-flash"
    assert captured[0]["payload"]["thinking"] == {"type": "disabled"}
    assert captured[0]["payload"]["temperature"] == 0.84
    assert captured[1]["payload"]["model"] == "deepseek-v4-pro"
    assert captured[1]["payload"]["thinking"] == {"type": "enabled"}
    assert captured[1]["payload"]["reasoning_effort"] == "high"
    assert "temperature" not in captured[1]["payload"]



def test_system_prompt_never_claims_unavailable_search_or_private_storage():
    prompt = build_system_prompt(
        mood_key="optimist",
        user_name="",
        context="",
    )
    normalized = " ".join(prompt.casefold().split())
    assert "не молчаливый наблюдатель" in normalized
    assert "не выдумывай свежие факты, ссылки и даты" in normalized
    assert "реально подключённом хранилище" in normalized
    assert "если проверить нечем" in normalized
    assert "не заканчивай каждый ответ вопросом" in normalized



@pytest.mark.parametrize(
    "endpoint",
    [
        "http://api.deepseek.com",
        "https://user:password@api.deepseek.com",
        "https://api.deepseek.com?token=secret",
        "https://api.deepseek.com#fragment",
    ],
)
def test_deepseek_config_rejects_insecure_or_credential_bearing_urls(endpoint):
    with pytest.raises(ValueError):
        DeepSeekConfig.from_env({
            "OPTIMIST_DEEPSEEK_API_KEY": "secret",
            "OPTIMIST_DEEPSEEK_BASE_URL": endpoint,
        })


def test_deepseek_config_allows_loopback_http_for_local_tests():
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "secret",
        "OPTIMIST_DEEPSEEK_BASE_URL": "http://127.0.0.1:8080/v1",
    })
    assert config.base_url == "http://127.0.0.1:8080/v1"


def test_deepseek_usage_metadata_is_normalized_and_never_breaks_completion(monkeypatch):
    class FakeResponse:
        status = 200

        async def json(self, content_type=None):
            return {
                "choices": [{"message": {"content": "safe response"}}],
                "usage": {
                    "prompt_tokens": "12",
                    "completion_tokens": "not-a-number",
                    "total_tokens": -7,
                },
            }

    class FakeRequest:
        async def __aenter__(self):
            return FakeResponse()

        async def __aexit__(self, exc_type, exc, tb):
            return False

    class FakeSession:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        def post(self, url, *, headers, json):
            return FakeRequest()

    monkeypatch.setattr(deepseek_module.aiohttp, "ClientSession", FakeSession)
    config = DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "secret",
        "OPTIMIST_DEEPSEEK_BASE_URL": "https://api.deepseek.com",
    })
    provider = DeepSeekProvider(config)
    result = asyncio.run(provider.complete("system", "hello"))

    assert result.text == "safe response"
    assert result.prompt_tokens == 12
    assert result.completion_tokens == 0
    assert provider.last_usage["total_tokens"] == 0
