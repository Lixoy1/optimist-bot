"""Regression tests for real-player NOCTURNE retrieval and answer grounding.

The suite uses the same four local guide roots as application startup. It does not
call an LLM, modify production code, migrate the database, or access the VPS.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nocturne.expert.runtime import build_expert_natural_language_context
from nocturne.knowledge import GameKnowledge
from nocturne.store import SQLiteStore


class PlayerAnswerQualityRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp = tempfile.TemporaryDirectory()
        cls.repo_root = Path(__file__).resolve().parents[1]
        cls.data_dir = cls.repo_root / "nocturne" / "data"
        cls.assets_dir = Path(cls.temp.name) / "assets"
        cls.assets_dir.mkdir(parents=True, exist_ok=True)
        cls.store = SQLiteStore(Path(cls.temp.name) / "player-answer-quality.sqlite3")
        cls.knowledge = GameKnowledge(cls.data_dir, cls.assets_dir, cls.store)

        # Mirror the four existing startup ingestion roots and keep each namespace
        # isolated, exactly as NocturneApplication does in production.
        roots = (
            (cls.data_dir / "guides", "user_guides"),
            (cls.repo_root / "nocturne" / "guides", "bundled_guides"),
            (cls.data_dir / "knowledge_base", "wiki_synthesis"),
            (cls.repo_root / "knowledge", "research_corpus"),
        )
        cls.ingested = {}
        for path, namespace in roots:
            cls.ingested[namespace] = cls.knowledge.ingest_guides(
                path, source_namespace=namespace
            )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.store.close()
        cls.temp.cleanup()

    def retrieve(
        self,
        query: str,
        *,
        domain_query: str | None = None,
        contextual_domain_query: str | None = None,
    ) -> dict[str, list[dict]]:
        return self.knowledge.retrieve_knowledge(
            query,
            guide_limit=7,
            fact_limit=20,
            domain_query=domain_query if domain_query is not None else query,
            contextual_domain_query=contextual_domain_query,
        )

    @staticmethod
    def matching_doc(docs: list[dict], *source_suffixes: str) -> dict | None:
        return next(
            (
                doc
                for doc in docs
                if any(
                    str(doc.get("source") or "").endswith(suffix)
                    for suffix in source_suffixes
                )
            ),
            None,
        )

    def assert_retrieved_excerpt(
        self,
        docs: list[dict],
        source_suffixes: tuple[str, ...],
        required_phrases: tuple[str, ...],
    ) -> dict:
        doc = self.matching_doc(docs, *source_suffixes)
        self.assertIsNotNone(
            doc,
            "Expected a directly relevant guide in the top retrieval results; "
            f"got {[item.get('source') for item in docs]}",
        )
        excerpt = str(doc.get("excerpt") or doc.get("body") or "").casefold()
        for phrase in required_phrases:
            with self.subTest(source=doc.get("source"), phrase=phrase):
                self.assertIn(phrase.casefold(), excerpt)
        return doc

    def test_application_guide_roots_are_all_indexed_without_namespace_collisions(self):
        for namespace in ("user_guides", "bundled_guides", "wiki_synthesis", "research_corpus"):
            with self.subTest(namespace=namespace):
                self.assertGreater(
                    self.ingested[namespace],
                    0,
                    f"application startup guide root was not indexed: {namespace}",
                )

        rows = self.store.connection.execute(
            "SELECT source FROM knowledge_documents WHERE category='guide'"
        ).fetchall()
        sources = [str(row["source"]) for row in rows]
        self.assertEqual(len(sources), len(set(sources)))
        for namespace in ("user_guides:", "bundled_guides:", "wiki_synthesis:", "research_corpus:"):
            self.assertTrue(any(source.startswith(namespace) for source in sources))

    def test_fishing_question_retrieves_the_chat_chest_without_arena_materials(self):
        query = "Какой дополнительный сундук появляется в чате во время Рыбалки?"
        result = self.retrieve(query)
        self.assert_retrieved_excerpt(
            result["guides"],
            ("community/ru_45_fishing_chat_chests.md", "community/ru_24_fishing_rewards_and_tactics.md"),
            ("сундук", "дополнительный бонусный сундук"),
        )
        unrelated = [
            item.get("source")
            for item in result["guides"]
            if "ru_25_arena_and_attack_strategy" in str(item.get("source") or "")
            or "ru_46_arena_attack_rosters" in str(item.get("source") or "")
        ]
        self.assertEqual(unrelated, [])

    def test_fishing_currency_question_retrieves_dark_lake_coins_shop_guidance(self):
        query = "Куда тратить Dark Lake Coins после Рыбалки и что купить в магазине Тёмного озера?"
        result = self.retrieve(query)
        self.assert_retrieved_excerpt(
            result["guides"],
            ("community/ru_45_fishing_chat_chests.md", "community/ru_24_fishing_rewards_and_tactics.md"),
            ("Dark Lake Coins", "магазине", "Книги навыков"),
        )

    def test_arena_question_retrieves_arena_factors_not_guild_war_roles(self):
        query = "Как подготовить атакующего Смотрителя на Арену и какие навыки и баффы проверить?"
        result = self.retrieve(query)
        self.assert_retrieved_excerpt(
            result["guides"],
            (
                "community/ru_46_arena_attack_rosters.md",
                "community/ru_25_arena_and_attack_strategy.md",
            ),
            ("Arena",),
        )
        # A multi-mode guide may remain eligible by document identity. What must
        # never leak into the Arena answer is the separate Rite of War team/role
        # mechanics; assert against the selected excerpts actually passed onward.
        excerpts = [
            str(item.get("excerpt") or "").casefold()
            for item in result["guides"]
        ]
        forbidden_rite_mechanics = (
            "две команды по пять",
            "запас hp команды",
            "dominator",
            "sentinel",
            "striker",
            "reaper",
        )
        for excerpt in excerpts:
            for phrase in forbidden_rite_mechanics:
                self.assertNotIn(phrase, excerpt)

    def test_rite_of_war_question_uses_dominance_and_separates_player_roles_from_wardens(self):
        query = (
            "Как собрать две команды Смотрителей для Войны гильдий и чем "
            "Dominance отличается от Power?"
        )
        result = self.retrieve(query)
        self.assert_retrieved_excerpt(
            result["guides"],
            (
                "community/rite_of_war_team_building_and_roles_ru.md",
                "community/ru_16_guild_modes_league_bloodtide_and_rite_of_war.md",
            ),
            ("Dominance", "пять"),
        )

    def test_web_of_shadows_question_retrieves_attribute_matched_dispatch_advice(self):
        query = "Кого отправлять в Паутину теней на задание по Интеллекту?"
        result = self.retrieve(query)
        self.assert_retrieved_excerpt(
            result["guides"],
            (
                "community/ru_34_web_of_shadows_dispatch.md",
                "community/web-of-shadows-warden-dispatch.md",
            ),
            ("Интеллект",),
        )

    def test_cursed_ruins_question_uses_its_own_route_and_bat_budget_material(self):
        query = "Какой маршрут выбрать в Проклятых Руинах и сколько летучих мышей оставить в запасе?"
        result = self.retrieve(query)
        self.assert_retrieved_excerpt(
            result["guides"],
            ("community/cursed-ruins-bat-budget-and-route.md",),
            ("летуч", "сундук"),
        )
        sources = [str(item.get("source") or "") for item in result["guides"]]
        self.assertFalse(any("ru_37_explore_map_boss_recovery" in source for source in sources))

    def test_treasury_artifact_question_retrieves_exact_community_action_and_bonus(self):
        query = "Как получить Кулак ярости в Сокровищнице и какой бонус он даёт?"
        result = self.retrieve(query)
        doc = self.assert_retrieved_excerpt(
            result["guides"],
            ("vampire_new_moon/artifacts_treasure_vault_community.md",),
            ("Посещать Маскарад", "Сила от книг"),
        )

        # Verify that the useful excerpt survives both production context renderers
        # and reaches the natural-language expert evidence block.
        formatted = self.knowledge.format_guide_context([doc])
        self.assertIn("Посещать Маскарад", formatted)
        self.assertIn("Сила от книг", formatted)
        evidence = [{
            "fact_id": "guide:1",
            "status": "community",
            "predicate": f"relevant_guide_excerpt:{doc.get('title', 1)}",
            "value": str(doc.get("excerpt") or doc.get("body") or ""),
        }]
        expert_context = build_expert_natural_language_context(offered_facts=evidence)
        self.assertIn("Посещать Маскарад", expert_context)
        self.assertIn("Сила от книг", expert_context)
        self.assertIn("community", expert_context)

    def test_ambiguous_followup_inherits_fishing_context_but_not_an_unrelated_mode(self):
        query = "А какой сундук там можно получить?"
        result = self.retrieve(
            query,
            domain_query=query,
            contextual_domain_query="Рыбалка в Dark Lake Temple",
        )
        self.assert_retrieved_excerpt(
            result["guides"],
            ("community/ru_45_fishing_chat_chests.md", "community/ru_24_fishing_rewards_and_tactics.md"),
            ("сундук",),
        )
        sources = [str(item.get("source") or "") for item in result["guides"]]
        self.assertFalse(any("ru_25_arena_and_attack_strategy" in source for source in sources))
        self.assertFalse(any("cursed-ruins-bat-budget-and-route" in source for source in sources))


if __name__ == "__main__":
    unittest.main()
