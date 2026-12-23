import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from pathlib import Path
import tempfile

from nocturne.store import SQLiteStore

from nocturne.bot import (
    GAME_TERMS, NocturneApplication, build_guide_query, build_reply_context,
    should_retrieve_polina_memory,
    should_respond_in_group,
)


class ContextualGuideQueryTests(unittest.TestCase):
    def test_family_heirs_and_marriage_terms_are_game_queries(self):
        for phrase in (
            "Как развивать наследников?",
            "Когда лучше заключать брак детям?",
            "Что дают Ясли и Школа?",
            "Какое кольцо нужно для брака?",
        ):
            with self.subTest(phrase=phrase):
                self.assertRegex(phrase, GAME_TERMS)

    def test_named_wardens_are_game_queries_without_generic_game_words(self):
        for phrase in ("Рудра", "Carmilla", "Клео", "Erzsebet", "Аурелия"):
            with self.subTest(phrase=phrase):
                self.assertRegex(phrase, GAME_TERMS)

    def test_guild_modes_and_minigames_are_game_queries(self):
        for phrase in (
            "Как устроена Лига Смотрителей?",
            "Что делать в Тёмной пропасти?",
            "Как работает Venerate?",
            "Как фармить в Нижнем мире?",
            "Как проходить Кровавый прилив?",
        ):
            with self.subTest(phrase=phrase):
                self.assertRegex(phrase, GAME_TERMS)

    def test_follow_up_keeps_the_active_subject_for_guide_retrieval(self):
        history = [
            {"role": "user", "content": "Как развивать Смотрителя Lorenzo?"},
            {"role": "assistant", "content": "Сначала проверь его таланты и роль в составе."},
        ]
        query = build_guide_query("А ему что качать дальше?", history)
        self.assertIn("Lorenzo", query)
        self.assertIn("таланты", query)
        self.assertTrue(query.endswith("А ему что качать дальше?"))

    def test_standalone_question_does_not_inherit_unrelated_history(self):
        history = [{"role": "user", "content": "Расскажи про Lorenzo."}]
        self.assertEqual(
            build_guide_query("Как получить больше крови?", history),
            "Как получить больше крови?",
        )

    def test_short_personal_mention_does_not_inherit_game_history(self):
        history = [
            {"role": "user", "content": "Объясни систему господства: сила и ресурсы."},
            {"role": "assistant", "content": "Господство влияет на развитие профиля."},
        ]
        self.assertEqual(build_guide_query("Полина", history), "Полина")

    def test_empty_history_leaves_query_untouched(self):
        self.assertEqual(build_guide_query("А что дальше?", []), "А что дальше?")


class PolinaRecallRoutingTests(unittest.TestCase):
    def test_explicit_polya_and_banshee_references_trigger_personal_recall(self):
        for phrase in (
            "Любил Полину?",
            "Какая она Банши, которую ты любил?",
            "Расскажи про Poison",
            "Помнишь Полю?",
        ):
            with self.subTest(phrase=phrase):
                self.assertTrue(should_retrieve_polina_memory(phrase, []))

    def test_short_followup_inherits_polina_subject_from_recent_dialogue(self):
        history = [
            {"role": "user", "content": "Ты любил Полину?"},
            {"role": "assistant", "content": "Это была важная глава моей истории."},
        ]
        self.assertTrue(should_retrieve_polina_memory("Какая она была?", history))

    def test_all_known_polina_aliases_are_recognized(self):
        for phrase in ("Полинчик", "Баньши", "Banshee", "Poison", "Полю"):
            with self.subTest(phrase=phrase):
                self.assertTrue(should_retrieve_polina_memory(phrase, []))

    def test_game_questions_do_not_trigger_private_chronicle(self):
        for phrase in ("Как развивать Смотрителя?", "Как работает питомец?", "Полезны ли таланты?"):
            with self.subTest(phrase=phrase):
                self.assertFalse(should_retrieve_polina_memory(phrase, []))

    def test_unrelated_followup_does_not_inherit_old_polina_reference(self):
        history = [{"role": "user", "content": "Расскажи про Полину."}]
        self.assertFalse(should_retrieve_polina_memory("Сколько стоит талант?", history))


