import tempfile
import unittest
from pathlib import Path

from nocturne.store import SQLiteStore


class StoreTests(unittest.TestCase):
    def test_message_history_is_chronological(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            store.add_message(-100, "user", "Привет", author="Игрок")
            store.add_message(-100, "assistant", "На связи", author="Ноктюрн")
            messages = store.recent_messages(-100, 10)
            self.assertEqual([item["role"] for item in messages], ["user", "assistant"])
            store.close()

    def test_easter_egg_state_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            store.save_egg_state(42, {"last_phrase": "Омут", "active_until": 123})
            state = store.get_egg_state(42)
            self.assertEqual(state["last_phrase"], "Омут")
            store.close()


if __name__ == "__main__":
    unittest.main()
