import json
import time
import unittest
from types import SimpleNamespace
from pathlib import Path
import tempfile

from nocturne.store import SQLiteStore

from nocturne.bot import NocturneApplication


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

    def test_undated_import_is_not_presented_as_fresh(self):
        profile = {
            "server": "104",
            "level": 350,
            "profile_json": json.dumps({
                "blood": 2500000000,
                "resources": {"blood": 2500000000},
                "import_source": "user_supplied_json",
                "imported_at": "2026-12-15T10:00:00Z",
                "_field_updated_at": {"blood": time.time(), "resources": time.time()},
                "_import_timestamp_fields": [],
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
