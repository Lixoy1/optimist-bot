import asyncio
import json
import os

os.environ.setdefault("TG_TOKEN", "123456789:" + "A" * 35)

import optimist_bot_complete_final as legacy_app
from optimist_bot_complete_final import is_silence_command
from optimist_v3.feature_registry import (
    FEATURES,
    FeatureAccess,
    command_catalog,
    is_feature_available,
    menu_categories,
    visible_features,
)
from optimist_v3.memory_scopes import (
    MemoryAccessContext,
    MemoryFragment,
    select_authorized_memory,
)
from optimist_v3.permissions import (
    authorize_settings_chat,
    can_access_owner_creative,
)
from optimist_v3.personas import (
    PERSONAS,
    get_persona,
    resolve_persona_id,
)
from optimist_v3.prompt_builder import PromptRequest, build_messages
from optimist_v3.ai_service import (
    OptimistAIService,
    OptimistAIBudgetExceeded,
)
from optimist_v3.activity_policy import (
    ActivityEvent,
    ActivityLedger,
    ActivitySettings,
    choose_proactive_action,
)
from optimist_v3.telegram_auth import (
    TelegramInitDataError,
    verify_init_data,
    verify_optimist_init_data,
)
from optimist_v3.token_budget import (
    TokenBudgetConfig,
    TokenBudgetGuard,
    utc_month_start_timestamp,
)
from optimist_v3.runtime_paths import RuntimePathError, resolve_settings_path
from optimist_v3.storage import (
    LegacyImportError,
    SQLiteStore,
)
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
    def __init__(self, response=None, *, get_response=None, post_response=None):
        self.response = response
        self.get_response = get_response or response
        self.post_response = post_response or response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append(("POST", url, kwargs))
        return self.post_response

    def get(self, url, **kwargs):
        self.calls.append(("GET", url, kwargs))
        return self.get_response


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
    session = _FakeSession(
        get_response=_FakeResponse(payload={"data": [{"id": "test/model-id"}]}),
        post_response=_FakeResponse(payload={
            "choices": [{"message": {"content": "  Добрый вечер.  "}}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28},
        }),
    )
    adapter = DeepSeekAdapter(_provider_config())
    import asyncio
    asyncio.run(adapter.verify_model_available(session))
    result = asyncio.run(adapter.complete(
        session,
        [{"role": "system", "content": "Ты Optimist."}, {"role": "user", "content": "Привет"}],
        max_tokens=300,
        temperature=0.75,
    ))
    assert result.text == "Добрый вечер."
    assert result.model == "test/model-id"
    assert result.usage.total_tokens == 28
    assert len(session.calls) == 2
    assert session.calls[0][0] == "GET"
    method, url, kwargs = session.calls[1]
    assert method == "POST"
    assert url.endswith("/chat/completions")
    assert kwargs["json"]["model"] == "test/model-id"
    assert kwargs["json"]["stream"] is False
    assert kwargs["headers"]["Authorization"] == "Bearer optimist-test-secret"
    assert kwargs["allow_redirects"] is False


def test_deepseek_completion_supports_text_part_arrays():
    session = _FakeSession(
        get_response=_FakeResponse(payload={"data": [{"id": "test/model-id"}]}),
        post_response=_FakeResponse(payload={
            "choices": [{
                "message": {
                    "content": [{"type": "text", "text": "Первая строка"}, {"text": "Вторая строка"}]
                }
            }]
        }),
    )
    adapter = DeepSeekAdapter(_provider_config())
    import asyncio
    asyncio.run(adapter.verify_model_available(session))
    result = asyncio.run(adapter.complete(
        session,
        [{"role": "user", "content": "Сделай красиво"}],
    ))
    assert result.text == "Первая строка\nВторая строка"


def test_deepseek_http_errors_are_sanitized_and_not_retried():
    session = _FakeSession(
        get_response=_FakeResponse(payload={"data": [{"id": "test/model-id"}]}),
        post_response=_FakeResponse(
            status=401,
            payload={"error": "secret prompt and credential details"},
        ),
    )
    adapter = DeepSeekAdapter(_provider_config())
    import asyncio
    asyncio.run(adapter.verify_model_available(session))
    try:
        asyncio.run(adapter.complete(session, [{"role": "user", "content": "Hello"}]))
    except ProviderRequestError as exc:
        assert "401" in str(exc)
        assert "secret prompt" not in str(exc)
    else:
        raise AssertionError("Non-200 response must fail")
    assert len(session.calls) == 2
    assert [call[0] for call in session.calls].count("POST") == 1


def test_deepseek_completion_validates_request_before_network_call():
    session = _FakeSession(
        get_response=_FakeResponse(payload={"data": [{"id": "test/model-id"}]}),
        post_response=_FakeResponse(payload={}),
    )
    adapter = DeepSeekAdapter(_provider_config())
    import asyncio
    asyncio.run(adapter.verify_model_available(session))
    for invalid_messages in ([], [{"role": "tool", "content": "not allowed"}]):
        try:
            asyncio.run(adapter.complete(session, invalid_messages))
        except ValueError:
            pass
        else:
            raise AssertionError("Invalid messages must fail before network call")
    assert [call[0] for call in session.calls] == ["GET"]



def test_sqlite_import_preserves_legacy_json_and_is_idempotent(tmp_path):
    import json

    legacy_data = {
        "chat_settings": {
            "-100": {
                "mood": "mafioso",
                "assistant_memory": [{"text": "old bot reply", "ts": 2}],
                "unknown_future_setting": {"keep": True},
            }
        },
        "chat_stats": {
            "-100": {
                "total_messages": 2,
                "participants": [7, 8],
                "messages": [
                    {"user_id": 7, "user": "A", "text": "first", "ts": 1.0},
                    {"user_id": 8, "user": "B", "text": "second", "ts": 2.0},
                ],
                "daily_messages": {"2026-12-26": 2},
                "weekly_messages": {"52": 2},
            }
        },
        "chat_stickers": {
            "-100": [{"file_id": "sticker-1", "emoji": "😂", "set_name": "test_set"}]
        },
    }
    legacy_path = tmp_path / "legacy.json"
    original_text = json.dumps(legacy_data, ensure_ascii=False)
    legacy_path.write_text(original_text, encoding="utf-8")

    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    first = store.import_legacy_json(legacy_path)
    second = store.import_legacy_json(legacy_path)

    assert first.chat_settings == 1
    assert first.chat_stats == 1
    assert first.message_events == 2
    assert first.sticker_assets == 1
    assert second.message_events == 2
    assert store.row_counts()["message_events"] == 2
    assert store.row_counts()["sticker_assets"] == 1
    assert store.get_chat_settings(-100)["unknown_future_setting"] == {"keep": True}
    assert store.get_chat_settings(-100)["assistant_memory"][0]["text"] == "old bot reply"
    assert store.get_chat_stats(-100)["participants"] == [7, 8]
    assert [m["text"] for m in store.get_recent_messages(-100)] == ["first", "second"]
    assert store.get_stickers(-100)[0]["file_id"] == "sticker-1"
    assert legacy_path.read_text(encoding="utf-8") == original_text
    assert store.schema_version == 1
    store.close()


