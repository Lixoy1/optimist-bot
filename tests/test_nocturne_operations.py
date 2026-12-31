import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from nocturne.store import SQLiteStore


class NocturneOperationsStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = SQLiteStore(Path(self.temp_dir.name) / "operations.sqlite3")

    def tearDown(self):
        self.store.close()
        self.temp_dir.cleanup()

    def test_usage_metrics_count_private_users_groups_requests_and_replies(self):
        private_fields = {"chat_type": "private", "user_ref": "hmac-user-ref-1"}
        group_fields = {
            "chat_type": "supergroup",
            "chat_id": -100123,
            "chat_title": "Night Guild",
            "chat_username": "night_guild",
        }

        self.store.record_usage_event("private_message_received", private_fields)
        self.store.record_usage_event("private_message_received", private_fields)
        self.store.record_usage_event("group_membership", {
            **group_fields, "action": "added", "new_status": "administrator",
        })
        self.store.record_usage_event("group_interaction_received", group_fields)
        self.store.record_usage_event("reply_sent", {**group_fields, "message_kind": "text"})

        summary = self.store.get_usage_summary(days=7)

        self.assertEqual(summary["groups_total"], 1)
        self.assertEqual(summary["groups_active"], 1)
        self.assertEqual(summary["private_users"], 1)
        self.assertEqual(summary["lifetime"]["private_requests"], 2)
        self.assertEqual(summary["lifetime"]["group_requests"], 1)
        self.assertEqual(summary["lifetime"]["replies"], 1)
        self.assertEqual(summary["recent"]["requests"], 3)
        self.assertEqual(summary["top_groups"][0]["title"], "Night Guild")
        self.assertNotIn("user_id", summary["top_groups"][0])

    def test_removed_group_is_not_counted_as_currently_active(self):
        fields = {
            "chat_type": "group",
            "chat_id": -200,
            "chat_title": "Old Guild",
            "chat_username": "old_guild",
        }
        self.store.record_usage_event("group_membership", {
            **fields, "action": "added", "new_status": "member",
        })
        self.store.record_usage_event("group_membership", {
            **fields, "action": "removed", "new_status": "left",
        })
        summary = self.store.get_usage_summary(days=7)
        self.assertEqual(summary["groups_total"], 1)
        self.assertEqual(summary["groups_active"], 0)

    def test_private_usage_storage_keeps_only_the_hmac_reference(self):
        self.store.record_usage_event(
            "private_message_received",
            {"chat_type": "private", "user_ref": "ab12cd34ef56"},
        )
        row = self.store.connection.execute(
            "SELECT entity_ref,chat_id,title,username FROM usage_entities WHERE chat_type='private'"
        ).fetchone()
        self.assertEqual(row["entity_ref"], "user:ab12cd34ef56")
        self.assertIsNone(row["chat_id"])
        self.assertEqual(row["title"], "")
        self.assertEqual(row["username"], "")


    def test_public_feed_post_claim_is_idempotent_but_detects_edits(self):
        self.assertTrue(self.store.claim_community_feed_post(
            "academy_vampires", 700, "hash-v1", "2026-12-20T15:00:00+00:00"
        ))
        self.assertFalse(self.store.claim_community_feed_post(
            "academy_vampires", 700, "hash-v1", "2026-12-20T15:00:00+00:00"
        ))
        self.assertTrue(self.store.claim_community_feed_post(
            "academy_vampires", 700, "hash-v2", "2026-12-20T15:00:00+00:00"
        ))


    def test_date_only_event_forecasts_are_persisted_without_a_time_window(self):
        forecasts = [{
            "title": "Властители Неба",
            "expected_date": "2026-12-21",
            "confidence": "community",
        }]
        self.assertTrue(self.store.replace_game_event_forecasts(
            "academy_vampires",
            "https://t.me/academyvam/103",
            "2026-12-20T18:16:00+03:00",
            forecasts,
        ))
        self.assertFalse(self.store.replace_game_event_forecasts(
            "academy_vampires",
            "https://t.me/academyvam/103",
            "2026-12-20T18:16:00+03:00",
            forecasts,
        ))
        result = self.store.list_game_event_forecasts(source_id="academy_vampires", today="2026-12-20")
        self.assertEqual(result[0]["title"], "Властители Неба")
        self.assertEqual(result[0]["expected_date"], "2026-12-21")
        self.assertNotIn("starts_at", result[0])
        self.assertNotIn("ends_at", result[0])



    def test_upcoming_events_from_separate_posts_in_same_source_coexist(self):
        self.store.replace_game_event_forecasts(
            "academy_vampires", "https://t.me/academyvam/103",
            "2026-12-20T18:16:00+03:00",
            [{"title": "Властители Неба", "expected_date": "2026-12-21", "confidence": "community"}],
        )
        self.store.replace_game_event_forecasts(
            "academy_vampires", "https://t.me/academyvam/104",
            "2026-12-20T19:16:00+03:00",
            [{"title": "Зимний бал", "expected_date": "2026-12-22", "confidence": "community"}],
        )
        rows = self.store.list_game_event_forecasts(
            source_id="academy_vampires", today="2026-12-20"
        )
        self.assertEqual(
            {row["title"] for row in rows},
            {"Властители Неба", "Зимний бал"},
        )

    def test_past_date_only_event_forecasts_are_hidden_from_calendar(self):
        self.assertTrue(self.store.replace_game_event_forecasts(
            "academy_vampires",
            "https://t.me/academyvam/699",
            "2026-12-18T18:16:00+03:00",
            [{
                "title": "Старое событие",
                "expected_date": "2026-12-19",
                "confidence": "community",
            }],
        ))
        self.assertEqual(
            self.store.list_game_event_forecasts(
                source_id="academy_vampires", today="2026-12-20"
            ),
            [],
        )

    def test_updated_date_only_event_forecast_replaces_its_expected_date(self):
        first = [{
            "title": "Властители Неба",
            "expected_date": "2026-12-21",
            "confidence": "community",
        }]
        second = [{
            "title": "Властители Неба",
            "expected_date": "2026-12-22",
            "confidence": "community",
        }]
        self.assertTrue(self.store.replace_game_event_forecasts(
            "academy_vampires", "https://t.me/academyvam/103",
            "2026-12-20T18:16:00+03:00", first,
        ))
        self.assertTrue(self.store.replace_game_event_forecasts(
            "academy_vampires", "https://t.me/academyvam/103",
            "2026-12-20T18:16:00+03:00", second,
        ))
        result = self.store.list_game_event_forecasts(
            source_id="academy_vampires", today="2026-12-20"
        )
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["expected_date"], "2026-12-22")

    def test_ranking_forecasts_replace_old_rotation_without_dates(self):
        first = [
            {"position": 1, "title": "Рост таланта"},
            {"position": 2, "title": "Траты летучих мышей"},
        ]
        self.assertTrue(self.store.replace_game_ranking_forecasts(
            "academy_vampires", "https://t.me/academyvam/700",
            "2026-12-20T15:00:00+00:00", first,
        ))
        self.assertFalse(self.store.replace_game_ranking_forecasts(
            "academy_vampires", "https://t.me/academyvam/700",
            "2026-12-20T15:00:00+00:00", first,
        ))
        updated = [
            {"position": 1, "title": "Рост влечения"},
            {"position": 2, "title": "Близость межсервер"},
        ]
        self.assertTrue(self.store.replace_game_ranking_forecasts(
            "academy_vampires", "https://t.me/academyvam/701",
            "2026-12-21T15:00:00+00:00", updated,
        ))
        results = self.store.list_game_ranking_forecasts(source_id="academy_vampires")
        self.assertEqual([row["title"] for row in results], ["Рост влечения", "Близость межсервер"])
        self.assertFalse(any("starts_at" in row or "ends_at" in row for row in results))

    def test_chat_stickers_are_isolated_and_limited_per_chat(self):
        self.assertEqual(
            self.store.get_chat_media_settings(-100),
            {"stickers_enabled": True, "sticker_chance": 0.20},
        )
        for index in range(85):
            self.store.remember_chat_sticker(-100, f"file-{index}", "🙂", "set")
        self.store.remember_chat_sticker(-200, "other-chat-sticker", "😎", "other")
        stickers = self.store.list_chat_stickers(-100)
        self.assertEqual(len(stickers), 80)
        self.assertNotIn("other-chat-sticker", {item["file_id"] for item in stickers})
        self.assertEqual(
            self.store.list_chat_stickers(-100, ("🙂",))[0]["emoji"],
            "🙂",
        )



    def test_group_news_subscriptions_are_separate_from_game_reminders(self):
        self.store.set_reminder_subscription(-100, True)
        self.assertFalse(self.store.community_broadcast_subscription_enabled(-100))
        self.store.set_community_broadcast_subscription(-100, True)
        self.assertTrue(self.store.community_broadcast_subscription_enabled(-100))
        self.assertEqual(self.store.list_community_broadcast_subscribers(), [-100])
        self.store.set_community_broadcast_subscription(-100, False)
        self.assertEqual(self.store.list_community_broadcast_subscribers(), [])
        self.assertTrue(self.store.reminder_subscription_enabled(-100))

    def test_group_news_delivery_claim_is_idempotent_per_group_and_semantic_key(self):
        self.assertFalse(self.store.community_broadcast_delivery_exists(-100, "event-1"))
        self.assertTrue(self.store.claim_community_broadcast_delivery(
            -100, "event-1", "gov_announcements", "https://t.me/gov_announcements/1"
        ))
        self.assertTrue(self.store.community_broadcast_delivery_exists(-100, "event-1"))
        self.store.release_community_broadcast_delivery(-100, "event-1")
        self.assertFalse(self.store.community_broadcast_delivery_exists(-100, "event-1"))
        self.assertTrue(self.store.claim_community_broadcast_delivery(
            -100, "event-1", "gov_announcements", "https://t.me/gov_announcements/1"
        ))
        self.assertFalse(self.store.claim_community_broadcast_delivery(
            -100, "event-1", "academyvam", "https://t.me/academyvam/2"
        ))
        self.assertTrue(self.store.claim_community_broadcast_delivery(
            -200, "event-1", "gov_announcements", "https://t.me/gov_announcements/1"
        ))

    def test_group_preferences_persist_separately_and_do_not_change_personal_defaults(self):
        first = self.store.get_group_preferences(-100)
        self.assertEqual(first["profanity"], "adaptive")
        self.assertEqual(first["tone"], "classic")
        self.store.set_group_preference(-100, "profanity", "off")
        self.store.set_group_preference(-100, "tone", "banter")
        self.store.set_group_preference(-100, "length", "short")
        self.assertEqual(self.store.get_group_preferences(-100)["profanity"], "off")
        self.assertEqual(self.store.get_group_preferences(-100)["tone"], "banter")
        self.assertEqual(self.store.get_group_preferences(-100)["length"], "short")
        self.assertEqual(self.store.get_group_preferences(-200)["profanity"], "adaptive")
        self.assertEqual(self.store.get_user_preferences(123)["profanity"], "adaptive")
        with self.assertRaises(ValueError):
            self.store.set_group_preference(-100, "humor", "absurd")

    def test_group_media_settings_persist(self):
        result = self.store.set_chat_media_settings(
            -100, stickers_enabled=False, sticker_chance=0.1
        )
        self.assertFalse(result["stickers_enabled"])
        self.assertEqual(result["sticker_chance"], 0.1)
        self.assertFalse(self.store.get_chat_media_settings(-100)["stickers_enabled"])


    def test_calendar_digest_queue_coalesces_updates_and_waits_for_quiet_period(self):
        from unittest.mock import patch

        with patch("nocturne.store.time.time", side_effect=[100.0, 115.0]):
            self.assertEqual(self.store.queue_game_calendar_digest([-100, -200, -100]), 2)
            self.store.queue_game_calendar_digest([-100])

        self.assertEqual(
            self.store.list_due_game_calendar_digests(now=150.0, quiet_seconds=60),
            [],
        )
        due = self.store.list_due_game_calendar_digests(now=176.0, quiet_seconds=60)
        self.assertEqual([row["chat_id"] for row in due], [-200, -100])
        chat_one = next(row for row in due if row["chat_id"] == -100)
        self.assertEqual(chat_one["revision"], 2)
        self.assertEqual(chat_one["first_queued_at"], 100.0)
        self.assertEqual(chat_one["updated_at"], 115.0)

    def test_calendar_digest_max_wait_flushes_continuous_updates(self):
        from unittest.mock import patch

        with patch("nocturne.store.time.time", return_value=100.0):
            self.store.queue_game_calendar_digest([-100])
        with patch("nocturne.store.time.time", return_value=650.0):
            self.store.queue_game_calendar_digest([-100])

        due = self.store.list_due_game_calendar_digests(
            now=701.0, quiet_seconds=120, max_wait_seconds=600,
        )
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0]["chat_id"], -100)

    def test_calendar_digest_completion_is_revision_safe_and_retryable(self):
        from unittest.mock import patch

        with patch("nocturne.store.time.time", side_effect=[100.0, 110.0, 200.0]):
            self.store.queue_game_calendar_digest([-100])
            self.store.queue_game_calendar_digest([-100])
            self.assertFalse(self.store.complete_game_calendar_digest(-100, 1))
            self.assertTrue(self.store.retry_game_calendar_digest(-100, 2, delay_seconds=30))
        self.assertEqual(
            self.store.list_due_game_calendar_digests(now=220.0, quiet_seconds=1),
            [],
        )
        self.assertTrue(self.store.complete_game_calendar_digest(-100, 2))
        self.assertEqual(
            self.store.list_due_game_calendar_digests(now=500.0, quiet_seconds=1),
            [],
        )


class GameCalendarPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = SQLiteStore(Path(self.temp_dir.name) / "calendar.sqlite3")

    def tearDown(self):
        self.store.close()
        self.temp_dir.cleanup()

    def item(self, item_key, starts_at, ends_at):
        return {
            "item_key": item_key,
            "source_id": "dampirology",
            "source_url": "https://t.me/dampirology/650",
            "title": "Рост таланта",
            "item_type": "ranking",
            "starts_at": starts_at,
            "ends_at": ends_at,
            "confidence": "forecast",
            "published_at": "2026-12-20T10:00:00+03:00",
        }

    def future_window(self, start_days=2, end_days=3):
        moscow = timezone(timedelta(hours=3))
        now = datetime.now(moscow)
        starts_at = (now + timedelta(days=start_days)).isoformat(timespec="seconds")
        ends_at = (now + timedelta(days=end_days)).isoformat(timespec="seconds")
        return starts_at, ends_at


    def test_identical_calendar_event_from_another_channel_is_not_duplicated(self):
        starts_at, ends_at = self.future_window()
        first = self.item("event-official", starts_at, ends_at)
        first.update({
            "source_id": "gov_announcements",
            "source_url": "https://t.me/gov_announcements/100",
            "title": "Ночной музей",
            "item_type": "event",
            "confidence": "confirmed",
        })
        second = dict(first)
        second.update({
            "item_key": "event-community",
            "source_id": "academy_vampires",
            "source_url": "https://t.me/academyvam/200",
            "confidence": "community",
        })
        self.assertTrue(self.store.upsert_game_calendar_item(first))
        self.assertFalse(self.store.upsert_game_calendar_item(second))
        rows = self.store.list_game_calendar_items()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source_id"], "gov_announcements")
        self.assertEqual(rows[0]["confidence"], "confirmed")

    def test_updated_ranking_replaces_old_window_without_promoting_forecast(self):
        moscow = timezone(timedelta(hours=3))
        start = datetime.now(moscow) + timedelta(days=2)
        first = self.item(
            "ranking-window-1",
            start.isoformat(timespec="seconds"),
            (start + timedelta(days=1)).isoformat(timespec="seconds"),
        )
        second = self.item(
            "ranking-window-2",
            (start + timedelta(days=1)).isoformat(timespec="seconds"),
            (start + timedelta(days=2)).isoformat(timespec="seconds"),
        )
        self.assertTrue(self.store.upsert_game_calendar_item(first))
        self.assertTrue(self.store.upsert_game_calendar_item(second))
        items = self.store.list_game_calendar_items()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["item_key"], "ranking-window-2")
        self.assertEqual(items[0]["confidence"], "forecast")

    def test_duplicate_calendar_item_is_idempotent(self):
        starts_at, ends_at = self.future_window()
        item = self.item("ranking-window", starts_at, ends_at)
        self.assertTrue(self.store.upsert_game_calendar_item(item))
        self.assertFalse(self.store.upsert_game_calendar_item(item))
        self.assertEqual(len(self.store.list_game_calendar_items()), 1)


if __name__ == "__main__":
    unittest.main()