class GroupParticipationPolicyTests(unittest.TestCase):
    def test_companion_joins_open_requests_and_game_questions(self):
        self.assertTrue(should_respond_in_group("Кто-нибудь знает, что лучше копить к событию?"))
        self.assertTrue(should_respond_in_group("Как работает Нижний мир?"))
        self.assertTrue(should_respond_in_group("На арене как лучше собрать команду?"))

    def test_companion_reacts_to_clear_human_moments_but_not_every_message(self):
        self.assertTrue(should_respond_in_group("Мне сегодня очень грустно."))
        self.assertTrue(should_respond_in_group("Хаха, ну это пиздец."))
        self.assertFalse(should_respond_in_group("Доброе утро всем!"))
        self.assertFalse(should_respond_in_group("Я сейчас зашёл в магазин."))

    def test_quiet_mode_only_answers_direct_mentions_or_explicit_reactions(self):
        self.assertFalse(should_respond_in_group("Кто-нибудь знает ответ?", mode="quiet"))
        self.assertTrue(should_respond_in_group("Кто-нибудь знает ответ?", mode="quiet", addressed=True))
        self.assertTrue(should_respond_in_group("Привет", mode="quiet", reaction=True))

    def test_active_mode_joins_general_questions(self):
        self.assertTrue(should_respond_in_group("Кто сегодня будет?", mode="active"))

    def test_bot_does_not_interrupt_member_to_member_replies(self):
        self.assertFalse(
            should_respond_in_group(
                "Как работает Нижний мир?",
                reply_to_human=True,
            )
        )
        self.assertTrue(
            should_respond_in_group(
                "Кто-нибудь может подсказать, как работает Нижний мир?",
                reply_to_human=True,
            )
        )


class GroupCallbackAdminAuthorizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_telegram_confirmed_administrators_are_authorized(self):
        for status, expected in (
            ("administrator", True),
            ("creator", True),
            ("member", False),
            ("restricted", False),
            ("left", False),
        ):
            with self.subTest(status=status):
                app = object.__new__(NocturneApplication)

                async def get_chat_member(chat_id, user_id, current_status=status):
                    return SimpleNamespace(status=current_status)

                app.bot = SimpleNamespace(get_chat_member=get_chat_member)
                self.assertEqual(await app._is_group_admin(-100, 123), expected)

    async def test_missing_identity_or_telegram_error_fails_closed(self):
        app = object.__new__(NocturneApplication)

        async def raise_error(chat_id, user_id):
            raise RuntimeError("Telegram unavailable")

        app.bot = SimpleNamespace(get_chat_member=raise_error)
        self.assertFalse(await app._is_group_admin(-100, 123))
        self.assertFalse(await app._is_group_admin(0, 123))
        self.assertFalse(await app._is_group_admin(-100, 0))


class GroupSettingsPersistenceTests(unittest.TestCase):
    def test_group_settings_persist_by_chat_and_disable_erases_transcript(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "groups.sqlite3")
            store.add_message(-100, "user", "group secret", user_id=1, thread_id=10)
            store.add_message(-200, "user", "other group", user_id=2, thread_id=10)
            store.add_message(500, "user", "private history", user_id=3)

            enabled = store.set_group_settings(
                -100, enabled=True, mode="companion", updated_by=99
            )
            self.assertTrue(enabled["enabled"])
            self.assertEqual(enabled["mode"], "companion")
            self.assertEqual(enabled["updated_by"], 99)

            store.set_group_settings(-100, mode="active", updated_by=99)
            self.assertEqual(store.get_group_settings(-100)["mode"], "active")
            self.assertFalse(store.get_group_settings(-200)["enabled"])

            store.set_group_settings(-100, enabled=False, updated_by=99)
            self.assertEqual(store.recent_messages(-100, 10, thread_id=10), [])
            self.assertEqual(len(store.recent_messages(-200, 10, thread_id=10)), 1)
            self.assertEqual(len(store.recent_messages(500, 10)), 1)
            store.close()

    def test_startup_cleanup_preserves_only_explicitly_enabled_group_history(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "groups.sqlite3")
            store.add_message(-100, "user", "enabled group", user_id=1)
            store.add_message(-200, "user", "legacy group", user_id=2)
            store.add_message(500, "user", "private chat", user_id=3)
            store.set_group_settings(-100, enabled=True, updated_by=99)

            removed = store.clear_inactive_group_history()
            self.assertEqual(removed, 1)
            self.assertEqual(len(store.recent_messages(-100, 10)), 1)
            self.assertEqual(store.recent_messages(-200, 10), [])
            self.assertEqual(len(store.recent_messages(500, 10)), 1)
            store.close()


