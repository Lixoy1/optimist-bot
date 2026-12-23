import tempfile
import unittest
from pathlib import Path

from nocturne.store import SQLiteStore


class CuratedStickerStateStoreTests(unittest.TestCase):
    def test_sticker_update_preserves_unrelated_chat_egg_state(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SQLiteStore(Path(directory) / "nocturne.sqlite3")
            try:
                store.save_egg_state(
                    123,
                    {
                        "participants": {"42": {"last_any_at": 100}},
                        "public_polina_lore_active": True,
                    },
                )

                # Simulate another dialogue update landing after sticker selection.
                store.save_egg_state(
                    123,
                    {
                        "participants": {"42": {"last_any_at": 200}},
                        "public_polina_lore_active": False,
                    },
                )

                store.save_curated_sticker_state(
                    123,
                    {
                        "chat_last_sent_at": 300,
                        "participants": {
                            "42": {
                                "last_sent_at": 300,
                                "last_index": 14,
                                "last_category": "archives",
                            }
                        },
                    },
                )

                state = store.get_egg_state(123)
                self.assertEqual(
                    state["participants"]["42"]["last_any_at"], 200
                )
                self.assertFalse(state["public_polina_lore_active"])
                self.assertEqual(
                    state["curated_stickers"]["participants"]["42"]["last_index"],
                    14,
                )
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
