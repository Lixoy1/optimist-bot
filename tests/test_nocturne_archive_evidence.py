from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "research" / "telegram_archives"


class TelegramArchiveEvidenceTests(unittest.TestCase):
    def test_academyvam_reviewed_facts_are_complete_and_traceable(self):
        path = EVIDENCE / "academyvam_reviewed_facts.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(rows), 48)
        ids = [row["fact_id"] for row in rows]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ids, [f"avm-{index:04d}" for index in range(1, 49)])
        for row in rows:
            self.assertTrue(row["claim"].strip())
            self.assertTrue(row["source_ref"].startswith("academyvam:"))
            self.assertTrue(row["published_at"].startswith("20"))
            self.assertTrue(row["evidence_type"])
            self.assertTrue(row["status"])

    def test_archive_manifest_keeps_all_three_sources_and_coverage_limits(self):
        manifest = json.loads(
            (EVIDENCE / "telegram_archive_manifest.json").read_text(encoding="utf-8")
        )
        sources = {item["source_id"]: item for item in manifest["sources"]}
        self.assertEqual(set(sources), {"vampirechat", "newmoon", "academyvam"})
        self.assertEqual(sources["vampirechat"]["messages_with_text"], 43940)
        self.assertEqual(sources["newmoon"]["message_entries"], 279977)
        self.assertEqual(sources["academyvam"]["message_entries"], 5648)
        self.assertEqual(sources["academyvam"]["manually_reviewed_facts"], 48)
        self.assertIn("not all", sources["vampirechat"]["image_ocr_coverage"].lower())
        self.assertIn("not included", sources["academyvam"]["video_coverage"].lower())
        self.assertFalse((ROOT / "nocturne" / "data" / "archive_evidence").exists())


if __name__ == "__main__":
    unittest.main()
