from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from nocturne.store import SQLiteStore


class PrivateWelcomeDeliveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "welcome.sqlite3"
        self.store = SQLiteStore(self.database_path)

    def tearDown(self) -> None:
        self.store.connection.close()
        self.temp_dir.cleanup()

    def test_delivery_claim_is_one_time_and_completion_is_persistent(self) -> None:
        user_ref = "0123456789abcdef"

        self.assertTrue(self.store.claim_private_welcome_delivery(user_ref))
        self.assertFalse(self.store.claim_private_welcome_delivery(user_ref))
        self.assertTrue(self.store.complete_private_welcome_delivery(user_ref))
        self.assertFalse(self.store.claim_private_welcome_delivery(user_ref))

    def test_failed_delivery_can_be_retried(self) -> None:
        user_ref = "fedcba9876543210"

        self.assertTrue(self.store.claim_private_welcome_delivery(user_ref))
        self.assertTrue(self.store.release_private_welcome_claim(user_ref))
        self.assertTrue(self.store.claim_private_welcome_delivery(user_ref))

    def test_invalid_or_non_pseudonymous_refs_are_rejected(self) -> None:
        for value in ("", "123", "123456789012345", "user:0123456789abcdef", "g123456789abcdef"):
            with self.subTest(value=value):
                self.assertFalse(self.store.claim_private_welcome_delivery(value))

    def test_existing_private_users_are_seeded_as_legacy_once(self) -> None:
        self.store.connection.close()

        # Simulate the prior deployed database: usage telemetry already exists,
        # while this feature's one-time seed marker has not yet been written.
        connection = sqlite3.connect(self.database_path)
        connection.execute(
            """
            INSERT INTO usage_entities(
                chat_type,entity_ref,chat_id,title,username,first_seen_at,last_seen_at,active,is_admin
            ) VALUES('private','user:aaaaaaaaaaaaaaaa',NULL,'','',1,1,1,0)
            """
        )
        connection.execute(
            "DELETE FROM runtime_feature_migrations WHERE migration_key=?",
            ("private_welcome_seed_v1",),
        )
        connection.commit()
        connection.close()

        store = SQLiteStore(self.database_path)
        try:
            self.assertFalse(store.claim_private_welcome_delivery("aaaaaaaaaaaaaaaa"))

            # A user who appears after the one-time seed is still considered new.
            store.record_usage_event(
                "private_message_received",
                {"chat_type": "private", "user_ref": "bbbbbbbbbbbbbbbb"},
            )
            self.assertTrue(store.claim_private_welcome_delivery("bbbbbbbbbbbbbbbb"))

            # Restarting does not repeat the seed or classify later arrivals as legacy.
            store.connection.close()
            store = SQLiteStore(self.database_path)
            self.assertFalse(store.claim_private_welcome_delivery("aaaaaaaaaaaaaaaa"))
            self.assertFalse(store.claim_private_welcome_delivery("bbbbbbbbbbbbbbbb"))
        finally:
            store.connection.close()


if __name__ == "__main__":
    unittest.main()
