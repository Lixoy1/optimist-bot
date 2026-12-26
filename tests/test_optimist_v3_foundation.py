import json
import os

os.environ.setdefault("TG_TOKEN", "123456789:" + "A" * 35)

from optimist_bot_complete_final import is_silence_command
from optimist_v3.memory_scopes import (
    MemoryAccessContext,
    MemoryFragment,
    select_authorized_memory,
)
from optimist_v3.personas import (
    PERSONAS,
    get_persona,
    resolve_persona_id,
)
from optimist_v3.prompt_builder import PromptRequest, build_messages
from optimist_v3.deepseek_adapter import (
    DeepSeekAdapter,
    DeepSeekConfig,
    ProviderConfigurationError,
    ProviderRequestError,
)


def _access(chat_type="group", chat_id=-100, user_id=7, owner_user_id=7, allow_owner_creative=False):
    return MemoryAccessContext(
        chat_id=chat_id,
        chat_type=chat_type,
        user_id=user_id,
        owner_user_id=owner_user_id,
        allow_owner_creative=allow_owner_creative,
    )


def test_persona_registry_contains_six_distinct_profiles():
    assert set(PERSONAS) == {
        "optimist",
        "pessimist",
        "humor",
        "mafia_host",
        "pyramid_specialist",
        "optimist_noir",
    }
    assert len({profile.system_identity for profile in PERSONAS.values()}) == 6


def test_legacy_persona_ids_resolve_without_losing_compatibility():
    assert resolve_persona_id("mafioso") == "mafia_host"
    assert resolve_persona_id("investor_genius") == "pyramid_specialist"
    assert get_persona("noir").id == "optimist_noir"
    assert resolve_persona_id("unknown-mode") == "optimist"


def test_group_context_never_includes_private_or_owner_creative_memory():
    fragments = [
        MemoryFragment("group_shared", "Обсуждение в этой группе", chat_id=-100),
        MemoryFragment("conversation_local", "История этой беседы", chat_id=-100),
        MemoryFragment("user_private", "Личная заметка владельца", user_id=7),
        MemoryFragment("owner_creative", "Черновик песни", user_id=7),
        MemoryFragment("group_shared", "Чужая группа", chat_id=-200),
    ]
    selected = select_authorized_memory(fragments, _access())
    assert [item.text for item in selected] == [
        "Обсуждение в этой группе",
        "История этой беседы",
    ]


def test_owner_creative_memory_is_private_owner_only_and_opt_in():
    fragment = MemoryFragment(
        "owner_creative",
        "Авторский куплет",
        user_id=7,
        source="creative_archive",
    )
    private_without_permission = select_authorized_memory(
        [fragment],
        _access(chat_type="private", chat_id=7, user_id=7),
    )
    owner_private = select_authorized_memory(
        [fragment],
        _access(
            chat_type="private",
            chat_id=7,
            user_id=7,
            owner_user_id=7,
            allow_owner_creative=True,
        ),
    )
    other_user_private = select_authorized_memory(
        [fragment],
        _access(
            chat_type="private",
            chat_id=8,
            user_id=8,
            owner_user_id=7,
            allow_owner_creative=True,
        ),
    )
    owner_in_group = select_authorized_memory(
        [fragment],
        _access(
            chat_type="group",
            chat_id=-100,
            user_id=7,
            owner_user_id=7,
            allow_owner_creative=True,
        ),
    )

    assert private_without_permission == ()
    assert [item.text for item in owner_private] == ["Авторский куплет"]
    assert other_user_private == ()
    assert owner_in_group == ()


def test_user_private_memory_only_appears_in_its_owners_private_chat():
    fragment = MemoryFragment("user_private", "Личная настройка", user_id=7)
    own_private = select_authorized_memory(
        [fragment],
        _access(chat_type="private", chat_id=7, user_id=7),
    )
    other_private = select_authorized_memory(
        [fragment],
        _access(chat_type="private", chat_id=8, user_id=8),
    )
    group = select_authorized_memory([fragment], _access())

    assert [item.text for item in own_private] == ["Личная настройка"]
    assert other_private == ()
    assert group == ()


def test_memory_budget_is_enforced_after_access_check():
    fragments = [
        MemoryFragment("group_shared", "12345", chat_id=-100),
        MemoryFragment("group_shared", "67890", chat_id=-100),
    ]
    selected = select_authorized_memory(fragments, _access(), max_chars=7)
    assert "".join(item.text for item in selected) == "1234567"


def test_prompt_builder_uses_persona_task_and_only_authorized_memory():
    request = PromptRequest(
        persona_id="optimist_noir",
        task_id="rhyme",
        current_text="Подбери рифму к строке",
        access=_access(
            chat_type="private",
            chat_id=7,
            user_id=7,
            owner_user_id=7,
            allow_owner_creative=True,
        ),
        memory_fragments=[
            MemoryFragment("owner_creative", "Текст моего черновика", user_id=7),
            MemoryFragment("group_shared", "Секрет чужой группы", chat_id=-200),
        ],
    )
    messages = build_messages(request)
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert "Optimist Noir" in messages[0]["content"]
    assert "ударений" in messages[0]["content"]
    payload = json.loads(messages[1]["content"])
    assert payload["current_message"] == "Подбери рифму к строке"
    assert payload["authorized_context_data"][0]["text"] == "Текст моего черновика"
    assert "Секрет чужой группы" not in messages[1]["content"]