class GroupReplyContextTests(unittest.TestCase):
    def test_reply_to_bot_supplies_only_the_replied_message_without_group_storage(self):
        message = SimpleNamespace(
            reply_to_message=SimpleNamespace(
                from_user=SimpleNamespace(id=77),
                text="Я бы сначала усилил основной атрибут.",
                caption=None,
            )
        )
        context = build_reply_context(
            [], message, 77, is_private=False, listen_group_history=False
        )
        self.assertEqual(len(context), 1)
        self.assertEqual(context[0]["role"], "assistant")
        self.assertIn("основной атрибут", context[0]["content"])

    def test_reply_to_another_user_is_not_used_as_bot_context(self):
        message = SimpleNamespace(
            reply_to_message=SimpleNamespace(
                from_user=SimpleNamespace(id=88),
                text="чужое сообщение",
                caption=None,
            )
        )
        self.assertEqual(
            build_reply_context(
                [], message, 77, is_private=False, listen_group_history=False
            ),
            [],
        )

    def test_existing_or_private_history_is_not_replaced(self):
        existing = [{"role": "user", "content": "предыдущий вопрос"}]
        message = SimpleNamespace(reply_to_message=None)
        self.assertIs(
            build_reply_context(
                existing, message, 77, is_private=False, listen_group_history=False
            ),
            existing,
        )


class GroupSettingsMenuTests(unittest.TestCase):
    def test_group_settings_menu_exposes_modes_and_reports_auto_activation(self):
        app = object.__new__(NocturneApplication)
        app.settings = SimpleNamespace(listen_group_history=False)
        app._group_muted_until = {}
        app.store = SimpleNamespace(
            get_chat_media_settings=lambda chat_id: {
                "stickers_enabled": True, "sticker_chance": 0.05,
            },
            get_group_preferences=lambda chat_id: {
                "profanity": "adaptive", "tone": "classic",
                "length": "normal", "humor": "normal",
            },
        )
        settings = {"enabled": True, "mode": "companion"}

        text = app._group_settings_text(settings, -100)
        keyboard = app._group_settings_keyboard(settings, -100)

        self.assertIn("подключён", text)
        self.assertIn("автоматически", text)
        callbacks = {
            button.callback_data
            for row in keyboard.inline_keyboard
            for button in row
        }
        self.assertEqual(
            callbacks,
            {
                "group:mode:quiet", "group:mode:companion", "group:mode:active",
                "group:pref:profanity:off", "group:pref:profanity:adaptive",
                "group:pref:profanity:open", "group:pref:tone:calm",
                "group:pref:tone:classic", "group:pref:tone:banter",
                "group:pref:length:short", "group:pref:length:normal",
                "group:pref:length:detailed", "group:pref:humor:low",
                "group:pref:humor:normal", "group:pref:humor:high",
                "group:stickers", "group:reactions", "group:clear", "group:off", "group:close",
            },
        )


class GroupReminderMenuTests(unittest.TestCase):
    def test_group_reminder_keyboard_uses_group_callbacks_and_can_be_hidden(self):
        app = object.__new__(NocturneApplication)
        keyboard = app._reminders_keyboard(False, group=True)
        callbacks = {
            button.callback_data
            for row in keyboard.inline_keyboard
            for button in row
        }
        self.assertEqual(callbacks, {"grouprem:on", "grouprem:off", "grouprem:close"})

    def test_private_reminder_keyboard_keeps_private_navigation_callbacks(self):
        app = object.__new__(NocturneApplication)
        keyboard = app._reminders_keyboard(False)
        callbacks = {
            button.callback_data
            for row in keyboard.inline_keyboard
            for button in row
        }
        self.assertEqual(
            callbacks,
            {"menu:reminders-on", "menu:reminders-off", "menu:home"},
        )


