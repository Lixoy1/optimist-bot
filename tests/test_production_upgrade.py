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
    assert "model=black-forest-labs%2Fflux.1-schnell" in url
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



def test_group_history_keeps_exact_telegram_reply_target():
    chat_id = -987654321
    app.chat_stats.pop(str(chat_id), None)
    app.update_chat_stats(
        chat_id,
        123,
        "Вот именно",
        user_name="Алекс",
        username="alex",
        reply_to_user_id=456,
        reply_to_user_name="Лена",
        message_id=1001,
        reply_to_message_id=1000,
        reply_to_message_text="Я вчера отправила заявку",
    )
    saved = app.get_recent_messages(chat_id, limit=1)[-1]
    assert saved["message_id"] == 1001
    assert saved["reply_to_message_id"] == 1000
    assert saved["reply_to_message_text"] == "Я вчера отправила заявку"


def test_ambient_chat_participation_requires_a_conversation_signal():
    assert app.is_ambient_candidate("Как думаете, стоит попробовать?")
    assert app.is_ambient_candidate("Вот это поворот, ахах 😂")
    assert not app.is_ambient_candidate("Доброе утро всем")
    assert not app.is_ambient_candidate("Ок")



def test_personal_ambient_mode_is_chat_and_user_scoped(monkeypatch):
    chat_id = -987654322
    other_chat_id = -987654323
    app.chat_settings.pop(str(chat_id), None)
    app.chat_settings.pop(str(other_chat_id), None)
    monkeypatch.setattr(app, "save_settings", lambda: None)

    app._set_user_ambient_mode(chat_id, 111, "quiet")
    app._set_user_ambient_mode(chat_id, 222, "chatty")

    assert app._get_user_ambient_mode(chat_id, 111) == "quiet"
    assert app._get_user_ambient_mode(chat_id, 222) == "chatty"
    assert app._get_user_ambient_mode(chat_id, 333) == "auto"

    app._set_user_ambient_mode(chat_id, 111, "auto")
    assert app._get_user_ambient_mode(chat_id, 111) == "auto"
    assert app.chat_settings[str(chat_id)]["ambient_user_modes"] == {"222": "chatty"}
    assert app._get_user_ambient_mode(other_chat_id, 222) == "auto"



def test_new_chat_settings_do_not_share_nested_mutable_defaults():
    first = -987654324
    second = -987654325
    app.chat_settings.pop(str(first), None)
    app.chat_settings.pop(str(second), None)

    first_settings = app.chat_settings[str(first)]
    second_settings = app.chat_settings[str(second)]
    first_settings["ambient_user_modes"]["555"] = "quiet"
    first_settings["horoscope_cache"]["daily"] = {"text": "first chat"}

    assert second_settings["ambient_user_modes"] == {}
    assert second_settings["horoscope_cache"] == {}



def test_photo_edit_commands_preserve_full_edit_instruction():
    cases = [
        "отредактируй фото: замени куртку на чёрный пиджак",
        "отредактируй изображение, оставь лицо без изменений",
        "измени фото: сделай фон летним",
        "измени изображение: убери лишний предмет",
        "измени фон на море",
        "поменяй фон на горы",
        "замени фон на светлую студию",
        "убери фон, оставь человека",
    ]
    for command in cases:
        normalized = hotfixes.normalize_draw_text(command)
        assert normalized is not None, command
        prompt, style, sticker_mode = app.parse_draw_prompt(normalized)
        assert prompt == command, (command, prompt)
        assert sticker_mode is False


def test_draw_prefix_still_strips_only_the_generation_command():
    prompt, style, sticker_mode = app.parse_draw_prompt("нарисуй мне рыжего кота в космосе")
    assert prompt == "рыжего кота в космосе"
    assert sticker_mode is False
    assert "realistic" in style


def test_draw_prefix_and_sticker_mode_remain_compatible():
    prompt, style, sticker_mode = app.parse_draw_prompt("сгенерируй стикер весёлый енот")
    assert prompt == "весёлый енот"
    assert "sticker" in style
    assert sticker_mode is True



def test_image_prompt_enhancer_preserves_explicit_constraints_and_calls_llm_once(monkeypatch):
    calls = []

    async def fake_ask_llm(system, user, max_tokens, temperature):
        calls.append((system, user, max_tokens, temperature))
        return "A single woman in the exact same red coat, standing before a white brick wall, vertical portrait."

    monkeypatch.setattr(app, "ask_llm", fake_ask_llm)
    result = asyncio.run(app.enhance_image_prompt(
        "Одна женщина в красном пальто перед белой кирпичной стеной, вертикальный портрет 4:5.",
        "natural photo",
    ))
    assert len(calls) == 1
    assert "Preserve the user's exact intent" in calls[0][0]
    assert "Never replace a specified background" in calls[0][0]
    assert "Do not add people, animals" in calls[0][0]
    assert "A single woman" in result
    assert "no watermark" in result


