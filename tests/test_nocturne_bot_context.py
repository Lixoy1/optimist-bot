import json
import time
import unittest

from nocturne.bot import NocturneApplication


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
