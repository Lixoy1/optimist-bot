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

    def test_forum_topic_histories_are_isolated(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            store.add_message(-100, "user", "Привет из первой темы", thread_id=10)
            store.add_message(-100, "user", "Привет из второй темы", thread_id=20)
            first = store.recent_messages(-100, 10, thread_id=10)
            second = store.recent_messages(-100, 10, thread_id=20)
            self.assertEqual([item["content"] for item in first], ["Привет из первой темы"])
            self.assertEqual([item["content"] for item in second], ["Привет из второй темы"])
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
