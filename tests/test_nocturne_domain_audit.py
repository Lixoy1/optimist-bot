from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from nocturne.core_v2.domain_audit import audit_package, write_audit_report


class DomainAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "package"
        self.root.mkdir()
        self._write("manifest.json", {
            "snapshot_date": "2026-12-18",
            "sources": 2, "entities": 7, "facts": 19, "relations": 1,
        })
        self._write("sources.json", {
            "schema_version": "nocturne-sources/2",
            "items": [
                {"source_id": "src_rite", "name": "Rite guide", "type": "community"},
                {"source_id": "src_fishing", "name": "Fishing guide", "type": "community"},
            ],
        })
        self._write("entities.json", {
            "schema_version": "nocturne-entities/2",
            "items": [
                {"entity_id": "event_rite_of_war", "entity_type": "game_mode", "name": "Rite of War"},
                {"entity_id": "event_fishing", "entity_type": "game_mode", "name": "Fishing"},
                {"entity_id": "warden_carmilla", "entity_type": "warden", "name": "Carmilla"},
                {"entity_id": "event_soulfire_cemetery", "entity_type": "event", "name": "Soulfire Cemetery"},
                {"entity_id": "opaque_system_01", "entity_type": "game_system", "aliases": ["Arena"]},
                {"entity_id": "game_system_arena", "entity_type": "game_system"},
                {"entity_id": "metric_power", "entity_type": "metric", "name": "Power"},
            ],
        })
        self._write("facts.json", {
            "schema_version": "nocturne-facts/2",
            "snapshot_date": "2026-12-18",
            "count": 19,
            "items": [
                {
                    "fact_id": "fact_rite", "subject": "Rite of War",
                    "predicate": "team_stat",
                    "value": "Two Warden teams use Dominance.",
                    "status": "community", "category": "mechanics",
                    "subject_entity_id": "event_rite_of_war",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_fishing", "subject": "Fishing",
                    "predicate": "pulling_stat",
                    "value": "The old guide describes fish pulling.",
                    "status": "community", "category": "mechanics",
                    "subject_entity_id": "event_fishing",
                    "source_ids": ["src_fishing"],
                },
                {
                    "fact_id": "fact_ambiguous", "subject": "Competitive modes",
                    "predicate": "comparison",
                    "value": "Arena and Warden League use Power and Dominance in separate systems.",
                    "status": "community", "category": "mechanics",
                    "subject_entity_id": "warden_carmilla",
                    "source_ids": ["missing_source"],
                },
                {
                    "fact_id": "fact_unknown", "subject": "misc",
                    "predicate": "note", "value": "A general note with no mode.",
                    "status": "community", "category": "mechanics",
                    "source_ids": [],
                },
                {
                    "fact_id": "fact_weak", "subject": "Combat",
                    "predicate": "metric", "value": "Power",
                    "status": "community", "category": "power",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_dark_lake_bulk",
                    "subject": "Dark Lake Temple Bulk Redeem",
                    "predicate": "feature",
                    "value": "Bulk Redeem is a separate temple feature.",
                    "status": "official", "category": "gameplay",
                    "source_ids": ["src_fishing"],
                },
                {
                    "fact_id": "fact_dark_lake_umbrella",
                    "subject": "Dark Lake Temple",
                    "predicate": "system",
                    "value": "Dark Lake Temple contains multiple activities.",
                    "status": "community", "category": "game_system",
                    "source_ids": ["src_fishing"],
                },
                {
                    "fact_id": "fact_relationship_buff",
                    "subject": "feature:Relationship Buff",
                    "predicate": "level_and_title_slots",
                    "value": "Version 1.052.015 added an optimization to Relationship Buff: players can raise its level and expand title slots.",
                    "value_ru": "В версии 1.052.015 для Relationship Buff добавлена возможность повышать уровень и расширять слоты титулов.",
                    "status": "official", "category": "release_notes",
                    "source_ids": ["src_fishing"],
                },
                {
                    "fact_id": "fact_event_soulfire",
                    "subject": "event:Soulfire Cemetery",
                    "predicate": "event_type",
                    "value": "Recurring cross-server minigame with perimeter board and dice movement.",
                    "status": "community", "category": "events",
                    "subject_entity_id": "event_soulfire_cemetery",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_rankings",
                    "subject": "system:Rankings",
                    "predicate": "server_categories",
                    "value": "Server rankings and leaderboard categories.",
                    "status": "community", "category": "rankings",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_entity_alias",
                    "subject": "system:Combat",
                    "predicate": "flag",
                    "value": "Guardian Flag",
                    "status": "community", "category": "mechanics",
                    "subject_entity_id": "opaque_system_01",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_entity_slug",
                    "subject": "system:Combat",
                    "predicate": "flag",
                    "value": "Guardian Flag",
                    "status": "community", "category": "mechanics",
                    "subject_entity_id": "game_system_arena",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_power_metric",
                    "subject": "metric:Power",
                    "subject_entity_id": "metric_power",
                    "predicate": "formula",
                    "value": "Power is based on Strength Talent stars.",
                    "status": "community",
                    "category": "mechanics",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_dominance_metric",
                    "subject": "metric:Dominance",
                    "predicate": "profile_metric",
                    "value": "Account Dominance is the Lord profile progression metric.",
                    "status": "community",
                    "category": "mechanics",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_strength_attribute",
                    "subject": "attribute:Strength",
                    "predicate": "warden_attribute",
                    "value": "Strength is one of the four Warden attributes.",
                    "status": "community",
                    "category": "attributes",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_warden_dominance",
                    "subject": "metric:Warden Dominance",
                    "predicate": "component",
                    "value": "Warden Dominance is the Warden-specific contribution metric.",
                    "status": "community",
                    "category": "progress_metric",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_intimacy_dominance",
                    "subject": "metric:Intimacy Dominance",
                    "predicate": "component",
                    "value": "Intimacy Dominance comes from training and marrying children.",
                    "status": "community",
                    "category": "progress_metric",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_profile_dominance",
                    "subject": "metric:Profile Dominance",
                    "predicate": "aggregate",
                    "value": "Total Dominance is the aggregate shown on the player profile.",
                    "status": "community",
                    "category": "progress_metric",
                    "source_ids": ["src_rite"],
                },
                {
                    "fact_id": "fact_generic_dominance",
                    "subject": "Combat",
                    "predicate": "metric",
                    "value": "Dominance",
                    "status": "community",
                    "category": "dominance",
                    "source_ids": ["src_rite"],
                },
            ],
        })
        self._write("relations.json", {
            "schema_version": "nocturne-relations/2",
            "count": 1,
            "items": [{
                "relation_id": "rel_1",
                "from_entity": "Carmilla", "to_entity": "Rite of War",
                "type": "participates_in", "status": "community",
                "source_ids": ["src_rite"],
                "from_entity_id": "warden_carmilla",
                "to_entity_id": "event_rite_of_war",
                "from_resolution": {"status": "resolved"},
                "to_resolution": {"status": "resolved"},
            }],
        })

    def tearDown(self):
        self.temp.cleanup()

    def _write(self, name, value):
        (self.root / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def test_domain_specific_facts_receive_only_unreviewed_proposals(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        self.assertEqual(rows["fact_rite"]["primary_candidate"], "rite_of_war")
        self.assertEqual(rows["fact_fishing"]["primary_candidate"], "fishing")
        self.assertEqual(rows["fact_rite"]["review_status"], "unreviewed")
        self.assertEqual(rows["fact_rite"]["classification_method"], "heuristic")

    def test_ambiguous_and_unknown_facts_are_not_forced_into_a_domain(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        self.assertEqual(rows["fact_ambiguous"]["assignment_status"], "ambiguous")
        self.assertIsNone(rows["fact_ambiguous"]["primary_candidate"])
        self.assertEqual(rows["fact_unknown"]["assignment_status"], "unclassified")
        self.assertEqual(rows["fact_weak"]["assignment_status"], "weak_signal")
        self.assertIsNone(rows["fact_weak"]["primary_candidate"])
        self.assertEqual(rows["fact_dark_lake_umbrella"]["assignment_status"], "weak_signal")
        self.assertIsNone(rows["fact_dark_lake_umbrella"]["primary_candidate"])

    def test_missing_source_and_stat_collision_are_flagged(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        self.assertIn("UNKNOWN_SOURCE_ID", rows["fact_ambiguous"]["flags"])
        self.assertIn("MULTIPLE_STAT_TERMS_REVIEW", rows["fact_ambiguous"]["flags"])
        self.assertIn("NO_DOMAIN_SIGNAL", rows["fact_unknown"]["flags"])
        self.assertIn("WEAK_DOMAIN_SIGNAL", rows["fact_weak"]["flags"])


    def test_event_entity_is_classified_under_events(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        self.assertEqual(rows["fact_event_soulfire"]["primary_candidate"], "events")

    def test_ranking_category_is_not_mixed_with_events(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        self.assertEqual(rows["fact_rankings"]["primary_candidate"], "rankings")
        self.assertNotEqual(rows["fact_rankings"]["primary_candidate"], "events")

    def test_localized_entity_alias_produces_only_a_reviewable_weak_signal(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        row = rows["fact_entity_alias"]
        self.assertIn("arena", [item["domain_id"] for item in row["candidates"]])
        self.assertEqual(row["assignment_status"], "weak_signal")
        self.assertIsNone(row["primary_candidate"])

    def test_underscored_entity_id_is_normalized_for_domain_matching(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        row = rows["fact_entity_slug"]
        self.assertIn("arena", [item["domain_id"] for item in row["candidates"]])
        self.assertEqual(row["assignment_status"], "weak_signal")
        self.assertIsNone(row["primary_candidate"])

    def test_power_dominance_and_attributes_are_distinct_domains(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        self.assertEqual(rows["fact_power_metric"]["primary_candidate"], "warden_power")
        self.assertEqual(rows["fact_dominance_metric"]["primary_candidate"], "account_dominance")
        self.assertEqual(rows["fact_strength_attribute"]["primary_candidate"], "warden_attributes")
        self.assertNotEqual(
            rows["fact_power_metric"]["primary_candidate"],
            rows["fact_dominance_metric"]["primary_candidate"],
        )

    def test_warden_intimacy_and_profile_dominance_are_separate(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        self.assertEqual(rows["fact_warden_dominance"]["primary_candidate"], "warden_dominance")
        self.assertEqual(rows["fact_intimacy_dominance"]["primary_candidate"], "intimacy_dominance")
        self.assertEqual(rows["fact_profile_dominance"]["primary_candidate"], "account_dominance")
        self.assertEqual(rows["fact_generic_dominance"]["assignment_status"], "weak_signal")
        self.assertIsNone(rows["fact_generic_dominance"]["primary_candidate"])
        self.assertEqual(
            len({
                rows["fact_warden_dominance"]["primary_candidate"],
                rows["fact_intimacy_dominance"]["primary_candidate"],
                rows["fact_profile_dominance"]["primary_candidate"],
            }),
            3,
        )

    def test_generic_power_word_remains_weak_without_metric_context(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        self.assertEqual(rows["fact_weak"]["assignment_status"], "weak_signal")
        self.assertIsNone(rows["fact_weak"]["primary_candidate"])
        self.assertIn("warden_power", [x["domain_id"] for x in rows["fact_weak"]["candidates"]])

    def test_title_word_suffix_does_not_trigger_fishing(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        row = rows["fact_relationship_buff"]
        self.assertNotIn("fishing", [item["domain_id"] for item in row["candidates"]])
        self.assertNotIn("lover_relationships", [item["domain_id"] for item in row["candidates"]])
        self.assertEqual(row["assignment_status"], "unclassified")

    def test_dark_lake_bulk_redeem_is_not_misclassified_as_fishing(self):
        report = audit_package(self.root)
        rows = {row["fact_id"]: row for row in report["facts"]}
        bulk = rows["fact_dark_lake_bulk"]
        self.assertEqual(bulk["primary_candidate"], "dark_lake_bulk_redeem")
        self.assertIn("dark_lake_temple", bulk["secondary_candidates"])
        self.assertNotEqual(bulk["primary_candidate"], "fishing")

    def test_audit_does_not_modify_source_package(self):
        before = {
            path.name: path.read_bytes()
            for path in self.root.iterdir()
        }
        audit_package(self.root)
        after = {
            path.name: path.read_bytes()
            for path in self.root.iterdir()
        }
        self.assertEqual(before, after)

    def test_manifest_count_mismatches_are_reported(self):
        facts = json.loads((self.root / "facts.json").read_text(encoding="utf-8"))
        facts["count"] = 999
        (self.root / "facts.json").write_text(
            json.dumps(facts), encoding="utf-8"
        )
        report = audit_package(self.root)
        self.assertIn("facts_file_count", report["summary"]["manifest_mismatches"])


    def test_real_repository_snapshot_is_audited_without_auto_approval(self):
        package = (
            Path(__file__).resolve().parents[1]
            / "nocturne" / "data" / "knowledge_base"
        )
        report = audit_package(package)
        manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(
            report["summary"]["counts"],
            {key: manifest[key] for key in ("sources", "entities", "facts", "relations")},
        )
        self.assertEqual(report["summary"]["manifest_mismatches"], {})
        self.assertTrue(all(
            row["review_status"] == "unreviewed"
            and row["classification_method"] == "heuristic"
            for row in report["facts"]
        ))
        self.assertTrue(any(
            row["primary_candidate"] == "rite_of_war"
            for row in report["facts"]
        ))
        self.assertTrue(any(
            row["primary_candidate"] == "fishing"
            for row in report["facts"]
        ))

    def test_report_writer_creates_jsonl_csv_and_summary(self):
        report = audit_package(self.root)
        output = Path(self.temp.name) / "audit"
        paths = write_audit_report(report, output)
        self.assertEqual(len(paths), 5)
        self.assertTrue((output / "audit_summary.json").is_file())
        self.assertTrue((output / "fact_domain_audit.jsonl").is_file())
        self.assertTrue((output / "fact_domain_audit.csv").is_file())
        self.assertEqual(
            len((output / "fact_domain_audit.jsonl").read_text(encoding="utf-8").splitlines()),
            19,
        )


if __name__ == "__main__":
    unittest.main()
