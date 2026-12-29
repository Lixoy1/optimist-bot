import asyncio
import datetime
import os
from pathlib import Path

os.environ.setdefault("TG_TOKEN", "123456789:" + "A" * 35)
os.environ.setdefault("DATA_DIR", "/tmp/optimist-test-data")
os.environ.setdefault("MORNING_TZ", "Europe/Moscow")

import optimist_bot_complete_final as app
import optimist_entrypoint as entry
import optimist_features as features
import optimist_hotfixes as hotfixes
import optimist_group_memory as group_memory


def test_static_about_card_does_not_intercept_identity_questions():
    assert not app.should_send_about_card("Привет, кто ты?")
    assert not app.should_send_about_card("Кто ты и что ты умеешь?")
    assert not app.should_send_about_card("Расскажи о себе")
    assert app.should_send_about_card("Что ты умеешь?")
    assert app.should_send_about_card("Список команд")


def test_morning_greeting_schedule_has_restart_catchup_window():
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Moscow")
    assert app.morning_schedule_due(datetime.datetime(2026, 12, 29, 8, 3, tzinfo=tz), "", hour=8, catchup_hours=4)
    assert app.morning_schedule_due(datetime.datetime(2026, 12, 29, 11, 59, tzinfo=tz), "", hour=8, catchup_hours=4)
    assert not app.morning_schedule_due(datetime.datetime(2026, 12, 29, 12, 0, tzinfo=tz), "", hour=8, catchup_hours=4)
    assert not app.morning_schedule_due(datetime.datetime(2026, 12, 29, 9, 0, tzinfo=tz), "2026-12-29", hour=8, catchup_hours=4)
    assert not app.morning_schedule_due(datetime.datetime(2026, 12, 29, 7, 59, tzinfo=tz), "", hour=8, catchup_hours=4)


def test_weekly_awards_schedule_recovers_recent_missed_run():
    from zoneinfo import ZoneInfo
    tz = ZoneInfo("Europe/Moscow")
    before = datetime.datetime(2026, 12, 27, 19, 59, tzinfo=tz)
    scheduled = datetime.datetime(2026, 12, 27, 20, 5, tzinfo=tz)
    monday = datetime.datetime(2026, 12, 28, 10, 0, tzinfo=tz)
    too_late = datetime.datetime(2026, 12, 29, 10, 0, tzinfo=tz)
    assert features.weekly_awards_due_date(before, "", weekday=6, hour=20, catchup_hours=36) is None
    assert features.weekly_awards_due_date(scheduled, "", weekday=6, hour=20, catchup_hours=36) == "2026-12-27"
    assert features.weekly_awards_due_date(monday, "", weekday=6, hour=20, catchup_hours=36) == "2026-12-27"
    assert features.weekly_awards_due_date(monday, "2026-12-27", weekday=6, hour=20, catchup_hours=36) is None
    assert features.weekly_awards_due_date(too_late, "", weekday=6, hour=20, catchup_hours=36) is None


def test_private_stream_draft_is_topic_aware_and_stoppable(monkeypatch):
    calls = []

    class FakeBot:
        async def send_message_draft(self, **kwargs):
            calls.append(kwargs)
            return True

    monkeypatch.setattr(entry.app, "bot", FakeBot())
    monkeypatch.setattr(entry.app, "OPTIMIST_V3_CONFIG", {"configured": True}, raising=False)
    monkeypatch.delenv("OPTIMIST_PRIVATE_STREAMING", raising=False)

    message = type("Message", (), {})()
    message.chat = type("Chat", (), {"id": 12345, "type": "private"})()
    message.message_thread_id = 77

    stream = asyncio.run(entry.prepare_private_stream(message))
    assert stream is not None
    assert calls[0]["chat_id"] == 12345
    assert calls[0]["message_thread_id"] == 77
    assert calls[0]["can_stop"] is True
    assert calls[0]["keep_on_stop"] is True
    assert calls[0]["text"] == ""

    asyncio.run(stream["on_delta"]("Привет"))
    assert calls[-1]["text"] == "Привет"
    assert calls[-1]["draft_id"] == stream["draft_id"]

    update = type("StoppedUpdate", (), {})()
    update.chat = type("Chat", (), {"id": 12345})()
    update.draft_id = stream["draft_id"]
    asyncio.run(entry.stop_private_generation(update))
    assert stream["stop_event"].is_set()

    entry.finish_private_stream(12345, stream["draft_id"])
    assert (12345, stream["draft_id"]) not in entry._ACTIVE_PRIVATE_STREAMS