def test_image_prompt_enhancer_has_local_fallback_when_llm_is_unavailable(monkeypatch):
    calls = []

    async def unavailable(system, user, max_tokens, temperature):
        calls.append(user)
        return None

    monkeypatch.setattr(app, "ask_llm", unavailable)
    result = asyncio.run(app.enhance_image_prompt(
        "Сохрани белый фон, не добавляй людей, сделай вертикальный постер 4:5.",
        "minimalist",
    ))
    assert len(calls) == 1
    assert "Сохрани белый фон" in result
    assert "minimalist" in result
    assert "4:5" in result


def test_standalone_bot_pollinations_path_uses_current_bearer_endpoint(monkeypatch):
    jpeg = b"\xff\xd8\xffstandalone-pollinations-test"

    class Content:
        def __init__(self, body):
            self.body = body

        async def read(self, limit=-1):
            return self.body if limit is None or limit < 0 else self.body[:limit]

    class Response:
        status = 200
        headers = {"Content-Type": "image/jpeg"}
        content = Content(jpeg)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class Session:
        calls = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def get(self, url, headers=None, timeout=None):
            self.calls.append({"url": url, "headers": headers})
            return Response()

    session = Session()
    monkeypatch.setattr(app.aiohttp, "ClientSession", lambda *args, **kwargs: session)
    monkeypatch.setattr(app, "POLLINATIONS_API_KEY", "standalone-polli-key")
    monkeypatch.setattr(app, "POLLINATIONS_IMAGE_MODEL", "black-forest-labs/flux.1-schnell")
    result = asyncio.run(app.pollinations_generate_image_bytes("portrait poster 4:5"))
    assert result == jpeg
    assert len(session.calls) == 1
    call = session.calls[0]
    assert call["url"].startswith("https://gen.pollinations.ai/image/")
    assert "model=black-forest-labs%2Fflux.1-schnell" in call["url"]
    assert "width=895" in call["url"]
    assert "height=1120" in call["url"]
    assert call["headers"]["Authorization"] == "Bearer standalone-polli-key"


def test_standalone_bot_pollinations_is_disabled_without_api_key(monkeypatch):
    class ForbiddenSession:
        def __init__(self):
            self.called = False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def get(self, *args, **kwargs):
            self.called = True
            raise AssertionError("Pollinations should not be called without a key")

    session = ForbiddenSession()
    monkeypatch.setattr(app.aiohttp, "ClientSession", lambda: session)
    monkeypatch.setattr(app, "POLLINATIONS_API_KEY", "")
    result = asyncio.run(app.pollinations_generate_image_bytes("cat"))
    assert result is None
    assert session.called is False




def test_standalone_gemini_image_is_paid_opt_in_even_with_api_key(monkeypatch):
    monkeypatch.setattr(app, "GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(app, "IMAGE_ALLOW_PAID_GEMINI", False)

    async def forbidden(*args, **kwargs):
        raise AssertionError("Translation/API calls must not run while paid images are disabled")

    monkeypatch.setattr(app, "translate_to_english_for_image", forbidden)
    result = asyncio.run(app.gemini_generate_image_bytes("draw a cat"))
    assert result is None


def test_standalone_pixazo_rejects_invalid_image_payload(monkeypatch):
    class Content:
        async def read(self, limit=-1):
            body = b"<html>not an image</html>"
            return body if limit is None or limit < 0 else body[:limit]

    class Response:
        status = 200
        headers = {"Content-Type": "image/png"}
        content = Content()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(app, "PIXAZO_API_KEY", "test-pixazo-key")
    monkeypatch.setattr(app, "PIXAZO_ENDPOINT", "https://api.pixazo.example/generate")
    monkeypatch.setattr(app.aiohttp, "ClientSession", lambda *args, **kwargs: Session())
    result = asyncio.run(app.pixazo_generate_image_bytes("draw a cat"))
    assert result is None


def test_standalone_huggingface_rejects_invalid_image_payload(monkeypatch):
    class Content:
        async def read(self, limit=-1):
            body = b"<html>not an image</html>"
            return body if limit is None or limit < 0 else body[:limit]

    class Response:
        status = 200
        headers = {"Content-Type": "image/png"}
        content = Content()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(app, "HF_TOKEN", "test-hf-token")
    monkeypatch.setattr(app, "HF_IMAGE_ENDPOINT", "https://api.huggingface.example/{model}")
    monkeypatch.setattr(app.aiohttp, "ClientSession", lambda *args, **kwargs: Session())
    result = asyncio.run(app.huggingface_generate_image_bytes("draw a cat"))
    assert result is None
