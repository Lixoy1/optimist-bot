import unittest
from datetime import datetime, timezone

from nocturne.community_feeds import (
    build_channel_post_candidate,
    classify_community_post,
    format_channel_candidate_body,
    is_game_relevant_post,
    resolve_community_channel,
)


class CommunityFeedTests(unittest.TestCase):
    def test_only_allowlisted_channels_are_resolved(self):
        self.assertEqual(resolve_community_channel("@academyvam").source_id, "academy_vampires")
        self.assertEqual(resolve_community_channel("DAMPiROLOGY").source_id, "dampirology")
        self.assertIsNone(resolve_community_channel("random_game_channel"))

    def test_game_relevance_filter_drops_unrelated_posts(self):
        self.assertTrue(is_game_relevant_post("Прогноз на завтрашние рейтинги"))
        self.assertFalse(is_game_relevant_post("Доброе утро, подписчики!"))

    def test_forecast_is_classified_separately_from_guides_and_official_updates(self):
        self.assertEqual(
            classify_community_post("Прогноз на завтрашние рейтинги", "ranking_forecast_channel"),
            "community_forecast",
        )
        self.assertEqual(
            classify_community_post("Гайд по прокачке Смотрителей", "community_channel"),
            "community_player_guide",
        )
        self.assertEqual(
            classify_community_post("Технические работы и обновление игры", "official_community"),
            "official_announcement",
        )

    def test_candidate_keeps_publication_provenance_and_redacts_long_identifiers(self):
        candidate = build_channel_post_candidate(
            username="academyvam",
            chat_id=-100123,
            message_id=77,
            text="Прогноз на завтрашние рейтинги. Игрок CID: 12345678901 копит Нектар.",
            published_at=datetime(2026, 12, 15, 11, 0, tzinfo=timezone.utc),
        )
        self.assertIsNotNone(candidate)
        self.assertEqual(candidate["source_id"], "academy_vampires")
        self.assertIn("https://t.me/academyvam/77", candidate["source_url"])
        self.assertEqual(candidate["category"], "community_forecast")
        self.assertNotIn("12345678901", candidate["text"])
        self.assertEqual(len(candidate["content_hash"]), 64)

    def test_non_game_post_is_not_staged(self):
        candidate = build_channel_post_candidate(
            username="dampirology",
            chat_id=-100123,
            message_id=78,
            text="Всем хорошего дня и отличного настроения!",
            published_at="2026-12-15T10:00:00+03:00",
        )
        self.assertIsNone(candidate)

    def test_edited_post_keeps_original_publish_date_and_separate_edit_date(self):
        published = datetime(2026, 12, 15, 11, 0, tzinfo=timezone.utc)
        edited = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc)
        candidate = build_channel_post_candidate(
            username="academyvam",
            chat_id=-100123,
            message_id=80,
            text="Прогноз на завтрашние рейтинги обновлён.",
            published_at=published,
            edited_at=edited,
            edited=True,
        )
        self.assertEqual(candidate["published_at"], published.isoformat())
        self.assertEqual(candidate["edited_at"], edited.isoformat())
        body = format_channel_candidate_body(candidate, "Прогноз был отредактирован.")
        self.assertIn(published.isoformat(), body)
        self.assertIn(edited.isoformat(), body)

    def test_candidate_body_is_a_short_paraphrase_and_does_not_promote_forecasts(self):
        candidate = build_channel_post_candidate(
            username="dampirology",
            chat_id=-100123,
            message_id=79,
            text="Прогноз на завтрашние рейтинги: рост Близости и траты Нектара.",
            published_at="2026-12-15T10:00:00+03:00",
        )
        body = format_channel_candidate_body(candidate, "Ожидается рейтинг роста Близости и расхода Нектара.")
        self.assertIn("Прогноз сообщества", body)
        self.assertIn("community-прогноз", body.lower())
        self.assertIn(candidate["source_url"], body)
        self.assertIn("не является подтверждением старта события", body)
        self.assertNotIn("Прогноз на завтрашние рейтинги: рост Близости", body)


if __name__ == "__main__":
    unittest.main()