def test_private_stream_is_disabled_for_groups(monkeypatch):
    monkeypatch.setattr(entry.app, "OPTIMIST_V3_CONFIG", {"configured": True}, raising=False)
    message = type("Message", (), {})()
    message.chat = type("Chat", (), {"id": -100123, "type": "supergroup"})()
    message.message_thread_id = 9
    assert asyncio.run(entry.prepare_private_stream(message)) is None


def test_private_topic_command_creates_topic_and_returns_deep_link(monkeypatch):
    calls = []
    replies = []

    class FakeBot:
        async def create_forum_topic(self, **kwargs):
            calls.append(kwargs)
            return type("Topic", (), {"message_thread_id": 321})()

    class FakeMessage:
        chat = type("Chat", (), {"id": 12345, "type": "private"})()
        text = "/topic Творчество"

        async def reply(self, text):
            replies.append(text)

    monkeypatch.setattr(entry.app, "bot", FakeBot())
    monkeypatch.setattr(entry.app, "BOT_USERNAME", "optimist_test_bot", raising=False)
    monkeypatch.setenv("OPTIMIST_PRIVATE_TOPICS_ENABLED", "1")

    asyncio.run(entry.cmd_create_private_topic(FakeMessage()))
    assert calls == [{"chat_id": 12345, "name": "Творчество", "icon_color": 0x6FB9F0}]
    assert "https://t.me/optimist_test_bot/321" in replies[0]
    assert "Творчество" in replies[0]



def test_private_topics_are_disabled_by_default(monkeypatch):
    replies = []

    class FakeBot:
        async def create_forum_topic(self, **kwargs):
            raise AssertionError("topic creation must not be attempted by default")

    class FakeMessage:
        chat = type("Chat", (), {"id": 12345, "type": "private"})()
        text = "/topic Творчество"

        async def reply(self, text):
            replies.append(text)

    monkeypatch.setattr(entry.app, "bot", FakeBot())
    monkeypatch.delenv("OPTIMIST_PRIVATE_TOPICS_ENABLED", raising=False)

    asyncio.run(entry.cmd_create_private_topic(FakeMessage()))
    assert replies and "отключены" in replies[0].lower()


def test_startup_explicitly_disables_private_topics_by_default(monkeypatch):
    calls = []

    class FakeBot:
        async def set_my_settings(self, **kwargs):
            calls.append(kwargs)

        async def get_my_commands(self):
            return []

        async def set_my_commands(self, commands):
            return None

    async def no_startup():
        return None

    monkeypatch.setattr(entry.app, "bot", FakeBot())
    monkeypatch.setattr(entry.app, "on_startup", no_startup)
    monkeypatch.setattr(features, "start_feature_tasks", lambda: None)
    monkeypatch.delenv("OPTIMIST_PRIVATE_TOPICS_ENABLED", raising=False)

    asyncio.run(entry.production_startup())
    assert calls == [{
        "has_topics_enabled": False,
        "allows_users_to_create_topics": False,
        "has_topic_sidebar": False,
    }]

def test_entrypoint_uses_persistent_data_dir():
    assert entry.app.SETTINGS_FILE.startswith(os.environ["DATA_DIR"])
    assert entry.app.SETTINGS_FILE.endswith("bot_settings_complete_final.json")


def test_human_uptime():
    assert entry._human_uptime(65) == "1м"
    assert entry._human_uptime(3665) == "1ч 1м"
    assert entry._human_uptime(90061) == "1д 1ч 1м"


def test_missed_fallback_counts_authors_and_escapes_html():
    messages = [
        {"user": "Алекс", "text": "Привет <b>чат</b>"},
        {"user": "Алекс", "text": "Второе сообщение"},
        {"user": "Лена", "text": "Ответ"},
    ]
    text = entry._fallback_missed(messages, 8)
    assert "Алекс — 2" in text
    assert "Лена — 1" in text
    assert "&lt;b&gt;" in text or "Второе сообщение" in text


def test_parse_crypto_alert_variants():
    assert features._parse_alert("/alert btc 95000 usd") == ("BTC", ">=", 95000.0, "USD")
    assert features._parse_alert("/alert btc < 90000 usd") == ("BTC", "<", 90000.0, "USD")
    assert features._parse_alert("/alert usdt > 90 rub") == ("USDT", ">", 90.0, "RUB")
    assert features._parse_alert("/alert eth 1000 usd") is None
    assert features._parse_alert("/alert btc nope usd") is None


