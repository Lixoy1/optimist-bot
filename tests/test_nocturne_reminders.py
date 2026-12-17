import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from nocturne.reminders import (
    DEFAULT_EVENTS,
    MOSCOW_TZ,
    event_due_at,
    format_schedule,
    normalize_event_id,
    normalize_event_time,
    reminder_text,
)
from nocturne.store import SQLiteStore


class ReminderScheduleTests(unittest.TestCase):
    def test_event_names_resolve_from_russian_and_english_aliases(self):
        self.assertEqual(normalize_event_id("Бегемот"), "behemoth")
        self.assertEqual(normalize_event_id("Тёмная пропасть"), "behemoth")
        self.assertEqual(normalize_event_id("underworld"), "underworld")
        self.assertEqual(normalize_event_id("Нижний мир"), "underworld")
        self.assertEqual(normalize_event_id("Рыбалка"), "fishing")
        self.assertEqual(normalize_event_id("fishing"), "fishing")
        self.assertEqual(normalize_event_id("Храм Тёмного озера"), "fishing")
        self.assertIsNone(normalize_event_id("неизвестное событие"))

    def test_event_time_is_validated_and_normalized(self):
        self.assertEqual(normalize_event_time("09:05"), "09:05")
        self.assertEqual(normalize_event_time("20:00"), "20:00")
        with self.assertRaises(ValueError):
            normalize_event_time("25:10")
        with self.assertRaises(ValueError):
            normalize_event_time("20:00:30")

    def test_default_schedule_is_explicitly_daily_and_uses_moscow_time(self):
        self.assertEqual(
            [(event.event_id, event.default_time) for event in DEFAULT_EVENTS],
            [("fishing", "12:00"), ("underworld", "12:00"), ("behemoth", "20:00")],
        )
        schedule = format_schedule()
        self.assertIn("Рыбалка — Храм Тёмного озера", schedule)
        self.assertIn("12:00–14:00 МСК", schedule)
        self.assertIn("Нижний мир", schedule)
        self.assertIn("12:00 МСК (до следующего сброса)", schedule)
        self.assertIn("Тёмная пропасть — Бегемот", schedule)
        self.assertIn("20:00–21:00 МСК", schedule)
        self.assertNotIn("11:00 МСК", schedule)

    def test_custom_fishing_time_moves_its_two_hour_window(self):
        self.assertIn("13:15–15:15 МСК", format_schedule({"fishing": "13:15"}))

    def test_reminder_messages_cover_all_three_events_and_windows(self):
        events = {event.event_id: event for event in DEFAULT_EVENTS}
        fishing_message = reminder_text(events["fishing"], "12:00")
        underworld_message = reminder_text(events["underworld"], "12:00")
        behemoth_message = reminder_text(events["behemoth"], "20:00")

        self.assertIn("Рыбалка", fishing_message)
        self.assertIn("12:00–14:00 МСК", fishing_message)
        self.assertIn("Нижний мир", underworld_message)
        self.assertIn("до следующего суточного сброса", underworld_message)
        self.assertIn("Бегемот", behemoth_message)
        self.assertIn("20:00–21:00 МСК", behemoth_message)

    def test_due_window_triggers_at_event_start_and_catches_short_delay(self):
        now = datetime(2026, 12, 15, 20, 1, tzinfo=MOSCOW_TZ)
        due = event_due_at("20:00", now)
        self.assertEqual(due.hour, 20)
        self.assertEqual(due.minute, 0)
        self.assertIsNone(event_due_at("20:00", datetime(2026, 12, 15, 19, 59, tzinfo=MOSCOW_TZ)))
        self.assertIsNone(event_due_at("20:00", datetime(2026, 12, 15, 20, 3, tzinfo=MOSCOW_TZ)))


class ReminderPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = SQLiteStore(Path(self.temp_dir.name) / "reminders.sqlite3")

    def tearDown(self):
        self.store.close()
        self.temp_dir.cleanup()

    def test_subscription_and_custom_times_are_persisted_per_chat(self):
        self.store.set_reminder_subscription(-100123, True)
        self.assertTrue(self.store.reminder_subscription_enabled(-100123))
        self.assertEqual(self.store.list_reminder_subscribers(), [-100123])
        self.store.set_reminder_override(-100123, "behemoth", "20:30")
        self.assertEqual(self.store.get_reminder_overrides(-100123), {"behemoth": "20:30"})
        self.store.set_reminder_subscription(-100123, False)
        self.assertFalse(self.store.reminder_subscription_enabled(-100123))
        self.assertEqual(self.store.list_reminder_subscribers(), [])

    def test_daily_delivery_claim_is_idempotent(self):
        self.assertTrue(self.store.claim_reminder_delivery(123, "behemoth", "2026-12-15"))
        self.assertFalse(self.store.claim_reminder_delivery(123, "behemoth", "2026-12-15"))
        self.assertTrue(self.store.claim_reminder_delivery(123, "behemoth", "2026-12-16"))
        self.assertTrue(self.store.claim_reminder_delivery(456, "behemoth", "2026-12-15"))


if __name__ == "__main__":
    unittest.main()
