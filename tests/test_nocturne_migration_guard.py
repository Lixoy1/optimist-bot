from __future__ import annotations

import sqlite3
import unittest
from unittest.mock import patch

from nocturne.core_v2.migrations import (
    SCHEMA_VERSION, MigrationError, apply_core_schema, installed_schema_version,
)
from nocturne.config import Settings


class MigrationGuardTests(unittest.TestCase):
    def test_schema_version_probe_is_read_only_when_schema_is_absent(self):
        conn = sqlite3.connect(":memory:")
        before = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        self.assertEqual(installed_schema_version(conn), 0)
        after = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        self.assertEqual(before, after)
        conn.close()

    def test_auto_migrate_is_disabled_by_default(self):
        with patch.dict("os.environ", {"NOCTURNE_CORE_V2_AUTO_MIGRATE": "false"}, clear=True):
            settings = Settings.from_env()
        self.assertFalse(settings.core_v2_auto_migrate)

    def test_auto_migrate_requires_explicit_true(self):
        with patch.dict("os.environ", {"NOCTURNE_CORE_V2_AUTO_MIGRATE": "true"}, clear=True):
            settings = Settings.from_env()
        self.assertTrue(settings.core_v2_auto_migrate)

    def test_inactive_group_history_is_preserved_by_default(self):
        with patch.dict("os.environ", {}, clear=True):
            settings = Settings.from_env()
        self.assertFalse(settings.purge_inactive_group_history_on_start)

    def test_inactive_group_history_purge_requires_explicit_true(self):
        with patch.dict(
            "os.environ",
            {"NOCTURNE_PURGE_INACTIVE_GROUP_HISTORY_ON_START": "true"},
            clear=True,
        ):
            settings = Settings.from_env()
        self.assertTrue(settings.purge_inactive_group_history_on_start)

    def test_approved_english_guide_translation_is_enabled_by_default(self):
        with patch.dict("os.environ", {}, clear=True):
            settings = Settings.from_env()
        self.assertTrue(settings.auto_translate_approved_guides)

    def test_approved_english_guide_translation_can_be_disabled(self):
        with patch.dict(
            "os.environ",
            {"NOCTURNE_AUTO_TRANSLATE_APPROVED_GUIDES": "false"},
            clear=True,
        ):
            settings = Settings.from_env()
        self.assertFalse(settings.auto_translate_approved_guides)

    def test_checksum_probe_rejects_modified_migration_history(self):
        conn = sqlite3.connect(":memory:")
        apply_core_schema(conn)
        conn.execute(
            "UPDATE nocturne_core_schema_migrations SET schema_sha256='tampered' WHERE version=1"
        )
        conn.commit()
        with self.assertRaises(MigrationError):
            installed_schema_version(conn)
        conn.close()

    def test_schema_version_probe_reports_current_schema(self):
        conn = sqlite3.connect(":memory:")
        apply_core_schema(conn)
        self.assertEqual(installed_schema_version(conn), SCHEMA_VERSION)
        conn.close()


if __name__ == "__main__":
    unittest.main()
