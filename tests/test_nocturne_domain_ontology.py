from __future__ import annotations

import sqlite3
import unittest

from nocturne.core_v2.migrations import (
    SCHEMA_VERSION,
    apply_core_schema,
    installed_schema_version,
)
from nocturne.core_v2.domain_audit import DOMAIN_IDS


class GameDomainOntologyMigrationTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")

    def tearDown(self):
        self.conn.close()

    def test_domain_ontology_migration_is_registered_and_seeded(self):
        result = apply_core_schema(self.conn)
        self.assertEqual(SCHEMA_VERSION, 7)
        self.assertTrue(result.applied)
        self.assertEqual(installed_schema_version(self.conn), 7)

        domains = {
            row["domain_id"]: dict(row)
            for row in self.conn.execute("SELECT * FROM game_domains")
        }
        self.assertIn("rite_of_war", domains)
        self.assertIn("fishing", domains)
        self.assertIn("dark_lake_temple", domains)
        self.assertIn("dark_lake_bulk_redeem", domains)
        self.assertIn("events", domains)
        self.assertIn("rankings", domains)
        self.assertIn("events_rankings", domains)
        self.assertIn("heirs", domains)
        self.assertIn("account_progression", domains)
        self.assertIn("account_dominance", domains)
        self.assertIn("warden_dominance", domains)
        self.assertIn("intimacy_dominance", domains)
        self.assertIn("warden_power", domains)
        self.assertEqual(domains["account_progression"]["parent_domain_id"], "game_systems")
        self.assertEqual(domains["account_dominance"]["parent_domain_id"], "account_progression")
        self.assertEqual(domains["warden_dominance"]["parent_domain_id"], "account_dominance")
        self.assertEqual(domains["intimacy_dominance"]["parent_domain_id"], "account_dominance")
        self.assertEqual(domains["warden_power"]["parent_domain_id"], "warden_system")
        self.assertEqual(domains["rite_of_war"]["parent_domain_id"], "guild_system")
        self.assertEqual(domains["fishing"]["parent_domain_id"], "dark_lake_temple")
        self.assertEqual(domains["dark_lake_bulk_redeem"]["parent_domain_id"], "dark_lake_temple")
        self.assertEqual(domains["events"]["parent_domain_id"], "game_systems")
        self.assertEqual(domains["rankings"]["parent_domain_id"], "game_systems")
        self.assertEqual(domains["events_rankings"]["status"], "deprecated")
        self.assertEqual(domains["heirs"]["parent_domain_id"], "family_system")
        self.assertIn("Четыре базовых атрибута", domains["warden_attributes"]["description"])
        self.assertIn("Не путать", domains["warden_power"]["description"])
        self.assertGreaterEqual(len(domains), 35)
        self.assertEqual(set(domains), DOMAIN_IDS)

    def test_domain_aliases_are_language_aware(self):
        apply_core_schema(self.conn)
        rows = self.conn.execute(
            """SELECT domain_id, language, alias_type
               FROM game_domain_aliases
               WHERE normalized_alias IN ('rite of war','война гильдий')
               ORDER BY language"""
        ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["domain_id"] for row in rows}, {"rite_of_war"})
        self.assertEqual({row["language"] for row in rows}, {"en", "ru"})


    def test_dark_lake_temple_is_umbrella_not_fishing_alias(self):
        apply_core_schema(self.conn)
        aliases = self.conn.execute(
            """SELECT domain_id, resolution_status
               FROM game_domain_aliases
               WHERE normalized_alias='dark lake temple'
               ORDER BY domain_id"""
        ).fetchall()
        mapping = {row["domain_id"]: row["resolution_status"] for row in aliases}
        self.assertEqual(mapping["dark_lake_temple"], "confirmed")
        self.assertEqual(mapping["fishing"], "deprecated")


    def test_events_and_rankings_are_separate_and_legacy_domain_is_deprecated(self):
        apply_core_schema(self.conn)
        domains = {
            row["domain_id"]: row
            for row in self.conn.execute(
                "SELECT domain_id,status FROM game_domains"
            )
        }
        self.assertEqual(domains["events"]["status"], "active")
        self.assertEqual(domains["rankings"]["status"], "active")
        self.assertEqual(domains["events_rankings"]["status"], "deprecated")

    def test_stat_metric_aliases_do_not_collapse_power_and_dominance(self):
        apply_core_schema(self.conn)
        aliases = self.conn.execute(
            """SELECT domain_id,normalized_alias,language
               FROM game_domain_aliases
               WHERE normalized_alias IN ('power','dominance','господство','боевая мощь')
               ORDER BY normalized_alias"""
        ).fetchall()
        mapping = {
            (row["normalized_alias"], row["language"]): row["domain_id"]
            for row in aliases
        }
        self.assertEqual(mapping[("power", "en")], "warden_power")
        self.assertEqual(mapping[("dominance", "en")], "account_dominance")
        self.assertEqual(mapping[("господство", "ru")], "account_dominance")
        self.assertEqual(mapping[("боевая мощь", "ru")], "warden_power")

    def test_dominance_aliases_separate_components_and_leave_generic_term_unresolved(self):
        apply_core_schema(self.conn)
        rows = self.conn.execute(
            """SELECT domain_id,normalized_alias,language,resolution_status
               FROM game_domain_aliases
               WHERE normalized_alias IN (
                 'dominance','господство','warden dominance','intimacy dominance',
                 'profile dominance','господство смотрителя','господство близости'
               )"""
        ).fetchall()
        mapping = {
            (row["normalized_alias"], row["language"]): (
                row["domain_id"], row["resolution_status"]
            )
            for row in rows
        }
        self.assertEqual(mapping[("warden dominance", "en")][0], "warden_dominance")
        self.assertEqual(mapping[("intimacy dominance", "en")][0], "intimacy_dominance")
        self.assertEqual(mapping[("profile dominance", "en")][0], "account_dominance")
        self.assertEqual(mapping[("господство смотрителя", "ru")][0], "warden_dominance")
        self.assertEqual(mapping[("господство близости", "ru")][0], "intimacy_dominance")
        self.assertEqual(mapping[("dominance", "en")][1], "unresolved")
        self.assertEqual(mapping[("господство", "ru")][1], "unresolved")

    def test_domain_links_are_additive_and_support_secondary_scope(self):
        apply_core_schema(self.conn)
        tables = {
            row["name"]
            for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        self.assertTrue({
            "entity_domain_links",
            "fact_domain_links",
            "relation_domain_links",
            "evidence_domain_links",
        }.issubset(tables))

        indexes = {
            row["name"]
            for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
        }
        self.assertIn("idx_fact_domain_one_primary", indexes)
        self.assertIn("idx_relation_domain_one_primary", indexes)

    def test_migration_is_idempotent_and_checksum_pinned(self):
        first = apply_core_schema(self.conn)
        second = apply_core_schema(self.conn)
        self.assertTrue(first.applied)
        self.assertFalse(second.applied)
        self.assertEqual(installed_schema_version(self.conn), SCHEMA_VERSION)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM game_domains").fetchone()[0],
            self.conn.execute(
                "SELECT COUNT(DISTINCT domain_id) FROM game_domains"
            ).fetchone()[0],
        )


if __name__ == "__main__":
    unittest.main()
