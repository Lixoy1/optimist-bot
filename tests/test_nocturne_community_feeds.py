import unittest
from datetime import datetime, timezone

from nocturne.community_feeds import (
    build_channel_post_candidate,
    build_community_broadcast_key,
    classify_community_post,
    extract_calendar_items,
    extract_ranking_forecasts,
    extract_relative_event_forecasts,
    fetch_public_telegram_posts,
    format_channel_candidate_body,
    initial_in_game_calendar_observations,
    is_recent_community_post,
    TelegramPublicPreviewParser,
    is_game_relevant_post,
    resolve_community_channel,
)


class CommunityFeedTests(unittest.TestCase):
    def test_only_allowlisted_channels_are_resolved(self):
        self.assertEqual(resolve_community_channel("@academyvam").source_id, "academy_vampires")
        self.assertEqual(resolve_community_channel("DAMPiROLOGY").source_id, "dampirology")
        self.assertIsNone(resolve_community_channel("random_game_channel"))


    def test_expanded_public_feed_registry_and_leaks_remain_unconfirmed(self):
        for username in (
            "draculachest",
            "gameofvampiresfan",
            "fangameofvampires",
            "gameofvampirestwilight",
        ):
            with self.subTest(username=username):
                self.assertIsNotNone(resolve_community_channel(username))
        leak = resolve_community_channel("draculachest")
        self.assertEqual(leak.source_type, "leak_community")
        self.assertEqual(
            classify_community_post("Новый Смотритель появится в будущем", leak.source_type),
            "community_leak",
        )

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


    def test_explicit_ranking_windows_are_extracted_as_forecasts(self):
        candidate = build_channel_post_candidate(
            username="dampirology",
            chat_id=-100123,
            message_id=650,
            text=(
                "БЫСТРЫЕ РЕЙТИНГИ\n"
                "Рост таланта\nМой рейтинг: 12\nДо завершения\n"
                "19/12/2026 00:00:00 – 21/12/2026 22:00:00\n"
                "Траты летучих мышей\nМой рейтинг: 20\nДо завершения\n"
                "19/12/2026 00:00:00 – 21/12/2026 22:00:00"
            ),
            published_at="2026-12-19T10:00:00+03:00",
        )

        items = extract_calendar_items(candidate)

        self.assertEqual(len(items), 2)
        self.assertEqual([item["title"] for item in items], [
            "Рост таланта", "Траты летучих мышей",
        ])
        self.assertEqual([item["item_type"] for item in items], ["ranking", "ranking"])
        self.assertEqual({item["confidence"] for item in items}, {"forecast"})
        self.assertEqual(items[0]["starts_at"], "2026-12-19T00:00:00+03:00")
        self.assertEqual(items[0]["ends_at"], "2026-12-21T22:00:00+03:00")
        self.assertIn("https://t.me/dampirology/650", items[0]["source_url"])

    def test_event_windows_from_official_channel_are_confirmed(self):
        candidate = build_channel_post_candidate(
            username="gov_announcements",
            chat_id=-100123,
            message_id=651,
            text="Ночной музей\n19.12.2026 07:00 – 21.12.2026 22:00",
            published_at="2026-12-19T06:00:00+03:00",
        )

        items = extract_calendar_items(candidate)

        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "Ночной музей")
        self.assertEqual(items[0]["item_type"], "event")
        self.assertEqual(items[0]["confidence"], "confirmed")

    def test_relative_forecasts_without_explicit_date_range_do_not_create_calendar_items(self):
        candidate = build_channel_post_candidate(
            username="dampirology",
            chat_id=-100123,
            message_id=652,
            text="Прогноз на завтра: рост талантов и траты летучих мышей.",
            published_at="2026-12-20T10:00:00+03:00",
        )
        self.assertEqual(extract_calendar_items(candidate), [])


    def test_public_telegram_preview_parser_extracts_multiple_posts_and_ignores_markup(self):
        html = """
        <div class="tgme_widget_message_wrap">
          <div class="tgme_widget_message js-widget_message" data-post="academyvam/100" data-posted="2026-12-20T15:00:00+00:00">
            <div class="tgme_widget_message_bubble">
              <div class="tgme_widget_message_text js-message_text">
                <b>Свежие рейтинги</b><br/>
                1️⃣ Рост таланта
                <img src="sticker.webp"/>
                2️⃣ Траты летучих мышей
              </div>
              <a class="tgme_widget_message_date"><time datetime="2026-12-20T15:00:00+00:00"></time></a>
            </div>
          </div>
          <div class="tgme_widget_message js-widget_message" data-post="academyvam/101" data-posted="2026-12-20T16:00:00+00:00">
            <div class="tgme_widget_message_text js-message_text">Ночной музей: 21.12.2026 07:00 – 23.12.2026 22:00</div>
          </div>
        </div>
        """
        parser = TelegramPublicPreviewParser()
        parser.feed(html)
        posts = parser.result()

        self.assertEqual([post["message_id"] for post in posts], [100, 101])
        self.assertIn("Рост таланта", posts[0]["text"])
        self.assertIn("Траты летучих мышей", posts[0]["text"])
        self.assertEqual(posts[0]["published_at"], "2026-12-20T15:00:00+00:00")
        self.assertEqual(posts[1]["source_url"], "https://t.me/academyvam/101")

    def test_forecast_parser_keeps_order_but_never_assigns_dates(self):
        candidate = build_channel_post_candidate(
            username="academyvam",
            chat_id=0,
            message_id=102,
            text=(
                "🔥 СВЕЖИЕ РЕЙТИНГИ\n"
                "1️⃣ Рост таланта + билет\n"
                "2️⃣ Траты летучих мышей\n"
                "3️⃣ Близость межсервер\n"
                "4️⃣ Ночной музей\n"
                "5️⃣ Желание бездны\n"
                "#прогнозы"
            ),
            published_at="2026-12-20T18:16:00+00:00",
        )
        forecasts = extract_ranking_forecasts(candidate)

        self.assertEqual(
            [item["title"] for item in forecasts],
            [
                "Рост таланта + билет",
                "Траты летучих мышей",
                "Близость межсервер",
                "Ночной музей",
                "Желание бездны",
            ],
        )
        self.assertEqual([item["position"] for item in forecasts], [1, 2, 3, 4, 5])
        self.assertFalse(any("starts_at" in item or "ends_at" in item for item in forecasts))


    def test_relative_event_announcement_uses_post_date_without_inventing_time(self):
        candidate = build_channel_post_candidate(
            username="academyvam",
            chat_id=0,
            message_id=103,
            text="❄️ ЗИМНЕЕ СОЛНЦЕСТОЯНИЕ ❄️ Стартует уже завтра с события «Властители Неба».",
            published_at="2026-12-20T18:16:00+03:00",
        )

        events = extract_relative_event_forecasts(candidate)

        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["title"], "Властители Неба")
        self.assertEqual(events[0]["expected_date"], "2026-12-21")
        self.assertEqual(events[0]["confidence"], "community")
        self.assertNotIn("starts_at", events[0])
        self.assertNotIn("ends_at", events[0])


    def test_relative_event_parser_extracts_multiple_quoted_events(self):
        candidate = build_channel_post_candidate(
            username="academyvam",
            chat_id=0,
            message_id=105,
            text=(
                "Завтра стартуют события «Властители Неба» и «Зимний бал»."
            ),
            published_at="2026-12-20T18:16:00+03:00",
        )
        events = extract_relative_event_forecasts(candidate)
        self.assertEqual(
            {item["title"] for item in events},
            {"Властители Неба", "Зимний бал"},
        )
        self.assertEqual({item["expected_date"] for item in events}, {"2026-12-21"})

    def test_official_relative_event_announcement_is_confirmed_but_date_only(self):
        candidate = build_channel_post_candidate(
            username="gov_announcements",
            chat_id=0,
            message_id=104,
            text="Событие «Властители Неба» начнётся завтра.",
            published_at="2026-12-20T18:16:00+03:00",
        )
        events = extract_relative_event_forecasts(candidate)
        self.assertEqual(events[0]["expected_date"], "2026-12-21")
        self.assertEqual(events[0]["confidence"], "confirmed")
        self.assertNotIn("starts_at", events[0])

    def test_game_calendar_is_seeded_from_the_four_visible_in_game_cards(self):
        items = initial_in_game_calendar_observations()
        self.assertEqual(
            [item["title"] for item in items],
            ["Рост таланта", "Траты летучих мышей", "Ночной музей", "Желание бездны"],
        )
        self.assertEqual([item["item_type"] for item in items], [
            "ranking", "ranking", "event", "event",
        ])
        self.assertEqual(
            [item["starts_at"] for item in items],
            [
                "2026-12-19T00:00:00+03:00",
                "2026-12-19T00:00:00+03:00",
                "2026-12-19T07:00:00+03:00",
                "2026-12-19T07:00:00+03:00",
            ],
        )
        self.assertTrue(all(item["ends_at"] == "2026-12-21T22:00:00+03:00" for item in items))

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




    def test_new_mechanic_and_feature_launch_posts_are_classified_as_updates(self):
        for text in (
            "Добавлена новая система фамильяров.",
            "Появился новый режим исследования.",
            "Открыт доступ к новой функции.",
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    classify_community_post(text, "community_channel"),
                    "community_game_update",
                )

    def test_only_recent_posts_are_eligible_for_group_broadcast(self):
        now = datetime.fromisoformat("2026-12-21T06:00:00+03:00")
        self.assertTrue(is_recent_community_post({
            "published_at": "2026-12-20T12:00:00+03:00",
        }, now=now))
        self.assertFalse(is_recent_community_post({
            "published_at": "2026-12-18T12:00:00+03:00",
        }, now=now))
        self.assertFalse(is_recent_community_post({
            "published_at": None,
        }, now=now))
        self.assertFalse(is_recent_community_post({
            "published_at": "not-a-date",
        }, now=now))

    def test_broadcast_key_deduplicates_same_event_across_different_sources(self):
        official = {
            "category": "official_announcement",
            "title": "Событие «Ночной музей»",
            "text": "Ночной музей стартует 21.12.2026 07:00 – 23.12.2026 22:00",
        }
        community = {
            "category": "community_game_update",
            "title": "Ночной музей",
            "text": "Ночной музей стартует 21.12.2026 07:00 – 23.12.2026 22:00",
        }
        window = [{
            "title": "Ночной музей",
            "starts_at": "2026-12-21T07:00:00+03:00",
            "ends_at": "2026-12-23T22:00:00+03:00",
        }]
        self.assertEqual(
            build_community_broadcast_key(official, calendar_items=window),
            build_community_broadcast_key(community, calendar_items=window),
        )

    def test_broadcast_key_keeps_distinct_game_updates_separate(self):
        first = {
            "category": "community_game_update",
            "title": "Новости игры",
            "text": "Добавлена новая система питомцев и их развитие.",
        }
        second = {
            "category": "community_game_update",
            "title": "Новости игры",
            "text": "Изменена система рыбалки и награды за улов.",
        }
        self.assertNotEqual(
            build_community_broadcast_key(first, summary="Обновление питомцев"),
            build_community_broadcast_key(second, summary="Изменения рыбалки"),
        )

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