class GroupAddressingTests(unittest.TestCase):
    def test_bot_is_addressed_by_display_name_without_username(self):
        app = object.__new__(NocturneApplication)
        app.bot_username = "nocturne_bot"
        app.bot_id = 77
        message = SimpleNamespace(chat=SimpleNamespace(type="supergroup"), reply_to_message=None)
        self.assertTrue(app._is_group_addressed(message, "Ноктюрн, ты тут?"))


class GroupHistoryPolicyTests(unittest.TestCase):
    def test_disabled_group_history_is_never_loaded_but_private_history_is(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "history.sqlite3")
            store.add_message(-100, "user", "old group transcript", thread_id=10)
            store.add_message(500, "user", "private transcript")
            app = object.__new__(NocturneApplication)
            app.settings = SimpleNamespace(
                listen_group_history=False,
                context_messages=18,
            )
            app.store = store

            self.assertEqual(
                app._recent_context_history(-100, 10, is_private=False),
                [],
            )
            self.assertEqual(
                [item["content"] for item in app._recent_context_history(
                    500, 0, is_private=True
                )],
                ["private transcript"],
            )

            app.settings.listen_group_history = True
            self.assertEqual(
                [item["content"] for item in app._recent_context_history(
                    -100, 10, is_private=False
                )],
                ["old group transcript"],
            )
            store.close()


class CalendarDigestPresentationTests(unittest.TestCase):
    def test_calendar_digest_separates_live_schedule_and_next_rotation_forecasts(self):
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo

        now = datetime.now(ZoneInfo("Europe/Moscow"))
        app = NocturneApplication.__new__(NocturneApplication)
        app.store = SimpleNamespace(
            list_game_calendar_items=lambda limit: [{
                "title": "Ночной музей",
                "item_type": "event",
                "starts_at": (now - timedelta(hours=1)).isoformat(),
                "ends_at": (now + timedelta(hours=2)).isoformat(),
                "confidence": "confirmed",
                "source_id": "gov_announcements",
                "source_url": "https://t.me/gov_announcements/100",
                "published_at": "2026-12-20T18:16:00+03:00",
            }],
            list_game_ranking_forecasts=lambda limit: [
                {
                    "source_id": "academy_vampires", "position": 1,
                    "title": "Рост таланта + билет",
                    "source_url": "https://t.me/academyvam/6176",
                    "published_at": "2026-12-20T18:16:00+03:00",
                },
                {
                    "source_id": "dampirology", "position": 1,
                    "title": "Рост близости",
                    "source_url": "https://t.me/dampirology/1174",
                    "published_at": "2026-12-20T19:16:00+03:00",
                },
            ],
            list_game_event_forecasts=lambda limit: [{
                "source_id": "academy_vampires",
                "title": "Властители Неба",
                "expected_date": "2026-12-21",
                "confidence": "community",
                "source_url": "https://t.me/academyvam/6178",
                "published_at": "2026-12-20T18:16:00+03:00",
            }],
        )

        digest = app._calendar_update_digest_text()

        self.assertIn("Календарь обновлён · единая сводка", digest)
        self.assertIn("РАСПИСАНИЕ", digest)
        self.assertIn("Идёт сейчас", digest)
        self.assertIn("ПРОГНОЗ СЛЕДУЮЩЕЙ РОТАЦИИ", digest)
        self.assertIn("не текущие рейтинги", digest)
        self.assertIn("Академия Вампиров", digest)
        self.assertIn("Дампирология", digest)
        self.assertIn("ОЖИДАЕМЫЕ СОБЫТИЯ", digest)
        self.assertIn("Властители Неба", digest)
        self.assertIn("опубликовано: 20.12.2026 18:16 МСК", digest)
        self.assertIn("https://t.me/academyvam/6176", digest)

    def test_calendar_publication_timestamp_is_rendered_in_moscow_time(self):
        rendered = NocturneApplication._format_calendar_publication(
            "2026-12-20T18:16:00+00:00"
        )
        self.assertEqual(rendered, "20.12.2026 21:16 МСК")

        missing = NocturneApplication._format_calendar_publication(None)
        self.assertEqual(missing, "дата публикации неизвестна")