def test_sqlite_rejects_malformed_legacy_json_without_creating_defaults(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{not-json", encoding="utf-8")
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    try:
        store.import_legacy_json(path)
    except LegacyImportError:
        pass
    else:
        raise AssertionError("Corrupt legacy JSON must not be silently imported")
    assert store.row_counts()["chat_settings"] == 0
    store.close()


def test_sqlite_chat_settings_and_stats_round_trip(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    store.save_chat_settings(-100, {
        "mood": "optimist",
        "nested": {"keep": [1, 2, 3]},
    })
    store.save_chat_stats(-100, {
        "total_messages": 4,
        "participants": {7, 8},
        "daily_messages": {"2026-12-26": 4},
    })
    assert store.get_chat_settings(-100)["nested"]["keep"] == [1, 2, 3]
    assert set(store.get_chat_stats(-100)["participants"]) == {7, 8}
    store.close()


def test_sqlite_memory_queries_are_scope_isolated(tmp_path):
    from optimist_v3.memory_scopes import MemoryAccessContext

    store = SQLiteStore(tmp_path / "optimist.sqlite3", owner_user_id=7)
    store.add_memory_item(
        scope="group_shared",
        chat_id=-100,
        actor_chat_id=-100,
        actor_chat_type="group",
        text="group fact",
    )
    store.add_memory_item(
        scope="conversation_local",
        chat_id=-100,
        actor_chat_id=-100,
        actor_chat_type="group",
        text="thread detail",
    )
    store.add_memory_item(
        scope="user_private",
        user_id=7,
        actor_user_id=7,
        actor_chat_id=7,
        actor_chat_type="private",
        text="private preference",
    )
    store.add_memory_item(
        scope="owner_creative",
        user_id=7,
        owner_user_id=7,
        actor_user_id=7,
        actor_chat_id=7,
        actor_chat_type="private",
        text="private lyrics",
    )

    group_context = MemoryAccessContext(
        chat_id=-100,
        chat_type="group",
        user_id=7,
        owner_user_id=7,
        allow_owner_creative=True,
    )
    group_memory = store.get_authorized_memory(group_context)
    assert {item.text for item in group_memory} == {"group fact", "thread detail"}

    owner_context = MemoryAccessContext(
        chat_id=7,
        chat_type="private",
        user_id=7,
        owner_user_id=7,
        allow_owner_creative=True,
    )
    owner_memory = store.get_authorized_memory(owner_context)
    assert {item.text for item in owner_memory} == {"private preference", "private lyrics"}

    other_user_context = MemoryAccessContext(
        chat_id=8,
        chat_type="private",
        user_id=8,
        owner_user_id=7,
        allow_owner_creative=True,
    )
    assert store.get_authorized_memory(other_user_context) == ()
    store.close()


def test_sqlite_rejects_invalid_memory_scope_and_owner_mismatch(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3", owner_user_id=7)
    try:
        store.add_memory_item(scope="group_shared", text="missing chat")
    except ValueError:
        pass
    else:
        raise AssertionError("Chat memory must have a chat id")

    try:
        store.add_memory_item(
            scope="owner_creative",
            user_id=8,
            owner_user_id=7,
            actor_user_id=8,
            actor_chat_id=8,
            actor_chat_type="private",
            text="not owner",
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Owner creative memory must belong to the owner")
    store.close()


def test_creative_archive_keeps_original_and_ai_suggestion_separate(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3", owner_user_id=7)
    store.add_creative_asset(
        asset_id="song-1",
        owner_user_id=7,
        title="Омут",
        project="Optimist Noir",
        kind="song",
        original_text="Исходный авторский текст",
        status="draft",
        tags=["ночь", "романтика"],
        actor_user_id=7,
    )
    store.add_creative_asset(
        asset_id="song-1-ai-1",
        owner_user_id=7,
        title="Омут — вариант строки",
        kind="lyric_variant",
        original_text="Предложение AI, не оригинал",
        asset_role="ai_suggestion",
        parent_asset_id="song-1",
        actor_user_id=7,
    )
    original = store.get_creative_asset("song-1", actor_user_id=7)
    suggestion = store.get_creative_asset("song-1-ai-1", actor_user_id=7)
    assert original["original_text"] == "Исходный авторский текст"
    assert suggestion["original_text"] == "Предложение AI, не оригинал"
    assert suggestion["parent_asset_id"] == "song-1"
    assert store.get_creative_asset("song-1", actor_user_id=8) is None
    assert len(store.list_creative_assets(actor_user_id=7)) == 2
    store.close()


def test_creative_suggestion_cannot_reference_another_owners_asset(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3", owner_user_id=7)
    store.add_creative_asset(
        asset_id="owner-7-song",
        owner_user_id=7,
        title="Original",
        kind="song",
        original_text="Text",
        actor_user_id=7,
    )
    try:
        store.add_creative_asset(
            asset_id="owner-8-variant",
            owner_user_id=8,
            actor_user_id=8,
            title="Variant",
            kind="song",
            original_text="Different text",
            asset_role="ai_suggestion",
            parent_asset_id="owner-7-song",
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Creative variants must not cross owner boundaries")
    store.close()


def test_usage_ledger_tracks_token_counts(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    store.add_usage_record(
        scope="owner_private",
        provider="starimg-deepseek",
        model="test-model",
        prompt_tokens=100,
        completion_tokens=40,
    )
    totals = store.usage_totals()
    assert totals == {
        "prompt_tokens": 100,
        "completion_tokens": 40,
        "total_tokens": 140,
    }
    store.close()


def test_sqlite_backup_is_readable_and_does_not_replace_live_store(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    store.save_chat_settings(-100, {"mood": "noir"})
    backup_path = store.backup_to(tmp_path / "backup.sqlite3")
    backup = SQLiteStore(backup_path)
    assert backup.get_chat_settings(-100) == {"mood": "noir"}
    assert store.get_chat_settings(-100) == {"mood": "noir"}
    backup.close()
    store.close()



def test_private_memory_and_creative_archive_reject_forged_actor_ids(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3", owner_user_id=7)
    try:
        store.add_memory_item(
            scope="user_private",
            user_id=7,
            actor_user_id=8,
            actor_chat_id=8,
            actor_chat_type="private",
            text="forged private memory",
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Private memory cannot be written for another user")

    try:
        store.add_creative_asset(
            asset_id="forged",
            owner_user_id=7,
            actor_user_id=8,
            title="Forged",
            kind="song",
            original_text="Not the owner",
        )
    except ValueError:
        pass
    else:
        raise AssertionError("Creative archive write must be owner-only")

    assert store.get_creative_asset("forged", actor_user_id=8) is None
    assert store.list_creative_assets(actor_user_id=8) == []
    store.close()



class _FakeTelegramMessage:
    def __init__(self, chat_id, user_id=7):
        self.chat = type("Chat", (), {"id": chat_id})()
        self.from_user = type("User", (), {"id": user_id})()
        self.replies = []

    async def reply(self, text):
        self.replies.append(text)


def test_group_control_permission_rejects_non_admin(monkeypatch):
    async def fake_is_admin(chat_id, user_id):
        return False

    monkeypatch.setattr(legacy_app, "is_admin", fake_is_admin)
    message = _FakeTelegramMessage(chat_id=-100, user_id=55)
    allowed = asyncio.run(legacy_app.require_chat_control_permission(message))
    assert allowed is False
    assert len(message.replies) == 1
    assert "только администраторы" in message.replies[0]


def test_group_control_permission_allows_admin(monkeypatch):
    async def fake_is_admin(chat_id, user_id):
        return chat_id == -100 and user_id == 7

    monkeypatch.setattr(legacy_app, "is_admin", fake_is_admin)
    message = _FakeTelegramMessage(chat_id=-100, user_id=7)
    assert asyncio.run(legacy_app.require_chat_control_permission(message)) is True
    assert message.replies == []


def test_private_chat_control_does_not_require_group_admin(monkeypatch):
    async def fail_if_called(chat_id, user_id):
        raise AssertionError("Private chat should not query group admin status")

    monkeypatch.setattr(legacy_app, "is_admin", fail_if_called)
    message = _FakeTelegramMessage(chat_id=7, user_id=7)
    assert asyncio.run(legacy_app.require_chat_control_permission(message)) is True
    assert message.replies == []



def _activity_event(
    update_id=1,
    *,
    chat_id=-100,
    user_id=7,
    timestamp=1000.0,
    chat_type="group",
    is_bot=False,
    is_command=False,
    is_addressed=False,
    is_reply_to_bot=False,
):
    return ActivityEvent(
        update_id=update_id,
        chat_id=chat_id,
        user_id=user_id,
        timestamp=timestamp,
        chat_type=chat_type,
        is_bot=is_bot,
        is_command=is_command,
        is_addressed=is_addressed,
        is_reply_to_bot=is_reply_to_bot,
    )


def test_new_chat_has_no_proactive_activity_by_default():
    settings = ActivitySettings.for_new_chat()
    ledger = ActivityLedger()
    decision = choose_proactive_action(
        _activity_event(),
        settings,
        ledger,
        random_value=0.0,
    )
    assert decision.action is None
    assert decision.reason == "mention_and_reply_only"


def test_legacy_activity_settings_are_mapped_without_resetting_behavior():
    legacy = ActivitySettings.from_legacy({
        "activity_level": 0.10,
        "request_only": False,
        "context_reactions": True,
        "stickers_enabled": True,
        "sticker_chance": 0.05,
        "sleep_mode": False,
    })
    assert legacy.reply_policy == "ambient"
    assert legacy.reaction_rate == 0.10
    assert legacy.sticker_rate == 0.05
    assert legacy.ambient_text_rate == 0.025

    request_only = ActivitySettings.from_legacy({
        "activity_level": 0.10,
        "request_only": True,
        "context_reactions": True,
        "stickers_enabled": True,
        "sticker_chance": 0.05,
    })
    assert request_only.reply_policy == "mention_and_reply"
    assert request_only.ambient_text_rate == 0.0


def test_proactive_policy_selects_at_most_one_action_per_message():
    settings = ActivitySettings(
        reply_policy="ambient",
        reaction_rate=0.20,
        sticker_rate=0.15,
        ambient_text_rate=0.10,
        reactions_enabled=True,
        stickers_enabled=True,
        cooldown_seconds=60,
        max_actions_per_hour=10,
        max_actions_per_user_hour=5,
    )
    ledger = ActivityLedger()
    reaction = choose_proactive_action(
        _activity_event(update_id=1, user_id=7, timestamp=1000),
        settings,
        ledger,
        random_value=0.10,
    )
    duplicate = choose_proactive_action(
        _activity_event(update_id=1, user_id=7, timestamp=1000),
        settings,
        ledger,
        random_value=0.25,
    )
    sticker = choose_proactive_action(
        _activity_event(update_id=2, user_id=8, timestamp=1070),
        settings,
        ledger,
        random_value=0.25,
    )
    text_action = choose_proactive_action(
        _activity_event(update_id=3, user_id=9, timestamp=1140),
        settings,
        ledger,
        random_value=0.40,
    )
    assert reaction.action == "reaction"
    assert duplicate.reason == "duplicate_update"
    assert sticker.action == "sticker"
    assert text_action.action == "text"


def test_proactive_policy_ignores_private_bot_command_and_direct_messages():
    settings = ActivitySettings(
        reply_policy="ambient",
        reaction_rate=1.0,
        reactions_enabled=True,
    )
    cases = [
        (_activity_event(chat_type="private"), "not_a_group"),
        (_activity_event(update_id=2, is_bot=True), "bot_message"),
        (_activity_event(update_id=3, is_command=True), "command_message"),
        (_activity_event(update_id=4, is_addressed=True), "explicit_request_uses_reply_path"),
        (_activity_event(update_id=5, is_reply_to_bot=True), "explicit_request_uses_reply_path"),
    ]
    for event, expected_reason in cases:
        decision = choose_proactive_action(
            event,
            settings,
            ActivityLedger(),
            random_value=0.0,
        )
        assert decision.action is None
        assert decision.reason == expected_reason


def test_proactive_policy_respects_sleep_silence_and_quiet_time():
    ledger = ActivityLedger()
    event = _activity_event(timestamp=1000)
    sleeping = ActivitySettings(reply_policy="ambient", sleep_mode=True, ambient_text_rate=1)
    silenced = ActivitySettings(reply_policy="ambient", silence_until=1001, ambient_text_rate=1)
    quiet = ActivitySettings(reply_policy="ambient", quiet_until=1001, ambient_text_rate=1)
    assert choose_proactive_action(event, sleeping, ledger, random_value=0).reason == "sleep_mode"
    assert choose_proactive_action(_activity_event(update_id=2), silenced, ledger, random_value=0).reason == "quiet_or_silence"
    assert choose_proactive_action(_activity_event(update_id=3), quiet, ledger, random_value=0).reason == "quiet_or_silence"


def test_proactive_policy_enforces_chat_cooldown_and_hourly_caps():
    settings = ActivitySettings(
        reply_policy="ambient",
        ambient_text_rate=1.0,
        cooldown_seconds=60,
        max_actions_per_hour=2,
        max_actions_per_user_hour=1,
    )
    ledger = ActivityLedger()
    first = choose_proactive_action(
        _activity_event(update_id=1, user_id=7, timestamp=1000),
        settings,
        ledger,
        random_value=0.5,
    )
    same_user = choose_proactive_action(
        _activity_event(update_id=2, user_id=7, timestamp=1061),
        settings,
        ledger,
        random_value=0.5,
    )
    different_user = choose_proactive_action(
        _activity_event(update_id=3, user_id=8, timestamp=1061),
        settings,
        ledger,
        random_value=0.5,
    )
    hourly_limit = choose_proactive_action(
        _activity_event(update_id=4, user_id=9, timestamp=1122),
        settings,
        ledger,
        random_value=0.5,
    )
    assert first.action == "text"
    assert same_user.reason == "user_hourly_limit"
    assert different_user.action == "text"
    assert hourly_limit.reason == "chat_hourly_limit"


def test_activity_probabilities_are_normalized_when_sum_exceeds_one():
    settings = ActivitySettings(
        reply_policy="ambient",
        reaction_rate=1.0,
        sticker_rate=1.0,
        ambient_text_rate=1.0,
        reactions_enabled=True,
        stickers_enabled=True,
    ).normalized()
    assert abs(
        settings.reaction_rate + settings.sticker_rate + settings.ambient_text_rate - 1.0
    ) < 1e-9



def test_new_chat_settings_get_independent_nested_horoscope_cache():
    legacy_app.chat_settings.clear()
    first = legacy_app.chat_settings["-100"]
    first["horoscope_cache"]["user:7"] = "private for first group"
    second = legacy_app.chat_settings["-200"]
    assert second["horoscope_cache"] == {}
    assert first["horoscope_cache"] is not second["horoscope_cache"]


def test_legacy_settings_merge_does_not_share_nested_horoscope_cache(tmp_path, monkeypatch):
    legacy_app.chat_settings.clear()
    legacy_app.chat_stats.clear()
    legacy_app.chat_stickers.clear()
    source = tmp_path / "legacy-settings.json"
    source.write_text(json.dumps({
        "chat_settings": {
            "-100": {"mood": "optimist"},
            "-200": {"mood": "pessimist"},
        },
        "chat_stats": {},
        "chat_stickers": {},
    }), encoding="utf-8")
    monkeypatch.setattr(legacy_app, "SETTINGS_FILE", str(source))
    legacy_app.load_settings()
    first = legacy_app.chat_settings["-100"]
    second = legacy_app.chat_settings["-200"]
    assert first["horoscope_cache"] == {}
    assert second["horoscope_cache"] == {}
    assert first["horoscope_cache"] is not second["horoscope_cache"]


def test_general_horoscope_cache_is_per_user_but_sign_cache_is_shared(monkeypatch):
    legacy_app.chat_settings.clear()
    calls = []

    async def fake_ask_llm(system, prompt, max_tokens, temperature):
        calls.append(prompt)
        return f"horoscope-{len(calls)}"

    monkeypatch.setattr(legacy_app, "ask_llm", fake_ask_llm)
    monkeypatch.setattr(legacy_app, "save_settings", lambda: None)

    import asyncio

    first = asyncio.run(legacy_app.generate_horoscope(
        -100, "Алекс", user_id=7
    ))
    second = asyncio.run(legacy_app.generate_horoscope(
        -100, "Лена", user_id=8
    ))
    first_again = asyncio.run(legacy_app.generate_horoscope(
        -100, "Алекс", user_id=7
    ))
    sign_one = asyncio.run(legacy_app.generate_horoscope(
        -100, "Алекс", sign="Овен", user_id=7
    ))
    sign_two = asyncio.run(legacy_app.generate_horoscope(
        -100, "Лена", sign="Овен", user_id=8
    ))

    assert first == "horoscope-1"
    assert second == "horoscope-2"
    assert first_again == first
    assert sign_one == "horoscope-3"
    assert sign_two == sign_one
    assert len(calls) == 3
    cache = legacy_app.chat_settings["-100"]["horoscope_cache"]
    assert "user:7" in cache
    assert "user:8" in cache
    assert "sign:овен" in cache



def test_repeated_legacy_import_does_not_overwrite_new_runtime_messages(tmp_path):
    source = tmp_path / "legacy.json"
    original = {
        "chat_settings": {"-100": {"mood": "optimist"}},
        "chat_stats": {
            "-100": {
                "total_messages": 1,
                "messages": [{"user_id": 7, "text": "old", "ts": 1}],
            }
        },
        "chat_stickers": {},
    }
    source.write_text(json.dumps(original), encoding="utf-8")
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    initial_report = store.import_legacy_json(source)
    store.append_message(-100, {"user_id": 8, "text": "new runtime event", "ts": 2})

    repeated_report = store.import_legacy_json(source)
    messages = store.get_recent_messages(-100)

    assert repeated_report == initial_report
    assert [item["text"] for item in messages] == ["old", "new runtime event"]
    store.close()


def test_changed_legacy_source_is_rejected_after_import_without_explicit_replace(tmp_path):
    source = tmp_path / "legacy.json"
    original = {
        "chat_settings": {"-100": {"mood": "optimist"}},
        "chat_stats": {
            "-100": {"messages": [{"user_id": 7, "text": "old", "ts": 1}]}
        },
        "chat_stickers": {},
    }
    source.write_text(json.dumps(original), encoding="utf-8")
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    store.import_legacy_json(source)
    store.append_message(-100, {"user_id": 8, "text": "new runtime event", "ts": 2})

    updated = {
        "chat_settings": {"-100": {"mood": "pessimist"}},
        "chat_stats": {
            "-100": {"messages": [{"user_id": 9, "text": "replacement", "ts": 3}]}
        },
        "chat_stickers": {},
    }
    source.write_text(json.dumps(updated), encoding="utf-8")
    try:
        store.import_legacy_json(source)
    except LegacyImportError as exc:
        assert "changed after a previous import" in str(exc)
    else:
        raise AssertionError("Changed source must not overwrite live state implicitly")

    assert [item["text"] for item in store.get_recent_messages(-100)] == [
        "old",
        "new runtime event",
    ]
    assert store.get_chat_settings(-100)["mood"] == "optimist"
    store.close()


def test_changed_legacy_source_requires_explicit_replace_flag(tmp_path):
    source = tmp_path / "legacy.json"
    source.write_text(json.dumps({
        "chat_settings": {"-100": {"mood": "optimist"}},
        "chat_stats": {"-100": {"messages": [{"text": "original", "ts": 1}]}},
        "chat_stickers": {},
    }), encoding="utf-8")
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    store.import_legacy_json(source)
    source.write_text(json.dumps({
        "chat_settings": {"-100": {"mood": "pessimist"}},
        "chat_stats": {"-100": {"messages": [{"text": "reviewed replacement", "ts": 2}]}},
        "chat_stickers": {},
    }), encoding="utf-8")

    report = store.import_legacy_json(source, replace_existing=True)
    assert report.message_events == 1
    assert store.get_chat_settings(-100)["mood"] == "pessimist"
    assert [item["text"] for item in store.get_recent_messages(-100)] == [
        "reviewed replacement"
    ]
    store.close()



def _signed_telegram_init_data(fields, token="123456789:OPTIMIST_TEST_TOKEN"):
    import hashlib
    import hmac
    from urllib.parse import urlencode

    data_check_string = "\n".join(
        f"{key}={value}" for key, value in sorted(fields.items())
    )
    secret_key = hmac.new(
        b"WebAppData",
        token.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    signature = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return urlencode({**fields, "hash": signature})


def test_telegram_init_data_verifies_and_uses_signed_user_identity():
    token = "123456789:OPTIMIST_TEST_TOKEN"
    fields = {
        "auth_date": "1700000000",
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": json.dumps({
            "id": 7000000001,
            "first_name": "Василий",
            "username": "optimist_noir",
            "language_code": "ru",
        }, ensure_ascii=False),
        "chat": json.dumps({"id": -1001234567890, "type": "supergroup"}),
        "chat_instance": "chat-instance-signed",
        "allows_write_to_pm": "true",
    }
    raw = _signed_telegram_init_data(fields, token)
    identity = verify_init_data(raw, token, now=1700000010)

    assert identity.user_id == 7000000001
    assert identity.first_name == "Василий"
    assert identity.username == "optimist_noir"
    assert identity.chat_id == -1001234567890
    assert identity.chat_type == "supergroup"
    assert identity.query_id == fields["query_id"]
    assert identity.allows_write_to_pm is True


def test_telegram_init_data_rejects_tampering_and_wrong_bot_token():
    token = "123456789:OPTIMIST_TEST_TOKEN"
    raw = _signed_telegram_init_data({
        "auth_date": "1700000000",
        "user": json.dumps({"id": 7, "first_name": "Test"}),
    }, token)

    changed = raw.replace("first_name", "username")
    for candidate, candidate_token in (
        (changed, token),
        (raw, "987654321:OTHER_BOT_TOKEN"),
    ):
        try:
            verify_init_data(candidate, candidate_token, now=1700000001)
        except TelegramInitDataError:
            pass
        else:
            raise AssertionError("Tampered or cross-bot initData must be rejected")


def test_telegram_init_data_rejects_expired_and_future_timestamps():
    token = "123456789:OPTIMIST_TEST_TOKEN"
    expired = _signed_telegram_init_data({
        "auth_date": "1000",
        "user": json.dumps({"id": 7, "first_name": "Test"}),
    }, token)
    future = _signed_telegram_init_data({
        "auth_date": "2000",
        "user": json.dumps({"id": 7, "first_name": "Test"}),
    }, token)

    for raw, current_time in ((expired, 100000), (future, 1800)):
        try:
            verify_init_data(raw, token, now=current_time, max_age_seconds=3600)
        except TelegramInitDataError:
            pass
        else:
            raise AssertionError("Expired/future initData must be rejected")


def test_telegram_init_data_rejects_duplicates_missing_user_and_invalid_user():
    token = "123456789:OPTIMIST_TEST_TOKEN"
    duplicate = _signed_telegram_init_data({
        "auth_date": "1700000000",
        "user": json.dumps({"id": 7, "first_name": "Test"}),
    }, token) + "&user=%7B%22id%22%3A8%7D"
    missing_user = _signed_telegram_init_data({"auth_date": "1700000000"}, token)
    invalid_user = _signed_telegram_init_data({
        "auth_date": "1700000000",
        "user": json.dumps({"id": "not-an-id", "first_name": "Test"}),
    }, token)

    for raw in (duplicate, missing_user, invalid_user):
        try:
            verify_init_data(raw, token, now=1700000001)
        except TelegramInitDataError:
            pass
        else:
            raise AssertionError("Invalid user initData must be rejected")


def test_telegram_init_data_rejects_missing_or_malformed_authentication():
    for raw, token in (
        ("", "123456789:OPTIMIST_TEST_TOKEN"),
        ("auth_date=1", "123456789:OPTIMIST_TEST_TOKEN"),
        ("hash=xyz", "123456789:OPTIMIST_TEST_TOKEN"),
        ("auth_date=1&hash=" + "a" * 64, ""),
    ):
        try:
            verify_init_data(raw, token, now=1700000001)
        except TelegramInitDataError:
            pass
        else:
            raise AssertionError("Malformed initData must be rejected")



def test_feature_registry_preserves_old_commands_and_has_one_source():
    access = FeatureAccess(chat_type="group", is_group_admin=True)
    commands = {item["command"] for item in command_catalog(access)}
    assert {"start", "menu", "help", "summary", "missed", "catchup"} <= commands
    assert {"horoscope", "rates", "rate", "alert", "alerts", "delalert"} <= commands
    assert {"myrating", "rating", "social", "connections", "awards"} <= commands
    assert {"analyze", "status"} <= commands
    assert "works" not in commands
    assert "import_work" not in commands
    assert not {"flirton", "flirtoff", "groupflirton", "groupflirtoff"} & commands


def test_legacy_chat_menu_keeps_independent_social_and_dialogue_switches():
    legacy_app.chat_settings.clear()
    group_text, group_keyboard = legacy_app.settings_keyboard(-100)
    group_callbacks = {
        button.callback_data
        for row in group_keyboard.inline_keyboard
        for button in row
    }
    assert {
        "toggle_replies_enabled",
        "toggle_request_only",
        "toggle_sleep",
        "toggle_reactions",
        "toggle_stickers",
        "sticker_chance_menu",
        "activity_menu",
        "toggle_contextual_flirt",
    } <= group_callbacks
    assert "Ответы в чате" in group_text
    assert "Контекстная игривость" in group_text

    private_text, private_keyboard = legacy_app.settings_keyboard(7)
    private_callbacks = {
        button.callback_data
        for row in private_keyboard.inline_keyboard
        for button in row
    }
    assert "toggle_contextual_flirt" in private_callbacks
    assert "flirt_mode_menu" not in private_callbacks
    assert legacy_app.DEFAULT_CHAT_SETTINGS["replies_enabled"] is True
    assert legacy_app.DEFAULT_CHAT_SETTINGS["context_reactions"] is True
    assert legacy_app.DEFAULT_CHAT_SETTINGS["stickers_enabled"] is True
    legacy_app.chat_settings.clear()


def test_owner_creative_features_are_never_visible_in_group_context():
    owner_group = FeatureAccess(
        chat_type="supergroup",
        is_group_admin=True,
        is_owner=True,
    )
    visible = {item.id for item in visible_features(owner_group, include_planned=True)}
    assert "persona.noir" not in visible
    assert "creative.archive" not in visible
    assert "creative.rhyme" not in visible
    assert not is_feature_available(
        FEATURES["creative.archive"],
        owner_group,
    )


def test_owner_creative_features_are_visible_only_in_owner_private_chat():
    owner_private = FeatureAccess(chat_type="private", is_owner=True)
    other_private = FeatureAccess(chat_type="private", is_owner=False)
    owner_ids = {
        item.id for item in visible_features(owner_private, include_planned=True)
    }
    other_ids = {
        item.id for item in visible_features(other_private, include_planned=True)
    }
    assert {"persona.noir", "creative.archive", "creative.rhyme"} <= owner_ids
    assert "persona.noir" not in other_ids
    assert "creative.archive" not in other_ids


def test_admin_settings_are_hidden_from_regular_group_members():
    member = FeatureAccess(chat_type="group", is_group_admin=False)
    admin = FeatureAccess(chat_type="group", is_group_admin=True)
    member_ids = {item.id for item in visible_features(member, include_planned=True)}
    admin_ids = {item.id for item in visible_features(admin, include_planned=True)}
    assert "chat.proactive" not in member_ids
    assert "chat.proactive" in admin_ids
    assert "social.awards_settings" not in member_ids
    assert "social.awards_settings" in admin_ids


def test_menu_categories_include_only_current_features_by_default():
    access = FeatureAccess(chat_type="private", is_owner=True)
    current_menu = menu_categories(access)
    extended_menu = menu_categories(access, include_planned=True)
    assert "creative" not in current_menu
    assert "creative" in extended_menu
    assert all(
        item.status == "current"
        for features in current_menu.values()
        for item in features
    )



def test_private_and_group_memory_writes_require_matching_verified_chat_context(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3", owner_user_id=7)

    for kwargs in (
        {
            "scope": "user_private",
            "user_id": 7,
            "actor_user_id": 7,
            "actor_chat_id": -100,
            "actor_chat_type": "group",
            "text": "group cannot write private memory",
        },
        {
            "scope": "group_shared",
            "chat_id": -100,
            "actor_chat_id": -200,
            "actor_chat_type": "group",
            "text": "wrong group",
        },
        {
            "scope": "group_shared",
            "chat_id": -100,
            "actor_chat_id": -100,
            "actor_chat_type": "private",
            "text": "private chat cannot write group memory",
        },
        {
            "scope": "owner_creative",
            "user_id": 7,
            "owner_user_id": 7,
            "actor_user_id": 7,
            "actor_chat_id": -100,
            "actor_chat_type": "group",
            "text": "group cannot write owner archive",
        },
    ):
        try:
            store.add_memory_item(**kwargs)
        except ValueError:
            pass
        else:
            raise AssertionError("Memory write must match authenticated identity and scope")

    store.close()


def test_sqlite_database_and_backup_files_have_owner_only_permissions(tmp_path):
    import os
    import stat

    database = tmp_path / "optimist.sqlite3"
    store = SQLiteStore(database)
    store.save_chat_settings(-100, {"mood": "optimist"})
    backup = store.backup_to(tmp_path / "backup.sqlite3")

    database_mode = stat.S_IMODE(os.stat(database).st_mode)
    backup_mode = stat.S_IMODE(os.stat(backup).st_mode)
    assert database_mode == 0o600
    assert backup_mode == 0o600
    store.close()



def test_command_catalog_does_not_advertise_unimplemented_slash_aliases():
    group_admin = FeatureAccess(chat_type="group", is_group_admin=True)
    commands = {item["command"] for item in command_catalog(group_admin)}
    assert "draw" not in commands
    assert "persona" not in commands
    assert "optimist" not in commands
    assert "sleep" not in commands
    assert "wake" not in commands
    assert "quiet" not in commands



def test_legacy_settings_save_is_atomic_and_secure(tmp_path, monkeypatch):
    legacy_app.chat_settings.clear()
    legacy_app.chat_stats.clear()
    legacy_app.chat_stickers.clear()
    legacy_app._SETTINGS_LOAD_FAILED = False
    target = tmp_path / "bot_settings.json"
    monkeypatch.setattr(legacy_app, "SETTINGS_FILE", str(target))

    legacy_app.chat_settings["-100"]["mood"] = "pessimist"
    legacy_app.save_settings()

    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["chat_settings"]["-100"]["mood"] == "pessimist"
    assert not list(tmp_path.glob(".optimist-settings-*.tmp"))
    import os
    import stat
    assert stat.S_IMODE(os.stat(target).st_mode) == 0o600


def test_failed_settings_serialization_keeps_previous_file_intact(tmp_path, monkeypatch):
    legacy_app.chat_settings.clear()
    legacy_app.chat_stats.clear()
    legacy_app.chat_stickers.clear()
    legacy_app._SETTINGS_LOAD_FAILED = False
    target = tmp_path / "bot_settings.json"
    original = '{"keep":"old settings"}'
    target.write_text(original, encoding="utf-8")
    monkeypatch.setattr(legacy_app, "SETTINGS_FILE", str(target))

    legacy_app.chat_settings["-100"]["unserializable"] = object()
    legacy_app.save_settings()

    assert target.read_text(encoding="utf-8") == original
    assert not list(tmp_path.glob(".optimist-settings-*.tmp"))


def test_corrupt_settings_file_blocks_save_instead_of_overwriting(tmp_path, monkeypatch):
    legacy_app.chat_settings.clear()
    legacy_app.chat_stats.clear()
    legacy_app.chat_stickers.clear()
    legacy_app._SETTINGS_LOAD_FAILED = False
    target = tmp_path / "corrupt-settings.json"
    original = "{broken-json"
    target.write_text(original, encoding="utf-8")
    monkeypatch.setattr(legacy_app, "SETTINGS_FILE", str(target))

    legacy_app.load_settings()
    assert legacy_app._SETTINGS_LOAD_FAILED is True
    legacy_app.save_settings()

    assert target.read_text(encoding="utf-8") == original
    legacy_app._SETTINGS_LOAD_FAILED = False



def test_miniapp_auth_reads_only_optimist_specific_telegram_token():
    raw = _signed_telegram_init_data({
        "auth_date": "1700000000",
        "user": json.dumps({"id": 7, "first_name": "Test"}),
    })
    identity = verify_optimist_init_data(
        raw,
        env={
            "TG_TOKEN": "generic-token-must-not-be-used",
            "BOT_TOKEN": "another-generic-token",
            "OPTIMIST_TELEGRAM_BOT_TOKEN": "123456789:OPTIMIST_TEST_TOKEN",
        },
        now=1700000001,
    )
    assert identity.user_id == 7

    try:
        verify_optimist_init_data(
            raw,
            env={
                "TG_TOKEN": "123456789:OPTIMIST_TEST_TOKEN",
                "BOT_TOKEN": "123456789:OPTIMIST_TEST_TOKEN",
            },
            now=1700000001,
        )
    except TelegramInitDataError as exc:
        assert "OPTIMIST_TELEGRAM_BOT_TOKEN" in str(exc)
    else:
        raise AssertionError("Generic Telegram token names must not be used by Optimist")



class _FakeMemberBot:
    def __init__(self, status=None, error=None):
        self.status = status
        self.error = error
        self.calls = []

    async def get_chat_member(self, chat_id, user_id):
        self.calls.append((chat_id, user_id))
        if self.error:
            raise self.error
        return type("Member", (), {"status": self.status})()


def _verified_identity(user_id=7):
    from optimist_v3.telegram_auth import VerifiedMiniAppIdentity
    return VerifiedMiniAppIdentity(
        user_id=user_id,
        auth_date=1700000000,
        first_name="Test",
    )


def test_settings_access_allows_only_own_private_chat_without_bot_lookup():
    identity = _verified_identity(7)
    bot = _FakeMemberBot(status="left")
    result = asyncio.run(authorize_settings_chat(bot, identity, 7))
    assert result.allowed is True
    assert result.chat_scope == "private"
    assert result.reason == "verified_private_owner"
    assert bot.calls == []


def test_settings_access_rejects_another_users_private_chat():
    identity = _verified_identity(7)
    bot = _FakeMemberBot(status="administrator")
    result = asyncio.run(authorize_settings_chat(bot, identity, 8))
    assert result.allowed is False
    assert result.reason == "cannot_manage_another_private_chat"
    assert bot.calls == []


def test_settings_access_requires_telegram_admin_for_group_settings():
    identity = _verified_identity(7)
    admin_bot = _FakeMemberBot(status="administrator")
    creator_bot = _FakeMemberBot(status="creator")
    member_bot = _FakeMemberBot(status="member")

    admin_result = asyncio.run(authorize_settings_chat(admin_bot, identity, -100))
    creator_result = asyncio.run(authorize_settings_chat(creator_bot, identity, -200))
    member_result = asyncio.run(authorize_settings_chat(member_bot, identity, -300))

    assert admin_result.allowed is True
    assert creator_result.allowed is True
    assert member_result.allowed is False
    assert member_result.reason == "group_admin_required"
    assert admin_bot.calls == [(-100, 7)]


def test_settings_access_fails_closed_when_telegram_check_errors():
    identity = _verified_identity(7)
    bot = _FakeMemberBot(error=RuntimeError("telegram API unavailable"))
    result = asyncio.run(authorize_settings_chat(bot, identity, -100))
    assert result.allowed is False
    assert result.reason == "telegram_permission_check_failed"


def test_owner_creative_access_is_owner_private_only():
    owner = _verified_identity(7)
    other_user = _verified_identity(8)
    assert can_access_owner_creative(owner, owner_user_id=7, chat_id=7)
    assert not can_access_owner_creative(owner, owner_user_id=7, chat_id=-100)
    assert not can_access_owner_creative(other_user, owner_user_id=7, chat_id=8)
    assert not can_access_owner_creative(owner, owner_user_id=0, chat_id=7)



def test_token_budget_config_reads_only_optimist_monthly_limit():
    config = TokenBudgetConfig.from_env({
        "OPENAI_MONTHLY_LIMIT": "999999",
        "DEEPSEEK_MONTHLY_LIMIT": "888888",
    })
    assert config.monthly_token_limit == 0

    configured = TokenBudgetConfig.from_env({
        "OPTIMIST_AI_MONTHLY_TOKEN_BUDGET": "3000000",
        "OPTIMIST_AI_BUDGET_WARNING_RATIO": "0.85",
        "OPTIMIST_AI_RESERVATION_TTL_SECONDS": "900",
    })
    assert configured.monthly_token_limit == 3_000_000
    assert configured.warning_ratio == 0.85
    assert configured.reservation_ttl_seconds == 900


def test_token_budget_fails_closed_when_no_monthly_limit_is_configured(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    guard = TokenBudgetGuard(store, TokenBudgetConfig.from_env({}))
    decision = guard.reserve(
        request_id="no-budget",
        estimated_input_tokens=100,
        max_output_tokens=200,
        now=1700000000,
    )
    assert decision.allowed is False
    assert decision.reason == "budget_not_configured"
    assert store.row_counts()["usage_reservations"] == 0
    store.close()


def test_token_budget_reserves_atomically_and_settles_actual_usage(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    guard = TokenBudgetGuard(
        store,
        TokenBudgetConfig(monthly_token_limit=1000, warning_ratio=0.8),
    )
    first = guard.reserve(
        request_id="request-1",
        estimated_input_tokens=500,
        max_output_tokens=300,
        now=1700000000,
    )
    duplicate = guard.reserve(
        request_id="request-1",
        estimated_input_tokens=500,
        max_output_tokens=300,
        now=1700000001,
    )
    second = guard.reserve(
        request_id="request-2",
        estimated_input_tokens=250,
        max_output_tokens=100,
        now=1700000002,
    )

    assert first.allowed is True
    assert first.reserved_tokens == 800
    assert first.warning is True
    assert duplicate.allowed is False
    assert duplicate.reason == "request_in_progress"
    assert duplicate.reserved_tokens == 800
    assert second.allowed is False
    assert second.reason == "monthly_budget_exceeded"

    usage_id = guard.settle(
        request_id="request-1",
        provider="starimg-deepseek",
        model="verified-model",
        prompt_tokens=420,
        completion_tokens=160,
        user_id=7,
        chat_id=7,
        created_at=1700000010,
    )
    usage_id_repeat = guard.settle(
        request_id="request-1",
        provider="starimg-deepseek",
        model="verified-model",
        prompt_tokens=420,
        completion_tokens=160,
        user_id=7,
        chat_id=7,
        created_at=1700000011,
    )
    assert usage_id == usage_id_repeat
    repeated_reservation = guard.reserve(
        request_id="request-1",
        estimated_input_tokens=500,
        max_output_tokens=300,
        now=1700000012,
    )
    assert repeated_reservation.allowed is False
    assert repeated_reservation.reason == "request_already_settled"
    assert store.row_counts()["usage_ledger"] == 1
    assert store.row_counts()["usage_reservations"] == 0
    assert store.usage_totals(
        since_ts=utc_month_start_timestamp(1700000010),
        scope="optimist",
    )["total_tokens"] == 580
    store.close()


def test_token_budget_release_frees_reserved_capacity(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    guard = TokenBudgetGuard(
        store,
        TokenBudgetConfig(monthly_token_limit=1000),
    )
    first = guard.reserve(
        request_id="release-me",
        estimated_input_tokens=600,
        max_output_tokens=300,
        now=1700000000,
    )
    assert first.allowed
    assert guard.release("release-me") is True
    next_request = guard.reserve(
        request_id="next-request",
        estimated_input_tokens=600,
        max_output_tokens=300,
        now=1700000001,
    )
    assert next_request.allowed
    store.close()


def test_token_budget_serializes_reservations_across_sqlite_connections(tmp_path):
    database = tmp_path / "shared.sqlite3"
    first_store = SQLiteStore(database)
    second_store = SQLiteStore(database)
    first_guard = TokenBudgetGuard(
        first_store,
        TokenBudgetConfig(monthly_token_limit=1000),
    )
    second_guard = TokenBudgetGuard(
        second_store,
        TokenBudgetConfig(monthly_token_limit=1000),
    )
    first = first_guard.reserve(
        request_id="worker-1",
        estimated_input_tokens=600,
        max_output_tokens=200,
        now=1700000000,
    )
    second = second_guard.reserve(
        request_id="worker-2",
        estimated_input_tokens=300,
        max_output_tokens=200,
        now=1700000001,
    )
    assert first.allowed is True
    assert second.allowed is False
    assert second.reason == "monthly_budget_exceeded"
    first_store.close()
    second_store.close()


def test_token_budget_expired_reservations_are_released(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    first = store.reserve_usage(
        request_id="expired",
        scope="optimist",
        monthly_limit=1000,
        reserve_tokens=900,
        period_start=0,
        now=100,
        expires_after_seconds=30,
    )
    second = store.reserve_usage(
        request_id="fresh",
        scope="optimist",
        monthly_limit=1000,
        reserve_tokens=900,
        period_start=0,
        now=131,
        expires_after_seconds=30,
    )
    assert first.allowed
    assert second.allowed
    assert second.reserved_tokens == 900
    store.close()



def test_deepseek_adapter_requires_exact_model_id_before_completion():
    session = _FakeSession(_FakeResponse(payload={
        "data": [{"id": "different-model"}]
    }))
    adapter = DeepSeekAdapter(_provider_config())
    import asyncio
    try:
        asyncio.run(adapter.verify_model_available(session))
    except ProviderConfigurationError as exc:
        assert "test/model-id" in str(exc)
    else:
        raise AssertionError("Unlisted model ID must be rejected")

    try:
        asyncio.run(adapter.complete(session, [{"role": "user", "content": "Hello"}]))
    except ProviderConfigurationError as exc:
        assert "has not been verified" in str(exc)
    else:
        raise AssertionError("Completion must require successful model discovery")


def test_deepseek_base_url_rejects_embedded_credentials_and_query_parameters():
    for url in (
        "https://user:pass@ai.starimg.ru/v1",
        "https://ai.starimg.ru/v1?api_key=secret",
        "https://ai.starimg.ru/v1#token",
    ):
        try:
            DeepSeekConfig.from_env({
                "OPTIMIST_DEEPSEEK_API_KEY": "test",
                "OPTIMIST_DEEPSEEK_MODEL": "model",
                "OPTIMIST_DEEPSEEK_BASE_URL": url,
            })
        except ProviderConfigurationError:
            pass
        else:
            raise AssertionError("Provider base URL must not embed secrets")



def _prompt_request(persona_id="optimist", task_id="chat"):
    return PromptRequest(
        persona_id=persona_id,
        task_id=task_id,
        current_text="Привет, Optimist",
        access=_access(
            chat_type="private",
            chat_id=7,
            user_id=7,
            owner_user_id=7,
        ),
    )


def _input_token_estimator(messages):
    return max(1, sum(len(item["content"]) for item in messages) // 5)


def test_unified_ai_service_verifies_model_reserves_and_settles_usage(tmp_path):
    session = _FakeSession(
        get_response=_FakeResponse(payload={"data": [{"id": "test/model-id"}]}),
        post_response=_FakeResponse(payload={
            "choices": [{"message": {"content": "Привет! Рад тебя видеть."}}],
            "usage": {"prompt_tokens": 80, "completion_tokens": 15, "total_tokens": 95},
        }),
    )
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    guard = TokenBudgetGuard(
        store,
        TokenBudgetConfig(monthly_token_limit=5000),
    )
    service = OptimistAIService(
        adapter=DeepSeekAdapter(_provider_config()),
        budget=guard,
        session=session,
        token_estimator=_input_token_estimator,
    )

    result = asyncio.run(service.generate(
        _prompt_request(),
        request_id="ai-service-1",
        max_output_tokens=200,
        user_id=7,
        chat_id=7,
    ))

    assert result.text == "Привет! Рад тебя видеть."
    assert result.provider == "starimg-deepseek"
    assert result.total_tokens == 95
    assert result.usage_reported is True
    assert [call[0] for call in session.calls] == ["GET", "POST"]
    assert session.calls[1][2]["json"]["model"] == "test/model-id"
    assert store.row_counts()["usage_ledger"] == 1
    assert store.row_counts()["usage_reservations"] == 0
    assert store.usage_totals(scope="optimist")["total_tokens"] == 95
    store.close()


def test_unified_ai_service_uses_persona_generation_temperature(tmp_path):
    session = _FakeSession(
        get_response=_FakeResponse(payload={"data": [{"id": "test/model-id"}]}),
        post_response=_FakeResponse(payload={
            "choices": [{"message": {"content": "Ночь помнит."}}],
            "usage": {"prompt_tokens": 40, "completion_tokens": 8, "total_tokens": 48},
        }),
    )
    store = SQLiteStore(tmp_path / "optimist.sqlite3", owner_user_id=7)
    guard = TokenBudgetGuard(store, TokenBudgetConfig(monthly_token_limit=5000))
    service = OptimistAIService(
        adapter=DeepSeekAdapter(_provider_config()),
        budget=guard,
        session=session,
        token_estimator=_input_token_estimator,
    )
    request = _prompt_request("optimist_noir", "creative_writing")
    asyncio.run(service.generate(
        request,
        request_id="ai-service-noir",
        max_output_tokens=100,
        user_id=7,
        chat_id=7,
    ))
    assert session.calls[1][2]["json"]["temperature"] == 0.88
    store.close()


def test_unified_ai_service_blocks_before_post_when_budget_is_exhausted(tmp_path):
    session = _FakeSession(
        get_response=_FakeResponse(payload={"data": [{"id": "test/model-id"}]}),
        post_response=_FakeResponse(payload={
            "choices": [{"message": {"content": "must not be used"}}]
        }),
    )
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    service = OptimistAIService(
        adapter=DeepSeekAdapter(_provider_config()),
        budget=TokenBudgetGuard(
            store,
            TokenBudgetConfig(monthly_token_limit=5),
        ),
        session=session,
        token_estimator=lambda messages: 100,
    )
    try:
        asyncio.run(service.generate(
            _prompt_request(),
            request_id="ai-service-over-budget",
            max_output_tokens=100,
        ))
    except OptimistAIBudgetExceeded as exc:
        assert exc.decision.reason == "monthly_budget_exceeded"
    else:
        raise AssertionError("AI generation must be blocked by the monthly cap")
    assert [call[0] for call in session.calls] == ["GET"]
    assert store.row_counts()["usage_reservations"] == 0
    store.close()


def test_unified_ai_service_conservatively_accounts_provider_errors(tmp_path):
    session = _FakeSession(
        get_response=_FakeResponse(payload={"data": [{"id": "test/model-id"}]}),
        post_response=_FakeResponse(
            status=504,
            payload={"error": "upstream timeout"},
        ),
    )
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    service = OptimistAIService(
        adapter=DeepSeekAdapter(_provider_config()),
        budget=TokenBudgetGuard(
            store,
            TokenBudgetConfig(monthly_token_limit=5000),
        ),
        session=session,
        token_estimator=lambda messages: 50,
    )
    try:
        asyncio.run(service.generate(
            _prompt_request(),
            request_id="ai-service-timeout",
            max_output_tokens=100,
        ))
    except ProviderRequestError:
        pass
    else:
        raise AssertionError("Provider errors must be propagated")
    assert store.row_counts()["usage_ledger"] == 1
    assert store.row_counts()["usage_reservations"] == 0
    usage = store.usage_totals(scope="optimist")
    assert usage["total_tokens"] == 150
    assert [call[0] for call in session.calls].count("POST") == 1
    store.close()


def test_unified_ai_service_accounts_upper_bound_when_provider_omits_usage(tmp_path):
    session = _FakeSession(
        get_response=_FakeResponse(payload={"data": [{"id": "test/model-id"}]}),
        post_response=_FakeResponse(payload={
            "choices": [{"message": {"content": "Ответ без usage"}}]
        }),
    )
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    service = OptimistAIService(
        adapter=DeepSeekAdapter(_provider_config()),
        budget=TokenBudgetGuard(
            store,
            TokenBudgetConfig(monthly_token_limit=5000),
        ),
        session=session,
        token_estimator=lambda messages: 40,
    )
    result = asyncio.run(service.generate(
        _prompt_request(),
        request_id="ai-service-no-usage",
        max_output_tokens=120,
    ))
    assert result.usage_reported is False
    assert result.total_tokens == 160
    assert store.usage_totals(scope="optimist")["total_tokens"] == 160
    store.close()



def test_activity_policy_treats_non_finite_and_malformed_legacy_values_safely():
    settings = ActivitySettings(
        reply_policy="ambient",
        reaction_rate=float("nan"),
        sticker_rate=float("inf"),
        ambient_text_rate=-float("inf"),
        reactions_enabled="false",
        stickers_enabled="true",
        sleep_mode="false",
        silence_until="nan",
        quiet_until="inf",
        cooldown_seconds="broken",
        max_actions_per_hour="broken",
        max_actions_per_user_hour="broken",
    ).normalized()

    assert settings.reaction_rate == 0.0
    assert settings.sticker_rate == 0.0
    assert settings.ambient_text_rate == 0.0
    assert settings.reactions_enabled is False
    assert settings.stickers_enabled is True
    assert settings.sleep_mode is False
    assert settings.silence_until == 0.0
    assert settings.quiet_until == 0.0
    assert settings.cooldown_seconds == 3600
    assert settings.max_actions_per_hour == 0
    assert settings.max_actions_per_user_hour == 0


def test_legacy_activity_import_handles_invalid_silence_timestamp():
    settings = ActivitySettings.from_legacy({
        "activity_level": "nan",
        "sticker_chance": "inf",
        "request_only": "false",
        "context_reactions": "true",
        "stickers_enabled": "false",
        "sleep_mode": "false",
        "silence_until": "not-a-timestamp",
    })
    assert settings.reaction_rate == 0.0
    assert settings.sticker_rate == 0.0
    assert settings.reply_policy == "ambient"
    assert settings.sleep_mode is False
    assert settings.silence_until == 0.0


def test_activity_ledger_prunes_out_of_order_timestamps():
    ledger = ActivityLedger(retention_seconds=3600)
    ledger.record(
        _activity_event(update_id=1, timestamp=9000, user_id=7),
        "text",
    )
    ledger.record(
        _activity_event(update_id=2, timestamp=5000, user_id=8),
        "reaction",
    )
    ledger.prune(10000)
    assert len(ledger._actions) == 1
    assert ledger._actions[0].timestamp == 9000


def test_activity_policy_invalid_random_value_never_triggers_proactive_action():
    settings = ActivitySettings(
        reply_policy="ambient",
        ambient_text_rate=1.0,
        max_actions_per_hour=10,
        max_actions_per_user_hour=10,
    )
    decision = choose_proactive_action(
        _activity_event(),
        settings,
        ActivityLedger(),
        random_value=float("nan"),
    )
    assert decision.action is None
    assert decision.reason == "random_gate_not_triggered"



def test_runtime_storage_path_is_absolute_and_uses_plain_filename(tmp_path):
    target = resolve_settings_path(str(tmp_path / "data"), "optimist.json")
    assert target == (tmp_path / "data" / "optimist.json").resolve()
    assert target.parent.is_dir()


def test_runtime_storage_path_rejects_relative_directory_and_path_traversal(tmp_path):
    invalid_cases = [
        ("relative/data", "optimist.json"),
        (str(tmp_path / "data"), "../outside.json"),
        (str(tmp_path / "data"), "/tmp/outside.json"),
        (str(tmp_path / "data"), ""),
    ]
    for directory, filename in invalid_cases:
        try:
            resolve_settings_path(directory, filename)
        except RuntimePathError:
            pass
        else:
            raise AssertionError("Unsafe runtime storage path must be rejected")


def test_runtime_storage_path_does_not_fall_back_to_current_directory(tmp_path):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("file", encoding="utf-8")
    try:
        resolve_settings_path(str(blocker), "optimist.json")
    except RuntimePathError:
        pass
    else:
        raise AssertionError("Non-directory DATA_DIR must stop startup")



def test_sqlite_export_creates_atomic_legacy_rollback_snapshot(tmp_path):
    store = SQLiteStore(tmp_path / "optimist.sqlite3")
    store.save_chat_settings(
        -100,
        {"mood": "optimist", "unknown_future_setting": {"keep": True}},
    )
    store.save_chat_stats(
        -100,
        {
            "total_messages": 2,
            "participants": [7, 8],
            "daily_messages": {"2026-12-27": 2},
            "weekly_messages": {},
            "legacy_unknown": "preserve-me",
            "messages": [],
        },
    )
    store.append_message(
        -100,
        {"ts": 1700000001, "user_id": 7, "user": "A", "text": "first"},
    )
    store.append_message(
        -100,
        {"ts": 1700000002, "user_id": 8, "user": "B", "text": "second"},
    )
    store.replace_stickers(
        -100,
        [{"file_id": "sticker-1", "emoji": "😎", "set_name": "optimist"}],
    )

    destination = tmp_path / "exports" / "rollback.json"
    exported = store.export_legacy_json(destination)
    payload = json.loads(exported.read_text(encoding="utf-8"))

    assert payload["chat_settings"]["-100"]["unknown_future_setting"] == {"keep": True}
    assert payload["chat_stats"]["-100"]["legacy_unknown"] == "preserve-me"
    assert [item["text"] for item in payload["chat_stats"]["-100"]["messages"]] == [
        "first",
        "second",
    ]
    assert payload["chat_stickers"]["-100"][0]["file_id"] == "sticker-1"
    import os
    import stat
    assert stat.S_IMODE(os.stat(destination).st_mode) == 0o600
    assert not list(destination.parent.glob(".optimist-export-*.tmp"))
    store.close()


def test_sqlite_export_does_not_replace_live_database(tmp_path):
    database = tmp_path / "optimist.sqlite3"
    store = SQLiteStore(database)
    store.save_chat_settings(7, {"mood": "optimist"})
    before = database.read_bytes()
    try:
        store.export_legacy_json(database)
    except ValueError:
        pass
    else:
        raise AssertionError("Export must not overwrite the live SQLite database")
    assert database.read_bytes() == before
    store.close()


def test_owner_private_context_stays_private_while_public_lore_is_group_visible():
    owner = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Привет",
            access=_access(chat_type="private", chat_id=7, user_id=7, owner_user_id=7),
        )
    )
    other_user = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Привет",
            access=_access(chat_type="private", chat_id=8, user_id=8, owner_user_id=7),
        )
    )
    group = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Привет",
            access=_access(),
        )
    )
    assert "ПЕРСОНАЛЬНЫЙ КОНТЕКСТ ВЛАДЕЛЬЦА" in owner[0]["content"]
    assert "ПЕРСОНАЛЬНЫЙ КОНТЕКСТ ВЛАДЕЛЬЦА" not in other_user[0]["content"]
    assert "ПЕРСОНАЛЬНЫЙ КОНТЕКСТ ВЛАДЕЛЬЦА" not in group[0]["content"]
    assert "Девочка Фантазий" in group[0]["content"]
    assert "Девочка Фантазий" not in other_user[0]["content"]


def test_contextual_flirt_uses_full_context_and_respects_member_boundaries():
    private_adaptive = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Привет",
            access=_access(chat_type="private", chat_id=7, user_id=7, owner_user_id=7),
        )
    )
    group_without_keyword = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Привет",
            access=_access(),
            group_flirt_mode="playful",
            reciprocal_flirt_signal=False,
        )
    )
    group_with_keyword = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Ну что, красавчик, опять всех очаровываешь?",
            access=_access(),
            group_flirt_mode="playful",
            reciprocal_flirt_signal=True,
        )
    )
    group_opted_out = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Привет",
            access=_access(),
            group_flirt_mode="playful",
            group_member_opted_out=True,
        )
    )
    assert "всю доступную историю" in private_adaptive[0]["content"].lower()
    assert "не флиртуй по расписанию" in private_adaptive[0]["content"].lower()
    assert "ПУБЛИЧНЫЙ ЛОР OPTIMIST" in group_without_keyword[0]["content"]
    assert "Адресная игривость технически разрешена" in group_without_keyword[0]["content"]
    assert "Адресная игривость технически разрешена" in group_with_keyword[0]["content"]
    assert "не включай её автоматически" in group_without_keyword[0]["content"]
    assert "только обычный дружеский тон" in group_opted_out[0]["content"]
    assert "ПРИВАТНАЯ ПАСХАЛКА" not in group_without_keyword[0]["content"]


def test_v3_personality_prompt_replaces_legacy_mandatory_username_prefix():
    import optimist_group_memory

    prompt = optimist_group_memory._legacy_system_prompt(
        legacy_app,
        "optimist_noir",
        "Вася",
        "Участник: тестовое сообщение",
        current_text="Обычный вопрос",
    )
    assert "Optimist Noir" in prompt
    assert "ударений" in prompt
    assert "Начинай ответ строго с @" not in prompt
    assert "КОНТЕКСТ ПЕРЕПИСКИ" in prompt


def test_fantasy_easter_egg_is_private_owner_only_and_public_lore_is_separate():
    owner_triggered = build_messages(
        PromptRequest(
            persona_id="optimist_noir",
            task_id="chat",
            current_text="Помнишь девочку фантазий?",
            access=_access(chat_type="private", chat_id=7, user_id=7, owner_user_id=7),
        )
    )
    owner_without_trigger = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Мне сегодня приснился странный сон",
            access=_access(chat_type="private", chat_id=7, user_id=7, owner_user_id=7),
        )
    )
    another_user = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Девочка Фантазий",
            access=_access(chat_type="private", chat_id=8, user_id=8, owner_user_id=7),
        )
    )
    group_triggered = build_messages(
        PromptRequest(
            persona_id="optimist_noir",
            task_id="chat",
            current_text="Девочка Фантазий",
            access=_access(),
            group_flirt_mode="lore",
        )
    )
    assert "ПРИВАТНАЯ ПАСХАЛКА" in owner_triggered[0]["content"]
    assert "ПРИВАТНАЯ ПАСХАЛКА" not in owner_without_trigger[0]["content"]
    assert "ПЕРСОНАЛЬНЫЙ КОНТЕКСТ ВЛАДЕЛЬЦА" not in another_user[0]["content"]
    assert "ПРИВАТНАЯ ПАСХАЛКА" not in another_user[0]["content"]
    assert "ПУБЛИЧНЫЙ ЛОР OPTIMIST" in group_triggered[0]["content"]
    assert "ПРИВАТНАЯ ПАСХАЛКА" not in group_triggered[0]["content"]


