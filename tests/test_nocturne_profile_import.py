import json
import unittest

from nocturne.profile_import import (
    ProfileImportError, parse_player_export, build_player_export, MAX_EXPORT_BYTES,
)


class ProfileImportTests(unittest.TestCase):
    def test_valid_game_profile_is_normalized(self):
        payload = {
            "schema_version": 1,
            "server": "104",
            "region": "EU",
            "level": 350,
            "focus": "intellect",
            "resources": {"blood": 2_500_000_000, "gems": 120},
            "wardens": [{"id": 10010, "name": "LORENZO", "level": 50}],
            "lovers": [{"id": 20010, "name": "MICHAEL"}],
            "items": [{"id": 4176, "count": 12}],
        }
        profile = parse_player_export(json.dumps(payload).encode("utf-8"))
        self.assertEqual(profile["level"], 350)
        self.assertEqual(profile["server"], "104")
        self.assertEqual(profile["resources"]["blood"], 2_500_000_000)
        self.assertEqual(len(profile["wardens"]), 1)

    def test_sensitive_fields_are_rejected_recursively(self):
        payload = {
            "schema_version": 1,
            "wardens": [{"id": 10010, "auth_token": "do-not-store"}],
        }
        with self.assertRaises(ProfileImportError):
            parse_player_export(json.dumps(payload).encode("utf-8"))

    def test_unknown_top_level_keys_are_rejected(self):
        payload = {"schema_version": 1, "account_id": "private"}
        with self.assertRaises(ProfileImportError):
            parse_player_export(json.dumps(payload).encode("utf-8"))

    def test_invalid_level_and_negative_resources_are_rejected(self):
        with self.assertRaises(ProfileImportError):
            parse_player_export(b'{"schema_version":1,"level":0}')
        with self.assertRaises(ProfileImportError):
            parse_player_export(b'{"schema_version":1,"resources":{"blood":-10}}')

    def test_non_object_and_large_file_are_rejected(self):
        with self.assertRaises(ProfileImportError):
            parse_player_export(b"[]")
        with self.assertRaises(ProfileImportError):
            parse_player_export(b" " * (MAX_EXPORT_BYTES + 1))

    def test_export_round_trips_game_data_and_omits_internal_metadata(self):
        row = {
            "server": "104",
            "region": "EU",
            "level": 350,
            "profile_json": json.dumps({
                "focus": "intellect",
                "goal": "Save blood",
                "resources": {"blood": 2500},
                "_field_updated_at": {"blood": 1_797_000_000, "focus": 1_797_000_100},
                "_import_timestamp_fields": ["blood", "focus"],
                "import_source": "user_supplied_json",
                "imported_at": "2026-12-15T10:00:00Z",
            }),
        }
        exported = build_player_export(row)
        restored = parse_player_export(exported)
        self.assertEqual(restored["server"], "104")
        self.assertEqual(restored["level"], 350)
        self.assertEqual(restored["resources"], {"blood": 2500})
        self.assertEqual(restored["field_updated_at"]["blood"], "2026-12-11T14:40:00Z")
        self.assertNotIn("import_source", restored)
        self.assertNotIn("imported_at", restored)
        self.assertNotIn("_field_updated_at", restored)

    def test_timestamp_fields_require_timezone_aware_iso_dates(self):
        with self.assertRaises(ProfileImportError):
            parse_player_export(b'{"schema_version":1,"updated_at":"2026-12-15T10:00:00"}')
        with self.assertRaises(ProfileImportError):
            parse_player_export(
                b'{"schema_version":1,"field_updated_at":{"blood":"not-a-date"}}'
            )

    def test_nested_depth_is_bounded(self):
        payload = {"schema_version": 1, "wardens": []}
        current = payload["wardens"]
        for _ in range(10):
            node = {}
            current.append(node)
            current = node.setdefault("next", [])
        with self.assertRaises(ProfileImportError):
            parse_player_export(json.dumps(payload).encode("utf-8"))


if __name__ == "__main__":
    unittest.main()
