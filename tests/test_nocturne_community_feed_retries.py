import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path

from nocturne.store import SQLiteStore


class CommunityFeedRetryStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.store = SQLiteStore(Path(self.temp_dir.name) / "nocturne.sqlite3")
        self.addCleanup(self.store.connection.close)

    def test_post_is_leased_then_failed_then_retried_and_completed(self):
        source_id = "dampirology"
        post_id = 123
        digest = "hash-v1"

        retry_candidate = {
            "source_id": source_id,
            "source_username": "dampirology",
            "message_id": post_id,
            "content_hash": digest,
            "text": "25.12.2026 стартует событие «Зимний бал».",
        }
        self.assertTrue(
            self.store.claim_community_feed_post(
                source_id, post_id, digest, candidate=retry_candidate
            )
        )
        self.assertFalse(self.store.claim_community_feed_post(source_id, post_id, digest))

        self.store.fail_community_feed_post(
            source_id, post_id, digest, error="provider_unavailable"
        )
        row = self.store.connection.execute(
            "SELECT status,attempts,last_error,retry_after FROM community_feed_posts "
            "WHERE source_id=? AND post_id=?",
            (source_id, post_id),
        ).fetchone()
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(row["last_error"], "provider_unavailable")
        self.assertGreater(float(row["retry_after"]), 0)
        due = self.store.list_due_community_feed_posts(limit=10)
        self.assertEqual(len(due), 0)  # Backoff has not expired.
        self.store.connection.execute(
            "UPDATE community_feed_posts SET retry_after=0 WHERE source_id=? AND post_id=?",
            (source_id, post_id),
        )
        self.store.connection.commit()
        due = self.store.list_due_community_feed_posts(limit=10)
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0]["candidate"]["text"], retry_candidate["text"])

        self.store.connection.execute(
            "UPDATE community_feed_posts SET retry_after=0 WHERE source_id=? AND post_id=?",
            (source_id, post_id),
        )
        self.store.connection.commit()
        self.assertTrue(self.store.claim_community_feed_post(source_id, post_id, digest))

        self.store.complete_community_feed_post(source_id, post_id, digest)
        row = self.store.connection.execute(
            "SELECT status,lease_until,retry_after,last_error FROM community_feed_posts "
            "WHERE source_id=? AND post_id=?",
            (source_id, post_id),
        ).fetchone()
        self.assertEqual(row["status"], "completed")
        self.assertEqual(row["lease_until"], 0)
        self.assertEqual(row["retry_after"], 0)
        self.assertIsNone(row["last_error"])
        self.assertFalse(self.store.claim_community_feed_post(source_id, post_id, digest))
        self.assertEqual(self.store.list_due_community_feed_posts(), [])
        stored = self.store.connection.execute(
            "SELECT candidate_json FROM community_feed_posts WHERE source_id=? AND post_id=?",
            (source_id, post_id),
        ).fetchone()
        self.assertIsNone(stored["candidate_json"])


    def test_legacy_migration_reopens_only_recent_rows(self):
        path = Path(self.temp_dir.name) / "legacy.sqlite3"
        timezone = ZoneInfo("Europe/Moscow")
        now = datetime.now(timezone)
        old_db = sqlite3.connect(path)
        old_db.execute(
            """
            CREATE TABLE community_feed_posts (
                source_id TEXT NOT NULL,
                post_id INTEGER NOT NULL,
                content_hash TEXT NOT NULL,
                published_at TEXT,
                checked_at REAL NOT NULL,
                PRIMARY KEY(source_id, post_id)
            )
            """
        )
        old_db.executemany(
            "INSERT INTO community_feed_posts VALUES(?,?,?,?,?)",
            [
                (
                    "dampirology", 1, "recent",
                    (now - timedelta(hours=12)).isoformat(), 1.0,
                ),
                (
                    "dampirology", 2, "stale",
                    (now - timedelta(days=4)).isoformat(), 1.0,
                ),
            ],
        )
        old_db.commit()
        old_db.close()

        upgraded = SQLiteStore(path)
        try:
            rows = {
                int(row["post_id"]): str(row["status"])
                for row in upgraded.connection.execute(
                    "SELECT post_id,status FROM community_feed_posts"
                ).fetchall()
            }
            self.assertEqual(rows[1], "pending")
            self.assertEqual(rows[2], "completed")
        finally:
            upgraded.close()

    def test_edited_content_gets_a_new_processing_attempt(self):
        self.assertTrue(self.store.claim_community_feed_post("dampirology", 44, "old"))
        self.store.complete_community_feed_post("dampirology", 44, "old")
        self.assertTrue(self.store.claim_community_feed_post("dampirology", 44, "edited"))
        row = self.store.connection.execute(
            "SELECT content_hash,status,attempts FROM community_feed_posts "
            "WHERE source_id=? AND post_id=?",
            ("dampirology", 44),
        ).fetchone()
        self.assertEqual(row["content_hash"], "edited")
        self.assertEqual(row["status"], "processing")
        self.assertEqual(row["attempts"], 1)


if __name__ == "__main__":
    unittest.main()