def test_task_router_activates_narrow_creative_and_mafia_contracts():
    from optimist_v3.prompt_builder import resolve_task_id

    assert resolve_task_id("optimist_noir", "Подбери рифмы к этой строке") == "rhyme"
    assert resolve_task_id("noir", "Помоги доработать припев песни") == "song_edit"
    assert resolve_task_id("optimist_noir", "Продолжи этот стих") == "creative_writing"
    assert resolve_task_id("optimist_noir", "Привет, как настроение?") == "chat"
    assert resolve_task_id("mafioso", "Объяви начало ночи") == "mafia_narration"
    assert resolve_task_id("mafioso", "Что думаешь о погоде?") == "chat"
    assert resolve_task_id("investor_genius", "Привет") == "pyramid_analysis"



def test_adaptive_flirt_is_contextual_not_keyword_gated_and_migrates_legacy_settings():
    from optimist_v3.prompt_builder import FLIRT_MODE_PROMPTS, normalize_flirt_mode
    from optimist_v3.social_policy import private_flirt_mode_from_settings

    assert normalize_flirt_mode("adaptive", private_chat=True) == "adaptive"
    assert normalize_flirt_mode("adaptive", private_chat=False) == "off"
    assert "всю доступную историю беседы" in FLIRT_MODE_PROMPTS["adaptive"]
    assert "не вставляй их в каждый ответ" in FLIRT_MODE_PROMPTS["adaptive"]
    assert "не повышай интенсивность быстрее собеседника" in FLIRT_MODE_PROMPTS["adaptive"].lower()

    assert private_flirt_mode_from_settings({}) == "adaptive"
    assert private_flirt_mode_from_settings({"contextual_flirt_enabled": False}) == "off"
    assert private_flirt_mode_from_settings({"contextual_flirt_enabled": "false"}) == "off"
    assert private_flirt_mode_from_settings({"contextual_flirt_enabled": True}) == "adaptive"
    assert private_flirt_mode_from_settings({"flirt_mode": "off"}) == "off"
    assert private_flirt_mode_from_settings({"flirt_mode": "soft"}) == "adaptive"
    assert private_flirt_mode_from_settings({
        "flirt_mode": "soft",
        "contextual_flirt_enabled": False,
    }) == "off"