def test_pyramid_and_mafia_task_contracts_are_explicit():
    pyramid = build_messages(
        PromptRequest(
            persona_id="investor_genius",
            task_id="pyramid_analysis",
            current_text="Проверь схему",
            access=_access(),
        )
    )
    mafia = build_messages(
        PromptRequest(
            persona_id="mafioso",
            task_id="mafia_narration",
            current_text="Начни ночь",
            access=_access(),
        )
    )
    assert "не обещай доход" in pyramid[0]["content"].lower()
    assert "не придумывай состояние партии" in mafia[0]["content"].lower()



def test_silence_parser_requires_an_explicit_command():
    assert is_silence_command("тихо")
    assert is_silence_command("Оптимист, помолчи на 15 минут")
    assert is_silence_command("молчи 30")
    assert not is_silence_command("почему все молчат?")
    assert not is_silence_command("в комнате тихо")
    assert not is_silence_command("мне нравится тихая музыка")



class _FakeResponse:
    def __init__(self, status=200, payload=None):
        self.status = status
        self.payload = payload or {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def json(self, content_type=None):
        return self.payload


class _FakeSession:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return self.response

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        return self.response


def _provider_config():
    return DeepSeekConfig.from_env({
        "OPTIMIST_DEEPSEEK_API_KEY": "optimist-test-secret",
        "OPTIMIST_DEEPSEEK_BASE_URL": "https://ai.starimg.ru/v1",
        "OPTIMIST_DEEPSEEK_MODEL": "test/model-id",
    })


def test_deepseek_config_requires_optimist_specific_key_and_explicit_model():
    try:
        DeepSeekConfig.from_env({
            "DEEPSEEK_API_KEY": "nocturne-key-must-not-be-read",
            "DEEPSEEK_MODEL": "unrelated-model",
        })
    except ProviderConfigurationError as exc:
        assert "OPTIMIST_DEEPSEEK_API_KEY" in str(exc)
    else:
        raise AssertionError("Optimist must not fall back to generic/NOCTURNE key names")


def test_deepseek_config_never_prints_api_key_and_requires_https():
    config = _provider_config()
    assert "optimist-test-secret" not in repr(config)
    try:
        DeepSeekConfig.from_env({
            "OPTIMIST_DEEPSEEK_API_KEY": "test",
            "OPTIMIST_DEEPSEEK_MODEL": "model",
            "OPTIMIST_DEEPSEEK_BASE_URL": "http://provider.example/v1",
        })
    except ProviderConfigurationError as exc:
        assert "HTTPS" in str(exc)
    else:
        raise AssertionError("Non-HTTPS provider URL must be rejected")


def test_deepseek_model_discovery_returns_ids_without_completion():
    session = _FakeSession(_FakeResponse(payload={
        "data": [{"id": "deepseek-v4.1-flash-1214"}, {"id": "another-model"}]
    }))
    adapter = DeepSeekAdapter(_provider_config())
    import asyncio
    models = asyncio.run(adapter.list_models(session))
    assert models == ("deepseek-v4.1-flash-1214", "another-model")
    assert len(session.calls) == 1
    assert session.calls[0][0] == "GET"
    assert session.calls[0][1] == "https://ai.starimg.ru/v1/models"


def test_deepseek_completion_parses_text_and_usage_and_uses_configured_model():
    session = _FakeSession(_FakeResponse(payload={
        "choices": [{"message": {"content": "  Добрый вечер.  "}}],
        "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28},
    }))
    adapter = DeepSeekAdapter(_provider_config())
    import asyncio
    result = asyncio.run(adapter.complete(
        session,
        [{"role": "system", "content": "Ты Optimist."}, {"role": "user", "content": "Привет"}],
        max_tokens=300,
        temperature=0.75,
    ))
    assert result.text == "Добрый вечер."
    assert result.model == "test/model-id"
    assert result.usage.total_tokens == 28
    assert len(session.calls) == 1
    method, url, kwargs = session.calls[0]
    assert method == "POST"
    assert url.endswith("/chat/completions")
    assert kwargs["json"]["model"] == "test/model-id"
    assert kwargs["json"]["stream"] is False
    assert kwargs["headers"]["Authorization"] == "Bearer optimist-test-secret"
    assert kwargs["allow_redirects"] is False


def test_deepseek_completion_supports_text_part_arrays():
    session = _FakeSession(_FakeResponse(payload={
        "choices": [{
            "message": {
                "content": [{"type": "text", "text": "Первая строка"}, {"text": "Вторая строка"}]
            }
        }]
    }))
    adapter = DeepSeekAdapter(_provider_config())
    import asyncio
    result = asyncio.run(adapter.complete(
        session,
        [{"role": "user", "content": "Сделай красиво"}],
    ))
    assert result.text == "Первая строка\nВторая строка"


def test_deepseek_http_errors_are_sanitized_and_not_retried():
    session = _FakeSession(_FakeResponse(
        status=401,
        payload={"error": "secret prompt and credential details"},
    ))
    adapter = DeepSeekAdapter(_provider_config())
    import asyncio
    try:
        asyncio.run(adapter.complete(session, [{"role": "user", "content": "Hello"}]))
    except ProviderRequestError as exc:
        assert "401" in str(exc)
        assert "secret prompt" not in str(exc)
    else:
        raise AssertionError("Non-200 response must fail")
    assert len(session.calls) == 1


def test_deepseek_completion_validates_request_before_network_call():
    session = _FakeSession(_FakeResponse(payload={}))
    adapter = DeepSeekAdapter(_provider_config())
    import asyncio
    for invalid_messages in ([], [{"role": "tool", "content": "not allowed"}]):
        try:
            asyncio.run(adapter.complete(session, invalid_messages))
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid messages must fail before network call")
    assert session.calls == []
