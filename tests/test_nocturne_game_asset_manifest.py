import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.audit_nocturne_game_assets import audit_game_assets


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class NocturneGameAssetManifestTests(unittest.TestCase):
    def test_pinned_catalogue_assets_are_complete_and_referenced(self):
        report = audit_game_assets(REPOSITORY_ROOT)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["asset_count"], 496)
        self.assertEqual(report["unique_catalogue_icon_paths"], 496)
        self.assertEqual(
            report["asset_category_counts"],
            {"items": 237, "lovers": 86, "skins": 105, "wardens": 68},
        )
        self.assertEqual(report["missing_assets"], [])
        self.assertEqual(report["unreferenced_assets"], [])
        self.assertEqual(report["duplicate_manifest_paths"], [])
        self.assertEqual(report["source_commit"], "d125061b0ece7019dd95c5e0371cb007703d5ce3")

    def test_audit_fails_closed_when_a_manifest_asset_is_removed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data_dir = root / "nocturne" / "data"
            data_dir.mkdir(parents=True)
            for filename in (
                "catalogue_manifest.json",
                "game_asset_manifest.json",
                "items.json",
                "wardens.json",
                "lovers.json",
                "warden_promotes.json",
                "conclave_levels.json",
                "courtyard_levels.json",
                "lover_presence_levels.json",
            ):
                shutil.copy2(REPOSITORY_ROOT / "nocturne" / "data" / filename, data_dir / filename)

            manifest_path = data_dir / "game_asset_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            removed = manifest["assets"].pop()
            manifest["total_assets"] -= 1
            category = removed["category"]
            manifest["category_counts"][category] -= 1
            if manifest["category_counts"][category] == 0:
                del manifest["category_counts"][category]
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

            report = audit_game_assets(root)
            self.assertFalse(report["ok"])
            self.assertTrue(report["missing_assets"])
            self.assertTrue(report["errors"])

    def test_audit_fails_on_source_pin_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data_dir = root / "nocturne" / "data"
            data_dir.mkdir(parents=True)
            for filename in (
                "catalogue_manifest.json",
                "game_asset_manifest.json",
                "items.json",
                "wardens.json",
                "lovers.json",
                "warden_promotes.json",
                "conclave_levels.json",
                "courtyard_levels.json",
                "lover_presence_levels.json",
            ):
                shutil.copy2(REPOSITORY_ROOT / "nocturne" / "data" / filename, data_dir / filename)
            manifest_path = data_dir / "game_asset_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["source"]["commit"] = "0" * 40
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

            report = audit_game_assets(root)
            self.assertFalse(report["ok"])
            self.assertTrue(any("source.commit" in error for error in report["errors"]))


if __name__ == "__main__":
    unittest.main()