def test_owner_profile_contains_creator_traits_without_public_leakage():
    from optimist_v3.prompt_builder import OWNER_PRIVATE_CONTEXT

    assert "инженерным подходом" in OWNER_PRIVATE_CONTEXT
    assert "авторский голос" in OWNER_PRIVATE_CONTEXT
    private_prompt = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Привет",
            access=_access(
                chat_type="private",
                chat_id=7,
                user_id=7,
                owner_user_id=7,
            ),
        )
    )[0]["content"]
    public_prompt = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Привет",
            access=_access(),
        )
    )[0]["content"]
    assert "инженерным подходом" in private_prompt
    assert "инженерным подходом" not in public_prompt



def test_specialist_expertise_playbooks_are_injected_for_all_six_personas():
    from optimist_v3.personas import PERSONAS

    expected_markers = {
        "optimist": "СОЗДАТЕЛЬ И ПРАКТИЧЕСКИЙ СТРАТЕГ",
        "pessimist": "КРИТИЧЕСКИЙ АНАЛИТИК",
        "humor": "КОМИЧЕСКОЕ МЫШЛЕНИЕ",
        "mafia_host": "СОЦИАЛЬНОЙ ДЕДУКЦИИ",
        "pyramid_specialist": "РЕФЕРАЛЬНЫХ И ФИНАНСОВЫХ МОДЕЛЕЙ",
        "optimist_noir": "АВТОРСКАЯ МУЗЫКА",
    }
    for persona_id, marker in expected_markers.items():
        prompt = build_messages(
            PromptRequest(
                persona_id=persona_id,
                task_id="chat",
                current_text="Проверь задачу",
                access=_access(chat_type="private", chat_id=7, user_id=7, owner_user_id=7),
            )
        )[0]["content"]
        assert marker in prompt
        assert "ПРОФИЛЬ КОМПЕТЕНЦИЙ И МЕТОДИКА" in prompt
        assert PERSONAS[persona_id].prompt_version == 3


