import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from nocturne.reminders import (
    DEFAULT_EVENTS,
    MOSCOW_TZ,
    calendar_notice_due_at,
    calendar_reminder_text,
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
        self.assertEqual(normalize_event_id("Война гильдий"), "guild_war")
        self.assertEqual(normalize_event_id("Rite of War"), "guild_war")
        self.assertIsNone(normalize_event_id("неизвестное событие"))

    def test_event_time_is_validated_and_normalized(self):
        self.assertEqual(normalize_event_time("09:05"), "09:05")
        self.assertEqual(normalize_event_time("20:00"), "20:00")
        with self.assertRaises(ValueError):
            normalize_event_time("25:10")
        with self.assertRaises(ValueError):
            normalize_event_time("20:00:30")

    def test_default_schedule_keeps_daily_events_and_weekly_guild_war(self):
        self.assertEqual(
            [(event.event_id, event.default_time) for event in DEFAULT_EVENTS],
            [("fishing", "12:00"), ("underworld", "12:00"), ("behemoth", "20:00"), ("guild_war", "10:00")],
        )
        guild_war = next(event for event in DEFAULT_EVENTS if event.event_id == "guild_war")
        self.assertEqual(guild_war.weekday, 5)
        self.assertEqual(guild_war.duration_minutes, 12 * 60)
        schedule = format_schedule()
        self.assertIn("Рыбалка — Храм Тёмного озера", schedule)
        self.assertIn("12:00–14:00 МСК", schedule)
        self.assertIn("Нижний мир", schedule)
        self.assertIn("12:00 МСК (до следующего сброса)", schedule)
        self.assertIn("Тёмная пропасть — Бегемот", schedule)
        self.assertIn("20:00–21:00 МСК", schedule)
        self.assertIn("Война гильдий — Rite of War", schedule)
        self.assertIn("каждую субботу, 10:00–22:00 МСК", schedule)
        self.assertNotIn("11:00 МСК", schedule)

    def test_custom_fishing_time_moves_its_two_hour_window(self):
        self.assertIn("13:15–15:15 МСК", format_schedule({"fishing": "13:15"}))

    def test_reminder_messages_cover_all_three_events_and_windows(self):
        events = {event.event_id: event for event in DEFAULT_EVENTS}
        fishing_message = reminder_text(events["fishing"], "12:00")
        underworld_message = reminder_text(events["underworld"], "12:00")
        behemoth_message = reminder_text(events["behemoth"], "20:00")
        guild_war_message = reminder_text(events["guild_war"], "10:00")

        self.assertIn("Рыбалка", fishing_message)
        self.assertIn("12:00–14:00 МСК", fishing_message)
        self.assertIn("Нижний мир", underworld_message)
        self.assertIn("до следующего суточного сброса", underworld_message)
        self.assertIn("Бегемот", behemoth_message)
        self.assertIn("20:00–21:00 МСК", behemoth_message)
        self.assertIn("Твоё участие может привести ГИ к победе", guild_war_message)
        self.assertIn("очки зданий", guild_war_message)
        self.assertIn("три корзины наград", guild_war_message)


    def test_calendar_window_due_check_and_notice_preserve_forecast_status(self):
        item = {
            "item_key": "ranking-1",
            "title": "Рост таланта",
            "item_type": "ranking",
            "starts_at": "2026-12-20T12:00:00+03:00",
            "ends_at": "2026-12-21T22:00:00+03:00",
            "confidence": "forecast",
            "source_url": "https://t.me/dampirology/650",
        }
        now = datetime(2026, 12, 20, 12, 1, tzinfo=MOSCOW_TZ)
        self.assertEqual(
            calendar_notice_due_at(item["starts_at"], now),
            datetime(2026, 12, 20, 12, 0, tzinfo=MOSCOW_TZ),
        )
        self.assertIsNone(
            calendar_notice_due_at(
                item["starts_at"],
                datetime(2026, 12, 20, 12, 3, tzinfo=MOSCOW_TZ),
            )
        )
        notice = calendar_reminder_text(item, "start")
        self.assertIn("Рост таланта", notice)
        self.assertIn("прогноз игроков", notice)
        self.assertIn("https://t.me/dampirology/650", notice)
        self.assertIn("Начинается", notice)


    def test_in_game_screenshot_calendar_reminder_keeps_observation_provenance(self):
        item = {
            "item_key": "event-screenshot-1",
            "source_id": "in_game_ui_screenshot_2026-12-20",
            "title": "Ночной музей",
            "item_type": "event",
            "starts_at": "2026-12-19T07:00:00+03:00",
            "ends_at": "2026-12-21T22:00:00+03:00",
            "confidence": "community",
            "source_url": "",
        }
        notice = calendar_reminder_text(item, "end")
        self.assertIn("Ночной музей", notice)
        self.assertIn("наблюдение игрового интерфейса", notice)
        self.assertIn("Завершается", notice)

    def test_guild_war_only_triggers_on_saturday_at_1000(self):
        saturday = datetime(2026, 12, 19, 10, 1, tzinfo=MOSCOW_TZ)
        friday = datetime(2026, 12, 18, 10, 1, tzinfo=MOSCOW_TZ)
        sunday = datetime(2026, 12, 20, 10, 1, tzinfo=MOSCOW_TZ)
        due = event_due_at("10:00", saturday, weekday=5)
        self.assertEqual((due.hour, due.minute, due.weekday()), (10, 0, 5))
        self.assertIsNone(event_due_at("10:00", friday, weekday=5))
        self.assertIsNone(event_due_at("10:00", sunday, weekday=5))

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
