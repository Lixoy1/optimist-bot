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

    def test_disabling_group_history_purges_groups_but_preserves_private_chats(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            store.add_message(-100, "user", "group one", thread_id=10)
            store.add_message(-100, "assistant", "group reply", thread_id=10)
            store.add_message(-200, "user", "another group", thread_id=20)
            store.add_message(500, "user", "private chat")
            removed = store.clear_group_message_history()
            self.assertEqual(removed, 3)
            self.assertEqual(store.recent_messages(-100, 10, thread_id=10), [])
            self.assertEqual(store.recent_messages(-200, 10, thread_id=20), [])
            self.assertEqual(
                [item["content"] for item in store.recent_messages(500, 10)],
                ["private chat"],
            )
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

    def test_older_pending_candidate_cannot_overwrite_newer_approved_version(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            newer_id, _ = store.stage_knowledge_candidate(
                source_id="same_source",
                source_url="https://example.com/guide",
                title="Guide",
                body="Newer guide revision with updated mechanics and rewards.",
                content_hash="newer-hash",
                source_type="third_party_editorial",
                trust="medium",
                fetched_at=200,
            )
            older_id, _ = store.stage_knowledge_candidate(
                source_id="same_source",
                source_url="https://example.com/guide",
                title="Guide",
                body="Older guide revision with outdated mechanics and rewards.",
                content_hash="older-hash",
                source_type="third_party_editorial",
                trust="medium",
                fetched_at=100,
            )
            accepted = store.review_knowledge_candidate(
                newer_id, approved=True, reviewer_id=123
            )
            self.assertEqual(accepted["version_number"], 1)
            stale = store.review_knowledge_candidate(
                older_id, approved=True, reviewer_id=123
            )
            self.assertTrue(stale["stale"])
            self.assertEqual(stale["status"], "rejected")
            self.assertEqual(store.count_knowledge_candidates(status="pending"), 0)
            self.assertEqual(store.count_knowledge_candidates(status="rejected"), 1)
            self.assertEqual(
                store.connection.execute(
                    "SELECT body FROM knowledge_documents WHERE source='external:same_source'"
                ).fetchone()[0],
                "Newer guide revision with updated mechanics and rewards.",
            )
            store.close()

    def test_renamed_source_updates_single_search_document(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            first_id, _ = store.stage_knowledge_candidate(
                source_id="renamed_source",
                source_url="https://example.com/guide",
                title="Old page title",
                body="First guide body with enough information about the game.",
                content_hash="title-v1",
                source_type="third_party_editorial",
                trust="medium",
                fetched_at=100,
            )
            store.review_knowledge_candidate(first_id, approved=True, reviewer_id=123)
            second_id, _ = store.stage_knowledge_candidate(
                source_id="renamed_source",
                source_url="https://example.com/guide",
                title="New page title",
                body="Second guide body with updated information about the game.",
                content_hash="title-v2",
                source_type="third_party_editorial",
                trust="medium",
                fetched_at=200,
            )
            store.review_knowledge_candidate(second_id, approved=True, reviewer_id=123)
            rows = store.connection.execute(
                "SELECT title,body FROM knowledge_documents WHERE source='external:renamed_source'"
            ).fetchall()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["title"], "New page title")
            self.assertIn("Second guide body", rows[0]["body"])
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

    def test_suggested_memory_requires_consent_and_can_update_existing_fact(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            first_id = store.stage_player_memory_candidate(
                500, 101, "server", "Сервер: 104"
            )
            self.assertIsNotNone(first_id)
            self.assertEqual(store.list_player_memories(500, 101), [])
            accepted = store.review_player_memory_candidate(
                500, 101, first_id, approved=True
            )
            self.assertEqual(accepted["status"], "accepted")
            self.assertEqual(len(store.list_player_memories(500, 101)), 1)
            self.assertEqual(store.get_player_profile(500, 101)["server"], "104")

            second_id = store.stage_player_memory_candidate(
                500, 101, "server", "Сервер: 205"
            )
            updated = store.review_player_memory_candidate(
                500, 101, second_id, approved=True
            )
            self.assertTrue(updated["updated"])
            memories = store.list_player_memories(500, 101)
            self.assertEqual(len(memories), 1)
            self.assertEqual(memories[0]["content"], "Сервер: 205")
            self.assertEqual(store.get_player_profile(500, 101)["server"], "205")
            self.assertTrue(store.delete_player_memory(500, 101, memories[0]["id"]))
            self.assertIsNone(store.get_player_profile(500, 101)["server"])
            store.close()

    def test_pending_memory_cannot_be_approved_by_another_user(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            candidate_id = store.stage_player_memory_candidate(
                500, 101, "goal", "Цель: коплю кровь к событию"
            )
            self.assertIsNone(
                store.review_player_memory_candidate(
                    500, 102, candidate_id, approved=True
                )
            )
            self.assertEqual(store.list_player_memories(500, 101), [])
            rejected = store.review_player_memory_candidate(
                500, 101, candidate_id, approved=False
            )
            self.assertEqual(rejected["status"], "rejected")
            self.assertEqual(store.list_pending_player_memories(500, 101), [])
            store.close()

    def test_identical_memory_candidate_is_not_queued_twice(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            candidate_id = store.stage_player_memory_candidate(
                500, 101, "level", "Уровень аккаунта: 350"
            )
            duplicate_id = store.stage_player_memory_candidate(
                500, 101, "level", "Уровень аккаунта: 350"
            )
            self.assertIsNone(duplicate_id)
            self.assertIsNotNone(candidate_id)
            self.assertEqual(len(store.list_pending_player_memories(500, 101)), 1)
            store.close()

    def test_profile_import_can_preserve_unknown_or_source_snapshot_time(self):
        import json

        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            store.save_player_profile(
                500, 101, "Player",
                server="104",
                extra={
                    "blood": 2_500_000_000,
                    "import_source": "user_supplied_json",
                    "imported_at": "2026-12-15T10:00:00Z",
                    "_import_timestamp_fields": [],
                },
                field_timestamp_overrides={"server": None, "blood": None},
            )
            profile = store.get_player_profile(500, 101)
            extra = json.loads(profile["profile_json"])
            self.assertIsNone(extra["_field_updated_at"]["blood"])
            self.assertEqual(extra["_import_timestamp_fields"], [])

            store.save_player_profile(
                500, 101, "Player",
                extra={"blood": 3_000_000_000},
            )
            refreshed = store.get_player_profile(500, 101)
            refreshed_extra = json.loads(refreshed["profile_json"])
            self.assertGreater(refreshed_extra["_field_updated_at"]["blood"], 0)
            self.assertIn("blood", refreshed_extra["_import_timestamp_fields"])
            store.close()

    def test_profile_field_freshness_changes_only_for_updated_fields(self):
        import json

        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "test.sqlite3")
            store.save_player_profile(
                500, 101, "Player", server="104", level=350,
                extra={"blood": 2_500_000_000, "focus": "intellect"},
            )
            first = store.get_player_profile(500, 101)
            first_extra = json.loads(first["profile_json"])
            blood_updated = first_extra["_field_updated_at"]["blood"]

            store.save_player_profile(
                500, 101, "Player", extra={"goal": "save for event"}
            )
            second = store.get_player_profile(500, 101)
            second_extra = json.loads(second["profile_json"])
            self.assertEqual(second_extra["_field_updated_at"]["blood"], blood_updated)
            self.assertIn("goal", second_extra["_field_updated_at"])
            self.assertIn("server", second_extra["_field_updated_at"])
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
