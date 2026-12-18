import json
import time
import unittest
from types import SimpleNamespace
from pathlib import Path
import tempfile

from nocturne.store import SQLiteStore

from nocturne.bot import (
    GAME_TERMS, NocturneApplication, build_guide_query, build_reply_context,
    should_retrieve_polina_memory,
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

    def test_unrelated_followup_does_not_inherit_old_pol ina_reference(self):
        history = [{"role": "user", "content": "Расскажи про Полину."}]
        self.assertFalse(should_retrieve_polina_memory("Сколько стоит талант?", history))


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


if __name__ == "__main__":
    unittest.main()
