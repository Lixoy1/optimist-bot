import tempfile
import unittest
from pathlib import Path

from nocturne.preferences import (
    DEFAULT_USER_PREFERENCES,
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
        self.assertIn("обсценная лексика", context.lower())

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
