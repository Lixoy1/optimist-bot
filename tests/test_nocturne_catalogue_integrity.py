"""Regression guards for the pinned NOCTURNE game catalogue snapshot.

These checks validate repository-owned metadata only. They do not claim that the
archived game balance is current or that remote image hosting is reachable.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "nocturne" / "data"
PINNED_SOURCE_REF = "d125061b0ece7019dd95c5e0371cb007703d5ce3"
EXPECTED_COUNTS = {
    "items": 237,
    "wardens": 68,
    "lovers": 45,
    "warden_promotes": 8,
    "conclave_levels": 180,
    "courtyard_levels": 210,
    "lover_presence_levels": 155,
}
IMAGE_PATH_RE = re.compile(
    r"^(?:items|wardens|lovers|skins)/[A-Za-z0-9._-]+\\.webp$"
)


def load_json(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


class CatalogueIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = load_json("catalogue_manifest.json")
        cls.items = load_json("items.json")
        cls.wardens = load_json("wardens.json")
        cls.lovers = load_json("lovers.json")
        cls.warden_promotes = load_json("warden_promotes.json")
        cls.conclave_levels = load_json("conclave_levels.json")
        cls.courtyard_levels = load_json("courtyard_levels.json")
        cls.lover_presence_levels = load_json("lover_presence_levels.json")
        cls.names_ru = load_json("names_ru.json")

    def test_manifest_stays_pinned_to_the_reviewed_source_snapshot(self):
        source = self.manifest["data_source"]
        self.assertEqual(source["ref"], PINNED_SOURCE_REF)
        self.assertIn("Not a live game API", source["note"])
        self.assertEqual(self.manifest["schema_version"], 1)

    def test_manifest_record_counts_match_the_catalogue_files(self):
        actual = {
            "items": len(self.items),
            "wardens": len(self.wardens),
            "lovers": len(self.lovers),
            "warden_promotes": len(self.warden_promotes),
            "conclave_levels": len(self.conclave_levels),
            "courtyard_levels": len(self.courtyard_levels),
            "lover_presence_levels": len(self.lover_presence_levels),
        }
        self.assertEqual(actual, EXPECTED_COUNTS)
        self.assertEqual(self.manifest["records"], EXPECTED_COUNTS)

    def test_primary_catalogue_records_have_unique_ids_and_names(self):
        for label, rows in (
            ("items", self.items),
            ("wardens", self.wardens),
            ("lovers", self.lovers),
        ):
            with self.subTest(catalogue=label):
                ids = [row.get("id") for row in rows]
                names = [row.get("name") for row in rows]
                self.assertTrue(all(value is not None for value in ids))
                self.assertTrue(all(isinstance(value, str) and value for value in names))
                self.assertEqual(len(ids), len(set(ids)), f"duplicate {label} IDs")
                self.assertEqual(len(names), len(set(names)), f"duplicate {label} names")

    def test_russian_names_cover_every_primary_catalogue_record(self):
        expected = {
            "warden": {row["name"] for row in self.wardens},
            "lover": {row["name"] for row in self.lovers},
            "item": {row["name"] for row in self.items},
        }
        for section, names in expected.items():
            translations = self.names_ru.get(section, {})
            with self.subTest(section=section):
                missing = sorted(name for name in names if not translations.get(name))
                self.assertEqual(missing, [], f"missing Russian names in {section}")

    def test_all_catalogue_image_paths_are_safe_and_unique(self):
        paths = []
        paths.extend(row.get("icon_path") for row in self.items)
        paths.extend(row.get("icon_path") for row in self.wardens)
        paths.extend(row.get("icon_path_male") for row in self.lovers)
        paths.extend(row.get("icon_path_female") for row in self.lovers)

        nested_skins = [
            skin
            for row in (*self.wardens, *self.lovers)
            for skin in (row.get("skins") or [])
        ]
        paths.extend(skin.get("icon_path") for skin in nested_skins)

        paths = [path for path in paths if path]
        invalid = sorted(path for path in paths if not IMAGE_PATH_RE.fullmatch(path))
        self.assertEqual(invalid, [], "image paths must be relative, scoped and WebP-only")
        self.assertEqual(len(paths), len(set(paths)), "duplicate image paths")
        self.assertEqual(len(nested_skins), self.manifest["images"]["skins"])
        self.assertEqual(
            sum(bool(row.get("icon_path_male")) + bool(row.get("icon_path_female"))
                for row in self.lovers),
            self.manifest["images"]["lovers"],
        )
        self.assertEqual(
            sum(bool(row.get("icon_path")) for row in self.wardens),
            self.manifest["images"]["wardens"],
        )
        self.assertEqual(
            sum(bool(row.get("icon_path")) for row in self.items),
            self.manifest["images"]["items"],
        )

    def test_catalogue_manifest_does_not_claim_live_game_verification(self):
        note = self.manifest["verification"]["game_balance"].casefold()
        self.assertIn("historical snapshot", note)
        self.assertIn("current verification", note)


if __name__ == "__main__":
    unittest.main()
