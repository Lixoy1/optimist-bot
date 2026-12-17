import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock

from nocturne.discovery import (
    DiscoveryHit,
    TavilyDiscovery,
    classify_source,
    sanitise_search_query,
    should_live_search,
)
from nocturne.store import SQLiteStore


class LiveSearchDecisionTests(unittest.TestCase):
    def test_current_rankings_trigger_live_search(self):
        self.assertTrue(
            should_live_search("Какие рейтинги идут сейчас?", has_local_knowledge=True)
        )

    def test_current_banquet_question_triggers_live_search(self):
        self.assertTrue(
            should_live_search("Какие банкеты идут сейчас?", has_local_knowledge=True)
        )

    def test_comparison_triggers_live_search_even_with_local_guides(self):
        self.assertTrue(
            should_live_search(
                "Кто сильнее Кармилла или Рудра?",
                has_game_entity=True,
                has_local_knowledge=True,
            )
        )

    def test_known_generic_mechanic_does_not_always_spend_search_credit(self):
        self.assertFalse(
            should_live_search(
                "Что такое смотрители?",
                has_game_entity=True,
                has_local_knowledge=True,
            )
        )

    def test_non_game_smalltalk_never_triggers_live_search(self):
        self.assertFalse(should_live_search("Как настроение?"))

    def test_search_query_does_not_send_account_identifiers_or_long_ids(self):
        cleaned = sanitise_search_query(
            "Сравни Кармиллу UID: 123456789 и Рудру, мой Character ID 987654321"
        )
        self.assertIn("Кармиллу", cleaned)
        self.assertIn("Рудру", cleaned)
        self.assertNotIn("123456789", cleaned)
        self.assertNotIn("987654321", cleaned)
        self.assertNotIn("UID", cleaned)


class SourceClassificationTests(unittest.TestCase):
    def test_source_types_are_conservative(self):
        self.assertEqual(
            classify_source("https://apps.apple.com/ru/app/example"),
            ("official_store", "high_for_release_metadata"),
        )
        self.assertEqual(
            classify_source("https://gameofvampires.com/en/reviews/"),
            ("third_party_editorial", "medium"),
        )
        self.assertEqual(
            classify_source("https://gameofvampirestwilightsun.fandom.com/wiki/Lovers"),
            ("community_wiki", "medium_low"),
        )
        self.assertEqual(
            classify_source("https://t.me/academyvam"),
            ("community_channel", "medium_low_for_player_reports"),
        )
        self.assertEqual(
            classify_source("https://example.org/a-guide"),
            ("unverified_web", "low_unverified"),
        )


class TavilyDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_key_disables_search_without_network_call(self):
        discovery = TavilyDiscovery(api_key="", enabled=True)
        discovery._post_search = AsyncMock()
        self.assertFalse(discovery.is_ready)
        self.assertEqual(await discovery.search("Кто сильнее Кармилла или Рудра?"), [])
        discovery._post_search.assert_not_awaited()

    async def test_search_filters_unsafe_urls_and_returns_source_metadata(self):
        discovery = TavilyDiscovery(api_key="test-key", max_results=5)
        calls = []

        async def fake_post(payload):
            calls.append(payload)
            return {
                "results": [
                    {
                        "title": "Warden Strategy",
                        "url": "https://gameofvampires.com/en/reviews/?utm_source=test",
                        "content": "Compare Wardens by their talents, roles and connected Lovers.",
                        "score": 0.91,
                        "published_date": "2026-12-10",
                    },
                    {
                        "title": "Unsafe HTTP result",
                        "url": "http://example.org/article",
                        "content": "This result must be skipped because it is not HTTPS.",
                        "score": 0.8,
                    },
                    {
                        "title": "Private IP result",
                        "url": "https://127.0.0.1/private",
                        "content": "This result must be skipped because it is a private address.",
                        "score": 0.8,
                    },
                ]
            }

        discovery._post_search = fake_post
        hits = await discovery.search("Кто сильнее Кармилла или Рудра?")

        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].source_type, "third_party_editorial")
        self.assertEqual(hits[0].trust, "medium")
        self.assertEqual(hits[0].published_date, "2026-12-10")
        self.assertEqual(hits[0].url, "https://gameofvampires.com/en/reviews/")
        self.assertIn('"Game of Vampires: Twilight Sun"', calls[0]["query"])
        self.assertEqual(calls[0]["topic"], "general")
        self.assertFalse(calls[0]["include_raw_content"])
        self.assertTrue(calls[0]["include_published_date"])
        self.assertNotIn("api_key", calls[0])

    async def test_current_ranking_query_uses_news_topic_and_week_window(self):
        discovery = TavilyDiscovery(api_key="test-key")
        calls = []

        async def fake_post(payload):
            calls.append(payload)
            return {"results": []}

        discovery._post_search = fake_post
        await discovery.search("Какие рейтинги идут сегодня?")

        self.assertEqual(calls[0]["topic"], "news")
        self.assertEqual(calls[0]["time_range"], "week")

    async def test_repeated_query_uses_cache(self):
        discovery = TavilyDiscovery(api_key="test-key", cache_seconds=900)
        calls = []

        async def fake_post(payload):
            calls.append(payload)
            return {
                "results": [{
                    "title": "Game guide",
                    "url": "https://example.org/guide",
                    "content": "A useful game guide extract about resources and character development.",
                    "score": 0.5,
                }]
            }

        discovery._post_search = fake_post
        first = await discovery.search("Как развивать Смотрителей?")
        second = await discovery.search("Как развивать Смотрителей?")

        self.assertEqual(len(first), 1)
        self.assertEqual(first, second)
        self.assertEqual(len(calls), 1)

    async def test_search_results_are_staged_for_review_not_auto_indexed(self):
        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "knowledge.sqlite3")
            hit = DiscoveryHit(
                title="Community Warden Notes",
                url="https://example.org/wardens",
                content=(
                    "A detailed community extract discussing Warden talents, "
                    "resource allocation, companion links and the current strategy. "
                    "It also compares progression costs and explains which bonuses "
                    "players usually verify before investing rare resources."
                ),
                score=0.77,
                published_date="2026-12-12",
                source_type="community_forum",
                trust="medium_low_for_player_reports",
                source_id="web_test_123",
            )

            staged = TavilyDiscovery.stage_results(store, [hit])
            staged_again = TavilyDiscovery.stage_results(store, [hit])

            self.assertEqual(len(staged), 1)
            self.assertEqual(staged_again, [])
            self.assertEqual(store.count_knowledge_candidates("pending"), 1)
            self.assertEqual(store.search_documents("Warden talents resource allocation"), [])
            candidate = store.get_knowledge_candidate(staged[0]["id"])
            self.assertEqual(candidate["status"], "pending")
            self.assertEqual(candidate["source_url"], hit.url)
            self.assertIn("Дата публикации: 2026-12-12", candidate["body"])
            store.close()

    async def test_context_labels_live_results_as_untrusted_external_evidence(self):
        hit = DiscoveryHit(
            title="A current ranking forecast",
            url="https://example.org/rankings",
            content="Players discuss a likely upcoming ranking event.",
            score=0.62,
            published_date="2026-12-14",
            source_type="community_forum",
            trust="medium_low_for_player_reports",
            source_id="web_example",
        )
        context = TavilyDiscovery.format_context([hit])
        self.assertIn("внешние выдержки", context)
        self.assertIn("не автоматически", context)
        self.assertIn("community_forum", context)
        self.assertIn("2026-12-14", context)
        self.assertIn("https://example.org/rankings", context)


if __name__ == "__main__":
    unittest.main()
