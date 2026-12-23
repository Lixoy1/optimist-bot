import unittest

from nocturne.community_feeds import (
    build_channel_post_candidate,
    classify_community_post,
    extract_absolute_event_forecasts,
)


class AbsoluteEventAnnouncementTests(unittest.TestCase):
    def test_dampirology_numeric_date_event_is_classified_and_extracted(self):
        candidate = build_channel_post_candidate(
            username="dampirology",
            chat_id=0,
            message_id=9001,
            text="Совсем скоро, 25.11.2026 стартует новое событие «Пир благодарности».",
            published_at="2026-11-19T12:00:00+03:00",
        )

        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["category"], "community_event_announcement")
        self.assertEqual(candidate["message_id"], 9001)
        events = extract_absolute_event_forecasts(candidate)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["title"], "Пир благодарности")
        self.assertEqual(events[0]["expected_date"], "2026-11-25")
        self.assertEqual(events[0]["confidence"], "community")
        self.assertNotIn("starts_at", events[0])
        self.assertNotIn("ends_at", events[0])

    def test_official_numeric_date_event_is_confirmed(self):
        candidate = build_channel_post_candidate(
            username="gov_announcements",
            chat_id=0,
            message_id=9002,
            text="25.12.2026 стартует новое событие «Зимний бал».",
            published_at="2026-12-20T12:00:00+03:00",
        )
        events = extract_absolute_event_forecasts(candidate)
        self.assertEqual(events[0]["expected_date"], "2026-12-25")
        self.assertEqual(events[0]["confidence"], "confirmed")
        self.assertEqual(candidate["category"], "official_announcement")

    def test_event_word_without_launch_or_start_signal_is_not_an_announcement(self):
        self.assertNotEqual(
            classify_community_post(
                "Обсуждаем событие «Пир благодарности»",
                "community_channel",
            ),
            "community_event_announcement",
        )

    def test_invalid_calendar_date_is_ignored(self):
        candidate = build_channel_post_candidate(
            username="dampirology",
            chat_id=0,
            message_id=9003,
            text="32.13.2026 стартует новое событие «Пир благодарности».",
            published_at="2026-12-20T12:00:00+03:00",
        )
        self.assertEqual(extract_absolute_event_forecasts(candidate), [])


if __name__ == "__main__":
    unittest.main()