class PlayerContextFreshnessTests(unittest.TestCase):
    def test_dynamic_fields_are_marked_stale_after_24_hours(self):
        old = time.time() - 48 * 3600
        profile = {
            "server": "104",
            "level": 350,
            "profile_json": json.dumps({
                "blood": 2500000000,
                "focus": "intellect",
                "resources": {"blood": 2500000000},
                "_field_updated_at": {
                    "blood": old,
                    "resources": old,
                    "focus": old,
                    "level": old,
                },
            }),
        }
        context = NocturneApplication._format_player_context(profile, [])
        self.assertIn("СТАРЫЙ СНИМОК", context)
        self.assertIn("запас крови", context)
        self.assertIn("- основной атрибут обновлено:", context)
        self.assertEqual(context.count("СТАРЫЙ СНИМОК"), 2)

    def test_dynamic_data_without_its_own_timestamp_is_not_presented_as_fresh(self):
        profile = {
            "server": "104",
            "level": 350,
            "updated_at": time.time(),
            "profile_json": json.dumps({
                "blood": 2500000000,
                "resources": {"blood": 2500000000},
                "_field_updated_at": {"focus": time.time()},
                "focus": "intellect",
            }),
        }
        context = NocturneApplication._format_player_context(profile, [])
        self.assertIn("ДАТА СНИМКА НЕИЗВЕСТНА", context)
        self.assertNotIn("запас крови обновлено:", context)

    def test_recent_inventory_is_not_marked_stale(self):
        recent = time.time() - 2 * 3600
        profile = {
            "server": "104",
            "level": 350,
            "profile_json": json.dumps({
                "resources": {"blood": 1000},
                "_field_updated_at": {"resources": recent},
            }),
        }
        context = NocturneApplication._format_player_context(profile, [])
        self.assertIn("ресурсы", context)
        self.assertNotIn("СТАРЫЙ СНИМОК", context)



class PanelCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def test_delete_fallback_replaces_panel_and_removes_inline_buttons(self):
        app = NocturneApplication.__new__(NocturneApplication)
        message = SimpleNamespace(
            message_id=42,
            delete=AsyncMock(side_effect=RuntimeError("Telegram delete denied")),
            edit_text=AsyncMock(),
            edit_reply_markup=AsyncMock(),
        )

        await app._delete_panel_message(message)

        message.delete.assert_awaited_once()
        message.edit_text.assert_awaited_once_with(
            "✅ Настройки сохранены. Панель закрыта.",
            reply_markup=None,
        )
        message.edit_reply_markup.assert_not_awaited()

    async def test_button_fallback_is_used_when_panel_text_cannot_be_edited(self):
        app = NocturneApplication.__new__(NocturneApplication)
        message = SimpleNamespace(
            message_id=43,
            delete=AsyncMock(side_effect=RuntimeError("Telegram delete denied")),
            edit_text=AsyncMock(side_effect=RuntimeError("Telegram edit denied")),
            edit_reply_markup=AsyncMock(),
        )

        await app._delete_panel_message(message)

        message.edit_reply_markup.assert_awaited_once_with(reply_markup=None)

    async def test_successful_panel_delete_does_not_edit_the_message(self):
        app = NocturneApplication.__new__(NocturneApplication)
        message = SimpleNamespace(
            message_id=44,
            delete=AsyncMock(),
            edit_text=AsyncMock(),
            edit_reply_markup=AsyncMock(),
        )

        await app._delete_panel_message(message)

        message.delete.assert_awaited_once()
        message.edit_text.assert_not_awaited()
        message.edit_reply_markup.assert_not_awaited()


