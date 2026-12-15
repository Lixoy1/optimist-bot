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

    def test_knowledge_candidate_requires_review_and_keeps_versions(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            store.update_sync_source_state(
                "test_source", "https://example.com/guide", status="candidate_staged"
            )
            candidate_id, created = store.stage_knowledge_candidate(
                source_id="test_source",
                source_url="https://example.com/guide",
                title="Guide",
                body="A reviewed guide about a new game mechanic.",
                content_hash="hash-v1",
                source_type="third_party_editorial",
                trust="medium",
            )
            self.assertTrue(created)
            self.assertEqual(
                store.connection.execute("SELECT COUNT(*) FROM knowledge_documents").fetchone()[0],
                0,
            )
            reviewed = store.review_knowledge_candidate(
                candidate_id, approved=True, reviewer_id=123
            )
            self.assertIsNotNone(reviewed)
            self.assertEqual(reviewed["version_number"], 1)
            self.assertEqual(
                store.connection.execute("SELECT COUNT(*) FROM knowledge_documents").fetchone()[0],
                1,
            )
            versions = store.list_knowledge_versions()
            self.assertEqual(len(versions), 1)
            self.assertEqual(versions[0]["version_number"], 1)
            self.assertIsNone(
                store.review_knowledge_candidate(
                    candidate_id, approved=True, reviewer_id=123
                )
            )
            store.close()

    def test_rejected_candidate_never_enters_knowledge_index(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            candidate_id, created = store.stage_knowledge_candidate(
                source_id="wiki_test",
                source_url="https://example.com/wiki",
                title="Unverified claim",
                body="An unverified community claim about game mechanics.",
                content_hash="hash-reject",
                source_type="community_wiki",
                trust="medium_low",
            )
            self.assertTrue(created)
            result = store.review_knowledge_candidate(
                candidate_id, approved=False, reviewer_id=123
            )
            self.assertEqual(result["status"], "rejected")
            self.assertEqual(
                store.connection.execute("SELECT COUNT(*) FROM knowledge_documents").fetchone()[0],
                0,
            )
            store.close()

    def test_player_memories_are_private_and_deletable(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            memory_id = store.save_player_memory(
                500, 101, "Коплю кровь к зимнему событию", memory_type="goal"
            )
            own = store.list_player_memories(500, 101)
            other = store.list_player_memories(500, 102)
            self.assertEqual(len(own), 1)
            self.assertEqual(own[0]["id"], memory_id)
            self.assertEqual(other, [])
            self.assertFalse(store.delete_player_memory(500, 102, memory_id))
            self.assertTrue(store.delete_player_memory(500, 101, memory_id))
            self.assertEqual(store.list_player_memories(500, 101), [])
            store.close()

    def test_profile_partial_updates_merge_extra_fields(self):
        import json

        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            store.save_player_profile(
                500, 101, "Player", server="104", extra={"focus": "intellect"}
            )
            store.save_player_profile(
                500, 101, "Player", level=350, extra={"goal": "save blood"}
            )
            profile = store.get_player_profile(500, 101)
            extra = json.loads(profile["profile_json"])
            self.assertEqual(profile["server"], "104")
            self.assertEqual(profile["level"], 350)
            self.assertEqual(extra["focus"], "intellect")
            self.assertEqual(extra["goal"], "save blood")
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