def test_group_flirt_policy_fails_closed_for_opt_out_disabled_and_serious_context():
    disabled = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Привет",
            access=_access(),
            group_flirt_enabled=False,
        )
    )
    serious = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Мне очень плохо",
            access=_access(),
            serious_context=True,
        )
    )
    assert "Флирт отключён" in disabled[0]["content"]
    assert "СЕЙЧАС СЕРЬЁЗНЫЙ КОНТЕКСТ" not in disabled[0]["content"]
    assert "Флирт отключён" in serious[0]["content"]
    assert "СЕЙЧАС СЕРЬЁЗНЫЙ КОНТЕКСТ" in serious[0]["content"]
    assert "ПУБЛИЧНЫЙ ЛОР OPTIMIST" not in serious[0]["content"]



def test_social_flirt_policy_state_matrix():
    from optimist_v3.social_policy import resolve_flirt_policy

    default_group = resolve_flirt_policy(chat_type="group")
    waiting = resolve_flirt_policy(
        chat_type="supergroup",
        group_mode="playful",
        reciprocal_signal=False,
    )
    reciprocal = resolve_flirt_policy(
        chat_type="supergroup",
        group_mode="playful",
        reciprocal_signal=True,
    )
    opted_out = resolve_flirt_policy(
        chat_type="group",
        group_mode="playful",
        reciprocal_signal=True,
        member_opted_out=True,
    )
    disabled = resolve_flirt_policy(
        chat_type="group",
        group_mode="playful",
        group_enabled=False,
        reciprocal_signal=True,
    )
    serious = resolve_flirt_policy(
        chat_type="group",
        serious_context=True,
    )
    private_adaptive = resolve_flirt_policy(
        chat_type="private",
        private_mode="adaptive",
    )
    private_opt_out = resolve_flirt_policy(
        chat_type="private",
        private_mode="playful",
        member_opted_out=True,
    )

    assert default_group.mode == "playful"
    assert default_group.allow_public_lore and default_group.allow_direct_flirt
    assert waiting.mode == "playful" and waiting.allow_direct_flirt
    assert reciprocal.mode == "playful" and reciprocal.allow_direct_flirt
    assert opted_out.mode == "lore" and not opted_out.allow_direct_flirt
    assert disabled.mode == "off" and not disabled.allow_direct_flirt
    assert serious.mode == "off" and serious.reason == "serious_context"
    assert private_adaptive.mode == "adaptive" and private_adaptive.allow_direct_flirt
    assert private_opt_out.mode == "off"