class CommunityNewsPanelTests(unittest.TestCase):
    def setUp(self):
        self.enabled = False
        self.app = NocturneApplication.__new__(NocturneApplication)
        self.app.store = SimpleNamespace(
            community_broadcast_subscription_enabled=lambda chat_id: self.enabled,
        )

    def test_news_panel_explains_purpose_and_separates_game_reminders(self):
        text = self.app._community_news_text(-100123)

        self.assertIn("Игровая лента Ноктюрна", text)
        self.assertIn("Сейчас лента <b>выключена</b>", text)
        self.assertIn("короткие сводки", text)
        self.assertIn("игровые напоминания", text)
        self.assertIn("не затрагиваются", text)

    def test_news_panel_keyboard_has_explicit_enable_disable_and_close_actions(self):
        keyboard = self.app._community_news_keyboard(False)
        buttons = [button for row in keyboard.inline_keyboard for button in row]

        self.assertEqual(
            [button.callback_data for button in buttons],
            ["groupnews:on", "groupnews:off", "groupnews:close"],
        )
        self.assertEqual(buttons[0].text, "🔔 Включить")
        self.assertEqual(buttons[1].text, "Выключена ✓")

    def test_enabled_news_panel_marks_active_state(self):
        self.enabled = True
        text = self.app._community_news_text(-100123)
        keyboard = self.app._community_news_keyboard(True)
        buttons = [button for row in keyboard.inline_keyboard for button in row]

        self.assertIn("Сейчас лента <b>включена</b>", text)
        self.assertEqual(buttons[0].text, "✓ Включена")
        self.assertEqual(buttons[1].text, "🔕 Выключить")


class UsageTelemetryPrivacyTests(unittest.TestCase):
    def test_private_user_reference_is_stable_and_not_the_telegram_id(self):
        app = NocturneApplication.__new__(NocturneApplication)
        app.settings = SimpleNamespace(telegram_token="test-bot-secret")
        app.bot = SimpleNamespace(token="test-bot-secret")

        first = app._usage_user_ref(123456789)
        second = app._usage_user_ref(123456789)

        self.assertEqual(first, second)
        self.assertEqual(len(first), 16)
        self.assertNotEqual(first, "123456789")

    def test_group_usage_fields_identify_group_but_not_participants(self):
        chat = SimpleNamespace(
            id=-1001234567890, type="supergroup",
            title="Vampire Guild", username="vampire_guild",
        )

        fields = NocturneApplication._usage_chat_fields(chat)

        self.assertEqual(fields["chat_type"], "supergroup")
        self.assertEqual(fields["chat_id"], -1001234567890)
        self.assertEqual(fields["chat_title"], "Vampire Guild")
        self.assertEqual(fields["chat_username"], "vampire_guild")
        self.assertNotIn("user_id", fields)
        self.assertNotIn("username_member", fields)

    def test_private_usage_fields_do_not_include_chat_or_message_content(self):
        chat = SimpleNamespace(id=123456789, type="private")

        fields = NocturneApplication._usage_chat_fields(chat)

        self.assertEqual(fields, {"chat_type": "private"})
        self.assertNotIn("chat_id", fields)
        self.assertNotIn("text", fields)

    def test_raw_telegram_id_is_sent_to_store_but_redacted_from_usage_logs(self):
        class Store:
            def __init__(self):
                self.event = None
                self.fields = None

            def record_usage_event(self, event, fields):
                self.event = event
                self.fields = dict(fields)

        app = NocturneApplication.__new__(NocturneApplication)
        app.store = Store()

        with patch("nocturne.bot.log.info") as logged:
            app._emit_usage_event(
                "private_message_received",
                chat_type="private",
                user_ref="0123456789abcdef",
                telegram_user_id=123456789,
                telegram_username="optimist2408",
            )

        self.assertEqual(app.store.event, "private_message_received")
        self.assertEqual(app.store.fields["telegram_user_id"], 123456789)
        self.assertEqual(app.store.fields["telegram_username"], "optimist2408")
        log_payload = json.loads(logged.call_args.args[1])
        self.assertNotIn("telegram_user_id", log_payload)
        self.assertNotIn("telegram_username", log_payload)
        self.assertEqual(log_payload["user_ref"], "0123456789abcdef")


if __name__ == "__main__":
    unittest.main()