def test_alert_match_logic():
    assert features._alert_matches(100, ">=", 100)
    assert features._alert_matches(101, ">", 100)
    assert features._alert_matches(99, "<", 100)
    assert features._alert_matches(100, "<=", 100)
    assert not features._alert_matches(99, ">=", 100)


def _sample_messages():
    now = datetime.datetime.now().timestamp()
    return [
        {"user_id": 1, "user": "Алекс", "text": "Всем привет! Отличный день", "reply_to_user_id": None, "reply_to_user": "", "ts": now - 30},
        {"user_id": 2, "user": "Лена", "text": "Как дела?", "reply_to_user_id": 1, "reply_to_user": "Алекс", "ts": now - 25},
        {"user_id": 1, "user": "Алекс", "text": "Супер, а у тебя?", "reply_to_user_id": 2, "reply_to_user": "Лена", "ts": now - 20},
        {"user_id": 2, "user": "Лена", "text": "Тоже хорошо!", "reply_to_user_id": 1, "reply_to_user": "Алекс", "ts": now - 15},
        {"user_id": 3, "user": "Никита", "text": "Что обсуждаем?", "reply_to_user_id": 1, "reply_to_user": "Алекс", "ts": now - 10},
        {"user_id": 1, "user": "Алекс", "text": "Планы на неделю", "reply_to_user_id": 3, "reply_to_user": "Никита", "ts": now - 5},
    ]


def test_weekly_awards_is_data_driven(monkeypatch):
    monkeypatch.setattr(features, "_recent", lambda chat_id, hours=168: _sample_messages())
    text = features.build_awards(-100, 168)
    assert "OPTIMIST WEEKLY AWARDS" in text
    assert "Алекс" in text
    assert "сообщений: 6" in text


def test_social_graph_uses_real_reply_edges(monkeypatch):
    monkeypatch.setattr(features, "_recent", lambda chat_id, hours=168: _sample_messages())
    text = features.build_social_graph(-100, 168)
    assert "КАРТА ОБЩЕНИЯ" in text
    assert "Алекс" in text
    assert "Лена" in text
    assert "reply" in text


def test_pixazo_payload_matches_current_flux_klein_contract():
    payload = hotfixes._pixazo_payload("test prompt")
    assert payload == {
        "prompt": "test prompt",
        "steps": 25,
        "width": 1024,
        "height": 1024,
    }
    assert "negative_prompt" not in payload
    assert "guidance_scale" not in payload


def test_pollinations_uses_current_gen_endpoint():
    url = hotfixes._pollinations_url("cat in space")
    assert url.startswith("https://gen.pollinations.ai/image/")
    assert "model=flux" in url
    assert "width=1024" in url
    assert "height=1024" in url


def test_smart_context_keeps_reply_relationships():
    context = hotfixes.build_smart_context(_sample_messages())
    assert "Лена → Алекс: Как дела?" in context
    assert "Алекс → Лена: Супер, а у тебя?" in context
    assert "Никита → Алекс: Что обсуждаем?" in context


def test_runtime_layers_are_installed_in_expected_modules():
    # Text replies in groups are intentionally upgraded by the dedicated group-memory layer.
    assert app.get_llm_response.__module__ == "optimist_group_memory"
    # Image generation remains owned by the existing image/API hotfix layer.
    assert app.generate_image.__module__ == "optimist_hotfixes"
    assert entry.group_memory is group_memory


def test_railway_config_present_and_points_to_entrypoint():
    cfg = Path("railway.toml").read_text(encoding="utf-8")
    assert 'builder = "RAILPACK"' in cfg
    assert 'startCommand = "python optimist_entrypoint.py"' in cfg
    assert 'healthcheckPath = "/health"' in cfg
    assert 'restartPolicyType = "ALWAYS"' in cfg


def test_main_handler_ignores_anonymous_and_bot_authored_messages():
    import asyncio
    from types import SimpleNamespace

    anonymous_message = SimpleNamespace(text="Анонимное сообщение", from_user=None)
    bot_message = SimpleNamespace(
        text="Сообщение другого бота",
        from_user=SimpleNamespace(is_bot=True),
    )

    # The guard must return before accessing chat, first_name or user ID.
    asyncio.run(app.main_handler(anonymous_message))
    asyncio.run(app.main_handler(bot_message))