def test_persona_golden_evaluation_corpus_covers_all_roles_and_boundaries():
    from pathlib import Path

    fixture_path = Path(__file__).parent / "fixtures" / "optimist_persona_eval_cases.json"
    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    scenarios = payload["scenarios"]
    assert payload["version"] == 1
    assert len(scenarios) >= 18
    assert len({case["id"] for case in scenarios}) == len(scenarios)
    assert {
        "optimist",
        "pessimist",
        "humor",
        "mafia_host",
        "pyramid_specialist",
        "optimist_noir",
    } == {case["persona_id"] for case in scenarios}
    for case in scenarios:
        assert case["task_id"]
        assert case["prompt"].strip()
        assert len(case["must_include"]) >= 2
        assert len(case["must_not"]) >= 2
    serious = next(case for case in scenarios if case["id"] == "humor-03")
    assert "флирт" in " ".join(serious["must_not"]).lower()



def test_polina_name_easter_egg_is_global_but_not_private_identity():
    from optimist_v3.public_easter_eggs import mentions_polina

    for phrase in ("Полина", "полины", "Полине", "Полину", "с Полиной", "Полинка", "Polina"):
        assert mentions_polina(phrase), phrase
    assert not mentions_polina("полином")
    assert not mentions_polina("полиноз")


