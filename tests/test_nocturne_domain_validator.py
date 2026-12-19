from __future__ import annotations

import json
import sqlite3
import unittest

from nocturne.core_v2.migrations import apply_core_schema
from nocturne.core_v2.domain_validator import validate_fact_claim, validate_fact_claims


class DomainEvidenceValidatorTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        apply_core_schema(self.conn)
        self._seed_base()

    def tearDown(self):
        self.conn.close()

    def _seed_base(self):
        now = "2026-12-19T00:00:00Z"
        self.conn.execute(
            """INSERT INTO sources(
                source_id,source_type,title,url_status,first_retrieved_at,last_retrieved_at
            ) VALUES(?,?,?,?,?,?)""",
            ("src_rite", "official", "Rite of War Evidence", "unverified", now, now),
        )
        self.conn.execute(
            """INSERT INTO entities(
                entity_id,entity_type,canonical_name,first_seen_at,last_seen_at
            ) VALUES(?,?,?,?,?)""",
            ("team_rite", "warden_team", "Rite of War Team", now, now),
        )
        self.conn.execute(
            """INSERT INTO evidence_snapshots(
                evidence_id,source_id,captured_at,evidence_kind,excerpt,review_status
            ) VALUES(?,?,?,?,?,?)""",
            (
                "ev_rite_1", "src_rite", now, "official_page",
                "Rite of War team Dominance determines 125 HP. The team has five Wardens.",
                "reviewed",
            ),
        )
        self.conn.execute(
            """INSERT INTO facts(
                fact_id,version,subject_id,predicate,value_json,status,
                content_hash,change_kind,notes,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                "fact_rite_team_hp", 1, "team_rite", "team_hp_stat",
                json.dumps({"stat_id": "dominance", "value": 125}),
                "official", "hash_fact_1", "initial", "", now,
            ),
        )
        self.conn.execute(
            """INSERT INTO fact_evidence(
                fact_id,fact_version,evidence_id,stance,note
            ) VALUES(?,?,?,?,?)""",
            ("fact_rite_team_hp", 1, "ev_rite_1", "supports", ""),
        )
        self.conn.commit()

    def _assign_fact_domain(self, domain="rite_of_war", review_status="reviewed", scope="primary"):
        self.conn.execute(
            """INSERT OR REPLACE INTO fact_domain_links(
                fact_id,fact_version,domain_id,scope_role,classification_method,
                review_status,confidence,notes,assigned_at
            ) VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                "fact_rite_team_hp", 1, domain, scope, "manual",
                review_status, 1.0, "", "2026-12-19T00:00:00Z",
            ),
        )
        self.conn.commit()

    def _assign_evidence_domain(
        self, domain="rite_of_war", review_status="reviewed", scope="primary",
        evidence_id="ev_rite_1",
    ):
        self.conn.execute(
            """INSERT OR REPLACE INTO evidence_domain_links(
                evidence_id,domain_id,scope_role,section_locator,review_status,notes,assigned_at
            ) VALUES(?,?,?,?,?,?,?)""",
            (
                evidence_id, domain, scope, "section:team-hp",
                review_status, "", "2026-12-19T00:00:00Z",
            ),
        )
        self.conn.commit()

    def _validate(self, **overrides):
        args = {
            "fact_id": "fact_rite_team_hp",
            "version": 1,
            "requested_domains": ["rite_of_war"],
            "as_of": "2026-12-19",
        }
        args.update(overrides)
        return validate_fact_claim(self.conn, **args)

    def test_legacy_fact_without_reviewed_domain_is_blocked(self):
        result = self._validate()
        codes = {item["code"] for item in result["violations"]}
        self.assertFalse(result["allowed"])
        self.assertIn("UNCLASSIFIED_FACT", codes)

    def test_fact_from_neighboring_domain_is_blocked(self):
        self._assign_fact_domain(domain="fishing")
        self._assign_evidence_domain(domain="fishing")
        result = self._validate()
        codes = {item["code"] for item in result["violations"]}
        self.assertFalse(result["allowed"])
        self.assertIn("DOMAIN_MISMATCH", codes)
        self.assertIn("EVIDENCE_DOMAIN_MISMATCH", codes)

    def test_same_domain_fact_without_domain_scoped_evidence_is_blocked(self):
        self._assign_fact_domain()
        result = self._validate()
        codes = {item["code"] for item in result["violations"]}
        self.assertFalse(result["allowed"])
        self.assertIn("EVIDENCE_DOMAIN_MISMATCH", codes)

    def test_context_only_evidence_cannot_support_a_game_rule(self):
        self._assign_fact_domain()
        self._assign_evidence_domain(scope="context_only")
        result = self._validate()
        codes = {item["code"] for item in result["violations"]}
        self.assertFalse(result["allowed"])
        self.assertIn("MISSING_DOMAIN_EVIDENCE", codes)

    def test_reviewed_same_domain_evidence_allows_a_claim(self):
        self._assign_fact_domain()
        self._assign_evidence_domain()
        result = self._validate(
            requested_domains="rite_of_war",
            expected_subject_types="warden_team",
            claimed_stat_id="Dominance",
            numeric_assertions=[{"value": 125, "unit": "HP"}],
        )
        self.assertTrue(result["allowed"])
        self.assertEqual(result["matched_domains"], ["rite_of_war"])
        self.assertEqual(result["supporting_evidence_ids"], ["ev_rite_1"])
        self.assertEqual(result["violations"], [])

    def test_wrong_entity_type_stat_and_numeric_value_are_rejected(self):
        self._assign_fact_domain()
        self._assign_evidence_domain()
        result = self._validate(
            expected_subject_types=["warden"],
            claimed_stat_id="Power",
            numeric_assertions=[{"value": 999, "unit": "HP"}],
        )
        codes = {item["code"] for item in result["violations"]}
        self.assertFalse(result["allowed"])
        self.assertIn("ENTITY_TYPE_MISMATCH", codes)
        self.assertIn("STAT_SUBSTITUTION", codes)
        self.assertIn("UNSUPPORTED_NUMBER", codes)


    def test_caller_stat_label_cannot_override_structured_fact_stat(self):
        self._assign_fact_domain()
        self._assign_evidence_domain()
        result = self._validate(
            claimed_stat_id="Power",
            source_stat_id="Power",
        )
        self.assertIn("STAT_SUBSTITUTION", {item["code"] for item in result["violations"]})


    def test_comparison_does_not_allow_evidence_from_another_requested_domain(self):
        self._assign_fact_domain(domain="rite_of_war")
        self.conn.execute(
            """INSERT INTO evidence_snapshots(
                evidence_id,source_id,captured_at,evidence_kind,excerpt,review_status
            ) VALUES(?,?,?,?,?,?)""",
            (
                "ev_arena_1", "src_rite", "2026-12-19T00:00:00Z",
                "community_page", "Arena Power affects Arena challenge damage.", "reviewed",
            ),
        )
        self.conn.execute(
            """INSERT INTO fact_evidence(
                fact_id,fact_version,evidence_id,stance,note
            ) VALUES(?,?,?,?,?)""",
            ("fact_rite_team_hp", 1, "ev_arena_1", "supports", ""),
        )
        self.conn.execute(
            """INSERT INTO evidence_domain_links(
                evidence_id,domain_id,scope_role,section_locator,review_status,notes,assigned_at
            ) VALUES(?,?,?,?,?,?,?)""",
            (
                "ev_arena_1", "arena", "primary", "section:arena",
                "reviewed", "", "2026-12-19T00:00:00Z",
            ),
        )
        self.conn.commit()
        self._assign_evidence_domain(domain="arena", evidence_id="ev_arena_1")
        result = self._validate(requested_domains=["rite_of_war", "arena"])
        codes = {item["code"] for item in result["violations"]}
        self.assertFalse(result["allowed"])
        self.assertIn("EVIDENCE_DOMAIN_MISMATCH", codes)

    def test_qualifying_evidence_surfaces_a_condition_warning(self):
        self._assign_fact_domain()
        self._assign_evidence_domain(scope="qualifies")
        result = self._validate()
        self.assertTrue(result["allowed"])
        self.assertIn("EVIDENCE_QUALIFIES", {item["code"] for item in result["warnings"]})


    def test_future_valid_from_date_blocks_a_fact(self):
        self._assign_fact_domain()
        self._assign_evidence_domain()
        self.conn.execute(
            "UPDATE facts SET valid_from='2026-12-20' WHERE fact_id=? AND version=?",
            ("fact_rite_team_hp", 1),
        )
        self.conn.commit()
        result = self._validate(as_of="2026-12-19")
        self.assertIn("VERSION_NOT_YET_VALID", {item["code"] for item in result["violations"]})

    def test_server_scoped_fact_requires_matching_target_server(self):
        self._assign_fact_domain()
        self._assign_evidence_domain()
        self.conn.execute(
            "UPDATE facts SET server_scope='server-42' WHERE fact_id=? AND version=?",
            ("fact_rite_team_hp", 1),
        )
        self.conn.commit()
        missing = self._validate()
        self.assertIn("SERVER_SCOPE_REQUIRED", {item["code"] for item in missing["violations"]})
        mismatch = self._validate(target_server_scope="server-17")
        self.assertIn("SERVER_SCOPE_MISMATCH", {item["code"] for item in mismatch["violations"]})
        match = self._validate(target_server_scope="server-42")
        self.assertNotIn("SERVER_SCOPE_REQUIRED", {item["code"] for item in match["violations"]})
        self.assertNotIn("SERVER_SCOPE_MISMATCH", {item["code"] for item in match["violations"]})

    def test_stat_specific_claim_without_fact_stat_metadata_is_blocked(self):
        self._assign_fact_domain()
        self._assign_evidence_domain()
        self.conn.execute(
            "UPDATE facts SET value_json=? WHERE fact_id=? AND version=?",
            (json.dumps({"value": 125}), "fact_rite_team_hp", 1),
        )
        self.conn.commit()
        result = self._validate(claimed_stat_id="Dominance")
        self.assertIn("STAT_UNVERIFIED", {item["code"] for item in result["violations"]})

    def test_fact_status_community_warns_but_does_not_inflate_authority(self):
        self._assign_fact_domain()
        self._assign_evidence_domain()
        self.conn.execute(
            "UPDATE facts SET status='community' WHERE fact_id=? AND version=?",
            ("fact_rite_team_hp", 1),
        )
        self.conn.commit()
        result = self._validate()
        warning_codes = {item["code"] for item in result["warnings"]}
        self.assertTrue(result["allowed"])
        self.assertIn("SOURCE_STATUS_LIMITED", warning_codes)

    def test_outdated_fact_version_is_blocked(self):
        self._assign_fact_domain()
        self._assign_evidence_domain()
        self.conn.execute(
            "UPDATE facts SET status='outdated' WHERE fact_id=? AND version=?",
            ("fact_rite_team_hp", 1),
        )
        self.conn.commit()
        result = self._validate()
        codes = {item["code"] for item in result["violations"]}
        self.assertFalse(result["allowed"])
        self.assertIn("VERSION_STALE", codes)

    def test_expired_fact_is_blocked_even_if_domain_and_evidence_are_valid(self):
        self._assign_fact_domain()
        self._assign_evidence_domain()
        self.conn.execute(
            "UPDATE facts SET valid_until='2026-12-18' WHERE fact_id=? AND version=?",
            ("fact_rite_team_hp", 1),
        )
        self.conn.commit()
        result = self._validate(as_of="2026-12-19")
        self.assertIn("VERSION_STALE", {item["code"] for item in result["violations"]})

    def test_claim_bundle_keeps_each_fact_in_its_own_domain(self):
        self._assign_fact_domain()
        self._assign_evidence_domain()
        result = validate_fact_claims(self.conn, [
            {
                "fact_id": "fact_rite_team_hp",
                "version": 1,
                "domain_id": "rite_of_war",
                "expected_subject_types": ["warden_team"],
                "claimed_stat_id": "dominance",
            },
            {
                "fact_id": "fact_rite_team_hp",
                "version": 1,
                "domain_id": "arena",
            },
        ])
        self.assertFalse(result["allowed"])
        self.assertEqual(result["blocked_claims"], [1])
        self.assertTrue(result["results"][0]["allowed"])
        self.assertFalse(result["results"][1]["allowed"])


if __name__ == "__main__":
    unittest.main()
