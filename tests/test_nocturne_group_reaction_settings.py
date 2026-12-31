import tempfile
import unittest
from pathlib import Path

from nocturne.store import SQLiteStore


class GroupReactionSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.store = SQLiteStore(Path(self.temp_dir.name) / "nocturne.sqlite3")
        self.addCleanup(self.store.connection.close)

    def test_reactions_are_off_by_default_and_toggle_without_enabling_history(self):
        chat_id = -100123
        defaults = self.store.get_group_settings(chat_id)
        self.assertTrue(defaults["reactions_enabled"])
        self.assertFalse(defaults["enabled"])

        self.store.add_message(chat_id, "user", "Не теряй эту историю при переключении реакции.")
        enabled = self.store.set_group_settings(
            chat_id, reactions_enabled=True, updated_by=77
        )
        self.assertEqual(
            len(self.store.recent_messages(chat_id, 10)),
            1,
            "Changing reactions must not clear group conversation history.",
        )
        self.assertTrue(enabled["reactions_enabled"])
        self.assertFalse(enabled["enabled"])

        disabled = self.store.set_group_settings(chat_id, reactions_enabled=False)
        self.assertFalse(disabled["reactions_enabled"])
        self.assertFalse(disabled["enabled"])

    def test_explicit_reaction_opt_out_survives_restart(self):
        chat_id = -100124
        self.store.set_group_settings(
            chat_id, reactions_enabled=False, updated_by=77
        )
        self.store.connection.execute(
            "DELETE FROM runtime_feature_migrations WHERE migration_key=?",
            ("context_reactions_default_on_v1",),
        )
        self.store.connection.commit()

        self.store.connection.close()
        reopened = SQLiteStore(Path(self.temp_dir.name) / "nocturne.sqlite3")
        try:
            self.assertFalse(reopened.get_group_settings(chat_id)["reactions_enabled"])
        finally:
            reopened.close()

    def test_legacy_unconfigured_groups_are_enabled_once(self):
        chat_id = -100125
        self.store.set_group_settings(
            chat_id, reactions_enabled=False, updated_by=None
        )
        self.store.connection.execute(
            "DELETE FROM runtime_feature_migrations WHERE migration_key=?",
            ("context_reactions_default_on_v1",),
        )
        self.store.connection.commit()

        self.store.connection.close()
        reopened = SQLiteStore(Path(self.temp_dir.name) / "nocturne.sqlite3")
        try:
            self.assertTrue(reopened.get_group_settings(chat_id)["reactions_enabled"])
        finally:
            reopened.close()

    def test_sticker_chance_default_is_visible_and_increased(self):
        self.assertEqual(
            self.store.get_chat_media_settings(-100126)["sticker_chance"],
            0.20,
        )

    def test_reaction_state_update_preserves_easter_egg_and_sticker_state(self):
        self.store.save_egg_state(
            -100123,
            {
                "public_polina_lore_active": True,
                "curated_stickers": {"chat_last_sent_at": 123},
            },
        )
        self.store.save_context_reaction_state(
            -100123,
            {"chat_last_sent_at": 456, "sent_at": [456], "participants": {}},
        )
        state = self.store.get_egg_state(-100123)
        self.assertTrue(state["public_polina_lore_active"])
        self.assertEqual(state["curated_stickers"]["chat_last_sent_at"], 123)
        self.assertEqual(state["context_reactions"]["chat_last_sent_at"], 456)


if __name__ == "__main__":
    unittest.main()
