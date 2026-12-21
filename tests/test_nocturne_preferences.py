import tempfile
import unittest
from pathlib import Path

from nocturne.preferences import (
    DEFAULT_USER_PREFERENCES,
    apply_response_preferences,
    format_group_preference_context,
    format_user_preference_context,
    normalize_user_preferences,
)
from nocturne.store import SQLiteStore


class UserPreferenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "nocturne.sqlite3"
        self.store = SQLiteStore(self.db_path)

    def tearDown(self):
        self.store.close()
        self.temp_dir.cleanup()

    def test_new_user_receives_safe_defaults(self):
        self.assertEqual(
            self.store.get_user_preferences(1001),
            DEFAULT_USER_PREFERENCES,
        )

    def test_preferences_persist_for_only_the_selected_user(self):
        updated = self.store.set_user_preference(1001, "profanity", "off")
        updated = self.store.set_user_preference(1001, "tone", "banter")
        self.assertEqual(updated["profanity"], "off")
        self.assertEqual(updated["tone"], "banter")
        self.assertEqual(
            self.store.get_user_preferences(1002),
            DEFAULT_USER_PREFERENCES,
        )

        self.store.close()
        self.store = SQLiteStore(self.db_path)
        self.assertEqual(self.store.get_user_preferences(1001), updated)
        self.assertEqual(
            self.store.get_user_preferences(1002),
            DEFAULT_USER_PREFERENCES,
        )

    def test_invalid_preference_is_rejected_without_overwriting_saved_values(self):
        self.store.set_user_preference(1001, "length", "short")
        with self.assertRaises(ValueError):
            self.store.set_user_preference(1001, "length", "infinite")
        self.assertEqual(self.store.get_user_preferences(1001)["length"], "short")

    def test_prompt_overlay_preserves_personality_and_police_private_memory_boundary(self):
        context = format_user_preference_context({"profanity": "open", "tone": "banter"})
        self.assertIn("а не новая личность", context)
        self.assertIn("характер Ноктюрна", context)
        self.assertIn("приватной хроники", context)
        self.assertIn("не переноси настройки одного участника", context.lower())
        self.assertIn("заметно более свободную русскую обсценную лексику", context.lower())


    def test_open_profane_banter_high_humor_profile_is_explicit(self):
        context = format_user_preference_context({
            "profanity": "open",
            "tone": "banter",
            "length": "detailed",
            "humor": "high",
        })
        self.assertIn("Активный профиль:", context)
        self.assertIn("мат — свободнее", context)
        self.assertIn("манера — дружеские подколы", context)
        self.assertIn("длина — подробно", context)
        self.assertIn("юмор — больше юмора", context)
        self.assertIn("заметно более свободную русскую обсценную лексику", context)
        self.assertIn("добавляй заметный живой юмор", context)

    def test_group_prompt_describes_chat_wide_preferences_not_user_preferences(self):
        context = format_group_preference_context({
            "profanity": "off", "tone": "calm", "length": "short", "humor": "low",
        })
        self.assertIn("ЭТОЙ ГРУППЫ", context)
        self.assertIn("для всех участников текущей группы", context)
        self.assertIn("не переноси эти групповые настройки в личные чаты или другие группы", context.lower())
        self.assertIn("характер Ноктюрна", context)

    def test_short_preference_never_cuts_a_generated_answer_midway(self):
        text = (
            "Первый вывод. Второй вывод. Третья мысль. "
            "Четвёртый шаг с обязательным условием. Пятый шаг с риском ошибки."
        )
        result = apply_response_preferences(text, {"length": "short"})
        self.assertEqual(result, text)

    def test_short_preference_prompt_compresses_style_not_essential_steps(self):
        context = format_user_preference_context({"length": "short"})
        self.assertIn("компактно, но полностью", context)
        self.assertIn("не обрывай пункт или мысль", context.casefold())

    def test_short_preference_respects_explicit_request_for_more_detail(self):
        text = "Первое предложение. Второе предложение. Третье. Четвёртое."
        result = apply_response_preferences(
            text, {"length": "short"}, user_text="Объясни подробнее"
        )
        self.assertEqual(result, text)

    def test_normal_preference_does_not_trim_answer(self):
        text = "Первое. Второе. Третье. Четвёртое."
        self.assertEqual(
            apply_response_preferences(text, {"length": "normal"}),
            text,
        )

    def test_community_feed_channel_subscription_can_be_saved_and_disabled(self):
        self.store.save_community_feed_channel(
            -100987,
            "academy_vampires",
            "academyvam",
            "Академия Вампиров",
            enabled=True,
        )
        saved = self.store.get_community_feed_channel(-100987)
        self.assertTrue(saved["enabled"])
        self.assertEqual(saved["source_id"], "academy_vampires")
        self.assertEqual(len(self.store.list_community_feed_channels()), 1)

        self.store.save_community_feed_channel(
            -100987,
            "academy_vampires",
            "academyvam",
            "Академия Вампиров",
            enabled=False,
        )
        self.assertFalse(self.store.get_community_feed_channel(-100987)["enabled"])

    def test_invalid_saved_json_falls_back_to_defaults(self):
        with self.store.connection:
            self.store.connection.execute(
                "INSERT INTO user_preferences(user_id,preferences_json,updated_at) VALUES(?,?,?)",
                (1003, "{broken", 1.0),
            )
        self.assertEqual(
            self.store.get_user_preferences(1003),
            DEFAULT_USER_PREFERENCES,
        )


if __name__ == "__main__":
    unittest.main()