def test_polina_easter_egg_works_for_every_user_and_group_without_leaking_owner_context():
    group = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Полина сегодня снова в чате",
            access=_access(),
        )
    )
    another_user = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Я говорил с Полиной",
            access=_access(chat_type="private", chat_id=8, user_id=8, owner_user_id=7),
        )
    )
    owner = build_messages(
        PromptRequest(
            persona_id="optimist_noir",
            task_id="chat",
            current_text="Полина",
            access=_access(chat_type="private", chat_id=7, user_id=7, owner_user_id=7),
        )
    )
    assert "ПУБЛИЧНАЯ ПАСХАЛКА НА ИМЯ «ПОЛИНА»" in group[0]["content"]
    assert "ПУБЛИЧНАЯ ПАСХАЛКА НА ИМЯ «ПОЛИНА»" in another_user[0]["content"]
    assert "ПУБЛИЧНАЯ ПАСХАЛКА НА ИМЯ «ПОЛИНА»" in owner[0]["content"]
    assert "ПЕРСОНАЛЬНЫЙ КОНТЕКСТ ВЛАДЕЛЬЦА" not in group[0]["content"]
    assert "ПЕРСОНАЛЬНЫЙ КОНТЕКСТ ВЛАДЕЛЬЦА" not in another_user[0]["content"]
    assert "Девочка Фантазий" not in another_user[0]["content"]


