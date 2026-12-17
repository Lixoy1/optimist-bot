import json
import tempfile
import unittest
from pathlib import Path

from nocturne.knowledge import GameKnowledge
from nocturne.store import SQLiteStore


class WikiKnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.assets = self.root / "assets"
        package = self.data / "knowledge_base"
        package.mkdir(parents=True)
        self.assets.mkdir()
        self.store = SQLiteStore(self.root / "test.sqlite3")
        (package / "manifest.json").write_text(
            json.dumps({"snapshot_date": "2026-12-17"}), encoding="utf-8"
        )
        (package / "sources.json").write_text(json.dumps({"items": [
            {"source_id": "wiki_banquet", "name": "Game Wiki — Banquet", "reliability": "community"},
            {"source_id": "wiki_event", "name": "Game Wiki — Event", "reliability": "community"},
        ]}, ensure_ascii=False), encoding="utf-8")
        for filename in ("entities.json", "relations.json"):
            (package / filename).write_text(json.dumps({"items": []}), encoding="utf-8")
        (package / "facts.json").write_text(json.dumps({"items": [
            {
                "fact_id": "kb_banquet_unlock", "subject": "mode:Banquet",
                "predicate": "unlock_exploration_chapter", "value": 20,
                "status": "community", "source_ids": ["wiki_banquet"],
                "observed_at": "2026-12-17", "category": "mechanics",
                "comment": "Wiki says Banquet unlocks at Exploration Chapter 20.",
            },
            {
                "fact_id": "kb_banquet_store", "subject": "mode:Banquet Store",
                "predicate": "refresh_rules",
                "value": {"free_refreshes_daily": 3, "subsequent_refresh_cost": "Diamonds", "cooldown_hours": 3},
                "status": "community", "source_ids": ["wiki_banquet"],
                "observed_at": "2026-12-17", "category": "mechanics",
                "comment": "Three free daily refreshes, then Diamond refreshes with three-hour cooldown.",
            },
            {
                "fact_id": "kb_event_rank", "subject": "event:Nectar Consumption",
                "predicate": "ranked_metric", "value": "Nectar spent during a three-day local event",
                "status": "community", "source_ids": ["wiki_event"],
                "observed_at": "2026-12-17", "category": "rankings",
                "comment": "Current schedule is not established by this page.",
            },
            {
                "fact_id": "kb_rejected", "subject": "mode:Banquet",
                "predicate": "fake_rule", "value": "Banquet requires no unlock",
                "status": "rejected", "source_ids": ["wiki_banquet"],
                "observed_at": "2026-12-17", "category": "mechanics",
            },
        ]}, ensure_ascii=False), encoding="utf-8")
        self.knowledge = GameKnowledge(self.data, self.assets, self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_banquet_query_retrieves_wiki_mechanics_not_unrelated_events(self):
        facts = self.knowledge.search_wiki_facts(
            "Что известно о банкете и магазине банкета?", limit=10
        )
        ids = {fact["fact_id"] for fact in facts}
        self.assertIn("kb_banquet_unlock", ids)
        self.assertIn("kb_banquet_store", ids)
        self.assertNotIn("kb_event_rank", ids)
        self.assertNotIn("kb_rejected", ids)

    def test_ranking_query_retrieves_event_ranking_facts(self):
        facts = self.knowledge.search_wiki_facts(
            "Какие рейтинговые события есть?", limit=10
        )
        self.assertIn("kb_event_rank", {fact["fact_id"] for fact in facts})

    def test_formatted_context_distinguishes_wiki_reference_from_live_calendar(self):
        facts = self.knowledge.search_wiki_facts("банкет", limit=10)
        context = self.knowledge.format_wiki_context(facts)
        self.assertIn("ЛОКАЛЬНЫЙ WIKI-ИНДЕКС", context)
        self.assertIn("не live-календарь", context)
        self.assertIn("community", context)


    def test_repository_wiki_snapshot_answers_banquet_and_ranking_queries(self):
        repository_data = Path(__file__).resolve().parents[1] / "nocturne" / "data"
        knowledge = GameKnowledge(repository_data, self.assets, self.store)

        banquet = knowledge.search_wiki_facts("Что известно о банкете?", limit=16)
        banquet_ids = {fact["fact_id"] for fact in banquet}
        self.assertIn("kb_5ac4e74ddab7", banquet_ids)
        self.assertIn("kb_478b770b777e", banquet_ids)
        self.assertIn("Banquet Store", knowledge.format_wiki_context(banquet))

        rankings = knowledge.search_wiki_facts("Какие рейтинговые события есть?", limit=16)
        ranking_subjects = {fact.get("subject") for fact in rankings}
        self.assertIn("event:Nectar Consumption", ranking_subjects)
        self.assertIn("feature:Rankings", ranking_subjects)

    def test_repository_snapshot_retrieves_dominance_from_russian_query(self):
        repository_data = Path(__file__).resolve().parents[1] / "nocturne" / "data"
        knowledge = GameKnowledge(repository_data, self.assets, self.store)

        facts = knowledge.search_wiki_facts(
            "Объясни систему господства: сила, влияние, ресурсы и их применение.",
            limit=20,
        )
        subjects = {fact.get("subject") for fact in facts}
        predicates = {fact.get("predicate") for fact in facts}
        self.assertTrue({"dominance", "metric:Dominance"} & subjects)
        self.assertTrue({"effects_qualitative", "effects"} & predicates)

    def test_repository_snapshot_retrieves_practical_warden_strategy(self):
        repository_data = Path(__file__).resolve().parents[1] / "nocturne" / "data"
        knowledge = GameKnowledge(repository_data, self.assets, self.store)

        facts = knowledge.search_wiki_facts(
            "Как лучше качать Смотрителей и кого выбрать в основу?",
            limit=20,
        )
        ids = {fact["fact_id"] for fact in facts}
        self.assertIn("kb_gd_warden_focus", ids)
        self.assertIn("kb_gd_warden_selection", ids)
        selected = next(item for item in facts if item["fact_id"] == "kb_gd_warden_focus")
        self.assertEqual(selected["status"], "community")
        self.assertEqual(selected["category"], "strategy")
        context = knowledge.format_wiki_context(facts)
        self.assertIn("практические подходы игроков", context)

    def test_resource_chain_query_retrieves_strategy_synthesis(self):
        repository_data = Path(__file__).resolve().parents[1] / "nocturne" / "data"
        knowledge = GameKnowledge(repository_data, self.assets, self.store)

        facts = knowledge.search_wiki_facts(
            "Как связаны Интеллект, Воля, Нектар и Летучие мыши?",
            limit=20,
        )
        self.assertIn("kb_gd_resource_chain", {fact["fact_id"] for fact in facts})

    def test_expert_evidence_keeps_each_wiki_fact_separate(self):
        facts = self.knowledge.search_wiki_facts("банкет", limit=10)
        offered = self.knowledge.wiki_facts_for_expert(facts)
        self.assertTrue(any(item["fact_id"] == "wiki:kb_banquet_unlock" for item in offered))
        self.assertFalse(any(item["fact_id"] == "wiki:kb_rejected" for item in offered))
        item = next(item for item in offered if item["fact_id"] == "wiki:kb_banquet_unlock")
        self.assertEqual(item["status"], "community")
        self.assertEqual(item["value"], 20)


if __name__ == "__main__":
    unittest.main()
