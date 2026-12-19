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
            {"source_id": "wiki_power", "name": "Game Wiki — Power", "reliability": "community"},
        ]}, ensure_ascii=False), encoding="utf-8")
        (package / "entities.json").write_text(json.dumps({"items": [
            {
                "entity_id": "metric_power",
                "entity_type": "metric",
                "name": "Power",
                "name_ru": "Боевая мощь",
                "aliases": ["Warden Power", "Боевая мощь"],
                "source_status": "community",
            },
        ]}, ensure_ascii=False), encoding="utf-8")
        (package / "relations.json").write_text(json.dumps({"items": []}), encoding="utf-8")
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
            {
                "fact_id": "kb_power_definition",
                "subject": "metric:Power",
                "subject_entity_id": "metric_power",
                "predicate": "definition",
                "value": "Warden Power is a separate combat metric.",
                "value_ru": "Боевая мощь — отдельный боевой показатель Смотрителя.",
                "status": "community",
                "source_ids": ["wiki_power"],
                "observed_at": "2026-12-17",
                "category": "progress_metric",
            },
        ]}, ensure_ascii=False), encoding="utf-8")
        self.knowledge = GameKnowledge(self.data, self.assets, self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_entity_name_ru_is_attached_to_retrieved_wiki_fact(self):
        facts = self.knowledge.search_wiki_facts("Боевая мощь", limit=10)
        fact = next(item for item in facts if item["fact_id"] == "kb_power_definition")
        self.assertEqual(fact["subject"], "metric:Power")
        self.assertEqual(fact["subject_ru"], "Боевая мощь")
        self.assertEqual(fact["entity_name_en"], "Power")
        context = self.knowledge.format_wiki_context([fact])
        self.assertIn("Боевая мощь / definition", context)
        self.assertIn("Community/Fandom и подробные руководства игроков", context)
        offered = self.knowledge.wiki_facts_for_expert([fact])
        self.assertIn("Боевая мощь / definition", offered[0]["predicate"])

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


    def test_russian_adaptation_is_used_for_wiki_search_and_expert_evidence(self):
        repository_data = Path(__file__).resolve().parents[1] / "nocturne" / "data"
        knowledge = GameKnowledge(repository_data, self.assets, self.store)

        facts = knowledge.search_wiki_facts(
            "Объясни Господство профиля и его влияние на сбор ресурсов в Замке и Исследование.",
            limit=20,
        )
        by_id = {fact["fact_id"]: fact for fact in facts}
        self.assertIn("kb_ffa48fbb7737", by_id)
        self.assertIn("kb_c9a63b318a8b", by_id)

        context = knowledge.format_wiki_context(facts)
        self.assertIn("Господство профиля", context)
        self.assertIn("Летучих мышей", context)
        self.assertIn("original:", context)

        evidence = knowledge.wiki_facts_for_expert(facts)
        translated = next(item for item in evidence if item["fact_id"] == "wiki:kb_ffa48fbb7737")
        self.assertIn("Господство", translated["predicate"])
        self.assertIn("Господство", str(translated["value"]))

    def test_unified_retrieval_returns_guide_and_structured_wiki_facts(self):
        repository_data = Path(__file__).resolve().parents[1] / "nocturne" / "data"
        self.store.index_document(
            "Господство профиля и ресурсы",
            "# Господство профиля\\nГосподство связано с ресурсами Замка, атрибутами и Исследованием.",
            "community/ru-dominance.md",
            "guide",
        )
        knowledge = GameKnowledge(repository_data, self.assets, self.store)

        result = knowledge.retrieve_knowledge(
            "Объясни Господство профиля и влияние на ресурсы",
            guide_limit=5,
            fact_limit=20,
        )

        self.assertTrue(result["guides"])
        self.assertTrue(result["wiki_facts"])
        self.assertIn("Господство профиля", knowledge.format_guide_context(result["guides"]))
        self.assertIn("Господство профиля", knowledge.format_wiki_context(result["wiki_facts"]))

    def test_russian_guide_wins_a_relevance_tie_for_russian_query(self):
        common = (
            "Смотрители Warden таланты talent развитие development "
            "прокачка upgrade ресурсы resources специализация specialization. "
        )
        russian_body = common + ("Смотрители развитие таланты ресурсы специализация. " * 30)
        english_body = common + ("Wardens development talents resources specialization. " * 30)
        self.store.index_document(
            "Warden Strategy",
            russian_body,
            "community/ru-warden-strategy.md",
            "guide",
        )
        self.store.index_document(
            "Warden Strategy",
            english_body,
            "community/en-warden-strategy.md",
            "guide",
        )
        knowledge = GameKnowledge(self.data, self.assets, self.store)

        docs = knowledge.search_guides(
            "Как развивать Смотрителей и таланты?",
            limit=5,
        )

        self.assertGreaterEqual(len(docs), 2)
        self.assertEqual(docs[0]["source"], "community/ru-warden-strategy.md")
        self.assertEqual(docs[0]["language"], "ru")
        self.assertTrue(any(doc["language"] == "en" for doc in docs))

    def test_english_guide_remains_available_as_fallback_for_russian_query(self):
        body = (
            "Warden development and talent strategy. "
            + ("Wardens talents resources specialization progression upgrade. " * 30)
        )
        self.store.index_document(
            "Warden progression",
            body,
            "community/en-warden-progression.md",
            "guide",
        )
        knowledge = GameKnowledge(self.data, self.assets, self.store)

        docs = knowledge.search_guides("Как развивать Смотрителей?", limit=5)

        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0]["language"], "en")
        self.assertEqual(docs[0]["source"], "community/en-warden-progression.md")

    def test_community_guide_context_does_not_frame_player_guides_as_weak_sources(self):
        knowledge = self.make_knowledge()
        knowledge._sources = [{
            "id": "guide_source",
            "source_id": "guide_source",
            "title": "Experienced Player Guide",
            "url": "https://example.com/guide",
            "source_type": "community_guide",
            "trust": "medium",
            "notes": "Detailed strategy guide.",
        }]
        docs = [{
            "title": "Experienced Player Guide",
            "source": "external:guide_source",
            "category": "guide",
            "excerpt": "A practical strategy for the game.",
        }]
        context = knowledge.format_guide_context(docs)
        self.assertIn("полноценный практический источник", context)
        self.assertNotIn("не является официальной документацией разработчика", context)
        self.assertNotIn("Уровень доверия: medium", context)

    def test_russian_translation_citation_points_to_original_source(self):
        knowledge = self.knowledge
        knowledge._sources = [{
            "id": "guide_source",
            "source_id": "guide_source",
            "aliases": ["legacy_guide"],
            "title": "Original English Warden guide",
            "url": "https://example.com/warden-guide",
            "source_type": "community_guide",
            "trust": "medium",
        }]
        docs = [{
            "title": "RU translation · guide_source",
            "source": "translation:guide_source",
            "category": "guide_translation_ru",
            "excerpt": "Русская адаптация руководства по Смотрителям.",
        }]

        context = knowledge.format_guide_context(docs)
        citation = knowledge.format_guide_source_citations_html(docs)

        self.assertIn("машинная русская адаптация", context)
        self.assertIn("производная копия", context)
        self.assertIn("https://example.com/warden-guide", context)
        self.assertIn('href="https://example.com/warden-guide"', citation)
        self.assertIn("русская адаптация", citation)
        self.assertIn("community_guide", citation)

    def test_canonical_source_registry_preserves_old_ids_as_aliases(self):
        package = self.data / "knowledge_base"
        (package / "source_registry.json").write_text(json.dumps({
            "items": [{
                "id": "canonical_source",
                "source_id": "wiki_source",
                "aliases": ["legacy_source"],
                "name": "Unified Russian source",
                "title": "Unified Russian source",
                "url": "https://example.com/guide",
                "language": "ru",
                "source_type": "community_guide",
                "trust": "medium",
                "reliability": "medium",
            }]
        }, ensure_ascii=False), encoding="utf-8")
        knowledge = GameKnowledge(self.data, self.assets, self.store)

        self.assertIn("legacy_source", knowledge._wiki_sources)
        self.assertIn("wiki_source", knowledge._wiki_sources)
        self.assertIn("canonical_source", knowledge._wiki_sources)
        self.assertEqual(knowledge._wiki_sources["legacy_source"]["url"], "https://example.com/guide")
        self.assertEqual(len(knowledge._sources), 1)


if __name__ == "__main__":
    unittest.main()