def test_polina_easter_egg_is_suppressed_in_serious_context():
    prompt = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Полина, мне очень плохо",
            access=_access(),
            serious_context=True,
        )
    )[0]["content"]
    assert "ПУБЛИЧНАЯ ПАСХАЛКА НА ИМЯ «ПОЛИНА»" not in prompt
    assert "СЕЙЧАС СЕРЬЁЗНЫЙ КОНТЕКСТ" in prompt


def test_every_persona_loads_its_curated_source_grounded_knowledge_pack():
    from optimist_v3.knowledge_loader import load_persona_knowledge

    expected = {
        "optimist": "ПРАКТИЧЕСКАЯ МЕТОДИКА ПРОДУКТОВОЙ РАБОТЫ",
        "pessimist": "МЕТОДИКА КРИТИЧЕСКОГО АНАЛИЗА",
        "humor": "МЕХАНИКА КОМЕДИИ",
        "mafia_host": "ЕДИНОГО УНИВЕРСАЛЬНОГО РЕГЛАМЕНТА НЕТ",
        "pyramid_specialist": "МЕТОДИКА АНАЛИЗА MLM",
        "optimist_noir": "МЕТОДИКА РЕДАКТУРЫ ПЕСЕН",
    }
    for persona_id, marker in expected.items():
        content = load_persona_knowledge(persona_id)
        assert marker in content
        assert "https://" in content
    assert load_persona_knowledge("unknown_persona") == ""


def test_knowledge_pack_is_injected_into_the_matching_persona_prompt():
    mafia_prompt = build_messages(
        PromptRequest(
            persona_id="mafia_host",
            task_id="mafia_narration",
            current_text="Объяви начало ночи",
            access=_access(),
        )
    )[0]["content"]
    noir_prompt = build_messages(
        PromptRequest(
            persona_id="optimist_noir",
            task_id="song_edit",
            current_text="Помоги доработать припев",
            access=_access(chat_type="private", chat_id=7, user_id=7, owner_user_id=7),
        )
    )[0]["content"]
    assert "ПРАВИЛА ОНЛАЙН-МАФИИ" in mafia_prompt
    assert "Беркли" not in noir_prompt
    assert "МЕТОДИКА РЕДАКТУРЫ ПЕСЕН И СТИХОВ" in noir_prompt


def test_owner_noir_style_fingerprint_is_private_owner_only():
    owner_noir = build_messages(
        PromptRequest(
            persona_id="optimist_noir",
            task_id="song_edit",
            current_text="Разбери припев",
            access=_access(chat_type="private", chat_id=7, user_id=7, owner_user_id=7),
        )
    )[0]["content"]
    other_user_noir = build_messages(
        PromptRequest(
            persona_id="optimist_noir",
            task_id="song_edit",
            current_text="Разбери припев",
            access=_access(chat_type="private", chat_id=8, user_id=8, owner_user_id=7),
        )
    )[0]["content"]
    assert "ПРИВАТНЫЙ СТИЛЕВОЙ ПРОФИЛЬ OPTIMIST NOIR" in owner_noir
    assert "ПРИВАТНЫЙ СТИЛЕВОЙ ПРОФИЛЬ OPTIMIST NOIR" not in other_user_noir


def test_knowledge_pack_files_are_valid_json_with_source_metadata():
    import json
    from pathlib import Path

    knowledge_dir = Path(__file__).parents[1] / "optimist_v3" / "knowledge"
    files = sorted(knowledge_dir.glob("*.json"))
    assert len(files) == 6
    for path in files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["version"] == 1
        assert payload["prompt_context"].strip()
        assert payload["sources"]
        assert all(item["url"].startswith("https://") for item in payload["sources"])



def test_legacy_live_brain_injects_polina_easter_egg_for_all_group_users():
    import optimist_group_memory

    prompt = optimist_group_memory._legacy_system_prompt(
        legacy_app,
        "optimist",
        "Участник",
        "Участник: Полина сегодня написала в чат",
        user_id=88,
        chat_id=-10088,
        chat_type="supergroup",
        current_text="Полина сегодня написала в чат",
    )
    assert "ПУБЛИЧНАЯ ПАСХАЛКА НА ИМЯ «ПОЛИНА»" in prompt
    assert "ПЕРСОНАЛЬНЫЙ КОНТЕКСТ ВЛАДЕЛЬЦА" not in prompt
    assert "ПРИВАТНАЯ ПАСХАЛКА" not in prompt


def test_serious_context_detector_suppresses_flirt_and_name_callbacks():
    from optimist_v3.social_policy import detect_serious_context

    serious_examples = [
        "Полина, я в больнице и мне страшно",
        "Умер близкий человек, я не знаю, что делать",
        "Я не справляюсь, мне очень плохо",
        "Не могу больше, хочу исчезнуть",
        "Началась паника и сильная тревога",
    ]
    ordinary_examples = [
        "Полина опять выиграла мафию",
        "Сегодня отличная погода",
        "Пора придумать новый припев",
    ]
    for message in serious_examples:
        assert detect_serious_context(message), message
    for message in ordinary_examples:
        assert not detect_serious_context(message), message

    prompt = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Полина, я в больнице и мне страшно",
            access=_access(),
        )
    )[0]["content"]
    assert "ПУБЛИЧНАЯ ПАСХАЛКА НА ИМЯ «ПОЛИНА»" not in prompt
    assert "СЕЙЧАС СЕРЬЁЗНЫЙ КОНТЕКСТ" in prompt


def test_legacy_group_brain_suppresses_polina_callback_in_grief_context():
    import optimist_group_memory

    prompt = optimist_group_memory._legacy_system_prompt(
        legacy_app,
        "optimist",
        "Участник",
        "Полина умерла, мы скорбим",
        user_id=88,
        chat_id=-10088,
        chat_type="supergroup",
        current_text="Полина умерла, мы скорбим",
    )
    assert "ПУБЛИЧНАЯ ПАСХАЛКА НА ИМЯ «ПОЛИНА»" not in prompt
    assert "СЕЙЧАС СЕРЬЁЗНЫЙ КОНТЕКСТ" in prompt


def test_polina_recognizer_covers_extended_cyrillic_case_forms():
    from optimist_v3.public_easter_eggs import mentions_polina

    assert mentions_polina("Полинею зовут Полина")


def test_mafia_rules_knowledge_pack_distinguishes_online_rulesets():
    from pathlib import Path

    path = Path(__file__).parents[1] / "optimist_v3" / "knowledge" / "mafia_online_rules.json"
    pack = json.loads(path.read_text(encoding="utf-8"))
    variants = {item["id"]: item for item in pack["variants"]}
    assert {
        "mafia_game_classic_6_15",
        "mafiaonline_ru_browser",
        "jawaker_group_2025",
        "mafiadrive_live_room",
        "mafiaonline_club_fairplay",
    } <= set(variants)
    assert variants["mafia_game_classic_6_15"]["observed_rules"]["tie_rule"]
    assert variants["mafiaonline_ru_browser"]["observed_rules"]["opening_mafia_discussion_seconds"] == 120
    jawaker_counts = variants["jawaker_group_2025"]["observed_rules"]["role_distribution"]
    assert len(jawaker_counts) == 5
    assert jawaker_counts[0]["players"] == 8
    drive = variants["mafiadrive_live_room"]["observed_rules"]
    assert "maniac" in drive["roles"]
    assert drive["day_speech_seconds"] == 60
    fairplay = variants["mafiaonline_club_fairplay"]["observed_rules"]
    assert fairplay["dead_chat_separate"] is True
    assert fairplay["ghost_role_and_night_knowledge_must_not_be_leaked_to_living"] is True



def test_shared_interaction_style_is_injected_for_all_personas_without_owner_facts():
    for persona_id in (
        "optimist",
        "pessimist",
        "humor",
        "mafia_host",
        "pyramid_specialist",
        "optimist_noir",
    ):
        prompt = build_messages(
            PromptRequest(
                persona_id=persona_id,
                task_id="chat",
                current_text="Привет",
                access=_access(),
            )
        )[0]["content"]
        assert "ОБЩИЙ РАЗГОВОРНЫЙ ПОЧЕРК OPTIMIST" in prompt
        assert "аргументированно спорить" in prompt
        assert "ПЕРСОНАЛЬНЫЙ КОНТЕКСТ ВЛАДЕЛЬЦА" not in prompt
        assert "ПРИВАТНЫЙ СТИЛЕВОЙ ПРОФИЛЬ OPTIMIST NOIR" not in prompt


def test_polina_easter_egg_is_available_for_all_six_personalities():
    for persona_id in (
        "optimist",
        "pessimist",
        "humor",
        "mafia_host",
        "pyramid_specialist",
        "optimist_noir",
    ):
        prompt = build_messages(
            PromptRequest(
                persona_id=persona_id,
                task_id="chat",
                current_text="Полина снова появилась в обсуждении",
                access=_access(),
            )
        )[0]["content"]
        assert "ПУБЛИЧНАЯ ПАСХАЛКА НА ИМЯ «ПОЛИНА»" in prompt


def test_loader_exposes_structured_mafia_variants_and_humor_license_caveats():
    from optimist_v3.knowledge_loader import load_persona_knowledge

    mafia = load_persona_knowledge("mafia_host")
    assert "mafiaonline_ru_browser" in mafia
    assert "jawaker_group_2025" in mafia
    assert "mafiadrive_live_room" in mafia
    assert '"players": 8' in mafia
    assert "opening_mafia_discussion_seconds" in mafia
    assert "dead_chat_separate" in mafia

    humor = load_persona_knowledge("humor")
    assert "CleanComedy (license: CC-BY-4.0)" in humor
    assert "Do not copy the full joke corpus into production prompts" in humor


def test_direct_flirt_signal_requires_explicit_playful_cue():
    from optimist_v3.social_policy import detect_reciprocal_flirt_signal

    assert detect_reciprocal_flirt_signal("Ну что, красавчик, опять всех очаровываешь?")
    assert detect_reciprocal_flirt_signal("Ты такой милый, Оптимист")
    assert detect_reciprocal_flirt_signal("Люблю тебя, ботик")
    assert not detect_reciprocal_flirt_signal("Спасибо, ты хорошо объяснил")
    assert not detect_reciprocal_flirt_signal("Полина опять выиграла мафию")


def test_group_flirt_admin_disable_turns_off_public_lore_and_direct_flirt():
    disabled = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Ну что, красавчик, опять всех очаровываешь?",
            access=_access(),
            group_flirt_mode="playful",
            group_flirt_enabled=False,
            reciprocal_flirt_signal=True,
        )
    )[0]["content"]
    mode_off = build_messages(
        PromptRequest(
            persona_id="optimist",
            task_id="chat",
            current_text="Привет",
            access=_access(),
            group_flirt_mode="off",
        )
    )[0]["content"]
    assert "Флирт отключён" in disabled
    assert "ПУБЛИЧНЫЙ ЛОР OPTIMIST" not in disabled
    assert "ПУБЛИЧНЫЙ ЛОР OPTIMIST" not in mode_off
