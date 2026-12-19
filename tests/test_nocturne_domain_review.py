from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from nocturne.core_v2.domain_review import (
    DECISIONS_SCHEMA_VERSION,
    build_review_queue,
    validate_review_decisions,
    write_review_queue,
)


class DomainReviewQueueTests(unittest.TestCase):
    def setUp(self):
        self.summary = {
            "audit_version": "nocturne-domain-audit/1",
            "snapshot_date": "2026-12-18",
            "counts": {"sources": 2, "entities": 2, "facts": 3, "relations": 1},
        }
        self.facts = [
            {
                "record_type": "fact", "fact_id": "fact_stat_collision",
                "assignment_status": "ambiguous", "primary_candidate": None,
                "secondary_candidates": [],
                "candidates": [
                    {"domain_id": "arena", "score": 10, "reasons": ["Arena"]},
                    {"domain_id": "rite_of_war", "score": 10, "reasons": ["Rite"]},
                ],
                "flags": ["MULTIPLE_STAT_TERMS_REVIEW", "POSSIBLE_CROSS_DOMAIN", "AMBIGUOUS_DOMAIN"],
                "source_ids": ["src_one"], "evidence_locator_available": False,
                "review_status": "unreviewed", "classification_method": "heuristic",
                "subject": "Combat", "subject_entity_id": "sys_combat",
                "subject_entity_type": "game_system", "predicate": "stat",
                "category": "mechanics", "value": "Power and Dominance differ.",
                "stat_terms": ["Power", "Dominance"], "status": "community",
            },
            {
                "record_type": "fact", "fact_id": "fact_arena",
                "assignment_status": "proposed", "primary_candidate": "arena",
                "secondary_candidates": [],
                "candidates": [{"domain_id": "arena", "score": 10, "reasons": ["Arena"]}],
                "flags": [], "source_ids": ["src_one"], "evidence_locator_available": False,
                "review_status": "unreviewed", "classification_method": "heuristic",
                "subject": "Arena", "subject_entity_id": "game_arena",
                "subject_entity_type": "game_mode", "predicate": "entry_cost",
                "category": "mechanics", "value": "Entry costs 5 attempts.",
                "stat_terms": [], "status": "community",
            },
            {
                "record_type": "fact", "fact_id": "fact_unknown",
                "assignment_status": "unclassified", "primary_candidate": None,
                "secondary_candidates": [], "candidates": [],
                "flags": ["NO_DOMAIN_SIGNAL"], "source_ids": [], "evidence_locator_available": False,
                "review_status": "unreviewed", "classification_method": "heuristic",
                "subject": "General", "subject_entity_id": None,
                "subject_entity_type": None, "predicate": "note", "category": "mechanics",
                "value": "General note.", "stat_terms": [], "status": "community",
            },
        ]
        self.relations = [{
            "record_type": "relation", "relation_id": "rel_unresolved",
            "assignment_status": "weak_signal", "primary_candidate": None,
            "secondary_candidates": [], "candidates": [],
            "flags": ["UNRESOLVED_TO_ENTITY"], "source_ids": ["src_two"],
            "review_status": "unreviewed", "classification_method": "heuristic",
            "from_entity_id": "warden_one", "from_entity_type": "warden",
            "to_entity_id": None, "to_entity_type": None,
            "relation_type": "associated_with", "status": "community",
        }]
        self.queue = build_review_queue(self.summary, self.facts, self.relations)

    def test_priority_order_flags_high_risk_records_before_clear_proposals(self):
        items = self.queue["items"]
        self.assertEqual(items[0]["record_id"], "fact_stat_collision")
        self.assertEqual(items[0]["priority"], "P0")
        self.assertEqual(items[1]["record_id"], "rel_unresolved")
        self.assertEqual(items[1]["priority"], "P0")
        arena = next(item for item in items if item["record_id"] == "fact_arena")
        self.assertEqual(arena["priority"], "P2")
        self.assertEqual(arena["evidence_state"], "source_reference_only")

    def test_fingerprint_is_deterministic_and_changes_with_audit_content(self):
        again = build_review_queue(self.summary, list(reversed(self.facts)), self.relations)
        self.assertEqual(
            self.queue["summary"]["audit_snapshot_fingerprint"],
            again["summary"]["audit_snapshot_fingerprint"],
        )
        changed_facts = [dict(row) for row in self.facts]
        changed_facts[1]["source_ids"] = ["src_two"]
        changed = build_review_queue(self.summary, changed_facts, self.relations)
        self.assertNotEqual(
            self.queue["summary"]["audit_snapshot_fingerprint"],
            changed["summary"]["audit_snapshot_fingerprint"],
        )
        changed_facts[1]["value"] = "A materially edited fact."
        changed_value = build_review_queue(self.summary, changed_facts, self.relations)
        self.assertNotEqual(
            changed["summary"]["audit_snapshot_fingerprint"],
            changed_value["summary"]["audit_snapshot_fingerprint"],
        )

    def test_writer_creates_review_queue_and_decision_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_review_queue(self.queue, tmp)
            self.assertEqual(set(paths), {"summary", "jsonl", "csv", "template"})
            template = json.loads(Path(paths["template"]).read_text(encoding="utf-8"))
            self.assertEqual(template["schema_version"], DECISIONS_SCHEMA_VERSION)
            self.assertEqual(template["decisions"], [])
            self.assertEqual(
                template["audit_snapshot_fingerprint"],
                self.queue["summary"]["audit_snapshot_fingerprint"],
            )
            self.assertIn("domain_id", template["evidence_item_shape"])

    def _decision_doc(self, decision):
        return {
            "schema_version": DECISIONS_SCHEMA_VERSION,
            "audit_snapshot_date": self.queue["summary"]["audit_snapshot_date"],
            "audit_snapshot_fingerprint": self.queue["summary"]["audit_snapshot_fingerprint"],
            "reviewer": "reviewer@example.invalid",
            "reviewed_at": "2026-12-19T10:00:00+03:00",
            "decisions": [decision],
        }

    def test_approval_requires_source_locator_and_excerpt(self):
        result = validate_review_decisions(
            self.queue["summary"], self.queue["items"],
            self._decision_doc({
                "record_type": "fact", "record_id": "fact_arena",
                "decision": "approve", "primary_domain": "arena",
                "evidence": [{"source_id": "src_one", "domain_id": "arena", "stance": "supports", "excerpt": "Arena entry costs five attempts."}],
            }),
        )
        self.assertFalse(result["valid"])
        self.assertIn("PRECISE_LOCATOR_REQUIRED", {x["code"] for x in result["errors"]})

    def test_approval_with_linked_exact_evidence_is_structurally_valid(self):
        result = validate_review_decisions(
            self.queue["summary"], self.queue["items"],
            self._decision_doc({
                "record_type": "fact", "record_id": "fact_arena",
                "decision": "approve", "primary_domain": "arena",
                "evidence": [{
                    "source_id": "src_one", "domain_id": "arena",
                    "locator": "Guide § Arena / Attempts",
                    "stance": "supports", "excerpt": "Arena entry costs five attempts.",
                }],
            }),
        )
        self.assertTrue(result["valid"], result["errors"])
        self.assertFalse(result["applied"])

    def test_evidence_from_another_mode_cannot_support_the_primary_domain(self):
        result = validate_review_decisions(
            self.queue["summary"], self.queue["items"],
            self._decision_doc({
                "record_type": "fact", "record_id": "fact_arena",
                "decision": "approve", "primary_domain": "arena",
                "evidence": [{
                    "source_id": "src_one", "domain_id": "league",
                    "locator": "Guide § Warden League",
                    "stance": "supports", "excerpt": "This is a League claim.",
                }],
            }),
        )
        self.assertFalse(result["valid"])
        codes = {x["code"] for x in result["errors"]}
        self.assertIn("EVIDENCE_DOMAIN_MISMATCH", codes)
        self.assertIn("DOMAIN_SUPPORTING_EVIDENCE_REQUIRED", codes)

    def test_secondary_domain_requires_its_own_domain_scoped_evidence(self):
        result = validate_review_decisions(
            self.queue["summary"], self.queue["items"],
            self._decision_doc({
                "record_type": "fact", "record_id": "fact_arena",
                "decision": "approve", "primary_domain": "arena",
                "secondary_domains": ["league"],
                "evidence": [{
                    "source_id": "src_one", "domain_id": "arena",
                    "locator": "Guide § Arena / Attempts", "stance": "supports",
                    "excerpt": "Arena entry costs five attempts.",
                }],
            }),
        )
        self.assertFalse(result["valid"])
        self.assertIn("DOMAIN_SUPPORTING_EVIDENCE_REQUIRED", {x["code"] for x in result["errors"]})

    def test_domain_change_outside_candidates_requires_rationale(self):
        result = validate_review_decisions(
            self.queue["summary"], self.queue["items"],
            self._decision_doc({
                "record_type": "fact", "record_id": "fact_arena",
                "decision": "change", "primary_domain": "league",
                "evidence": [{
                    "source_id": "src_one", "domain_id": "league",
                    "locator": "Guide § Warden League",
                    "stance": "supports", "excerpt": "This claim concerns Warden League.",
                }],
            }),
        )
        self.assertFalse(result["valid"])
        self.assertIn("CHANGE_RATIONALE_REQUIRED", {x["code"] for x in result["errors"]})

    def test_queue_edit_after_fingerprint_is_rejected(self):
        changed_items = [dict(item) for item in self.queue["items"]]
        arena = next(item for item in changed_items if item["record_id"] == "fact_arena")
        arena["value"] = "Edited after snapshot."
        doc = self._decision_doc({
            "record_type": "fact", "record_id": "fact_arena",
            "decision": "defer", "note": "Later.",
        })
        result = validate_review_decisions(self.queue["summary"], changed_items, doc)
        self.assertIn("QUEUE_CONTENT_FINGERPRINT_MISMATCH", {x["code"] for x in result["errors"]})

    def test_stale_snapshot_duplicate_and_unknown_records_are_rejected(self):
        doc = self._decision_doc({
            "record_type": "fact", "record_id": "fact_missing",
            "decision": "defer", "note": "Later.",
        })
        doc["audit_snapshot_fingerprint"] = "0" * 64
        result = validate_review_decisions(self.queue["summary"], self.queue["items"], doc)
        codes = {x["code"] for x in result["errors"]}
        self.assertIn("AUDIT_FINGERPRINT_MISMATCH", codes)
        self.assertIn("UNKNOWN_RECORD", codes)

        duplicate = self._decision_doc({
            "record_type": "fact", "record_id": "fact_arena",
            "decision": "defer", "note": "Later.",
        })
        duplicate["decisions"].append(dict(duplicate["decisions"][0]))
        result = validate_review_decisions(self.queue["summary"], self.queue["items"], duplicate)
        self.assertIn("DUPLICATE_DECISION", {x["code"] for x in result["errors"]})


if __name__ == "__main__":
    unittest.main()
