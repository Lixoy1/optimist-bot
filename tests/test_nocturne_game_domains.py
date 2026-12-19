import json
import tempfile
import unittest
from pathlib import Path

from nocturne.game_domains import (
    detect_game_domains,
    resolve_game_domains,
    document_matches_domain,
    extract_domain_sections,
    fact_matches_domain,
    latest_explicit_user_domain_context,
    format_game_domain_context,
)
from nocturne.knowledge import GameKnowledge
from nocturne.store import SQLiteStore


class GameDomainRoutingTests(unittest.TestCase):
    def test_explicit_guild_war_query_routes_to_rite_of_war(self):
        query = "Ну а команду Смотрителей на войну гильдий какую собрать?"
        self.assertEqual(detect_game_domains(query), ("rite_of_war",))

    def test_fishing_does_not_route_to_guild_war(self):
        self.assertEqual(
            detect_game_domains("Что даёт рыбалка в Dark Lake Temple?"),
            ("fishing",),
        )

    def test_bloodtide_is_separate_from_rite_of_war(self):
        self.assertEqual(
            detect_game_domains("Как бить босса в Bloodtide?"),
            ("bloodtide",),
        )

    def test_multiple_explicit_modes_are_preserved_for_comparison(self):
        self.assertEqual(
            detect_game_domains("Чем Война гильдий отличается от Арены?"),
            ("rite_of_war", "arena"),
        )

    def test_generic_team_or_power_words_do_not_guess_a_mode(self):
        self.assertEqual(
            detect_game_domains("Какую команду собрать и какой Power лучше?"),
            (),
        )

    def test_explicit_current_mode_overrides_other_mode_in_history(self):
        self.assertEqual(
            resolve_game_domains(
                "А какую команду на войну гильдий собрать?",
                "Что даёт рыбалка в Dark Lake Temple?",
            ),
            ("rite_of_war",),
        )

    def test_short_followup_can_inherit_mode_when_current_turn_is_ambiguous(self):
        self.assertEqual(
            resolve_game_domains(
                "А какую команду тогда поставить?",
                "Война гильдий Rite of War",
            ),
            ("rite_of_war",),
        )

    def test_rite_guide_does_not_match_arena_just_because_of_arena_trophies(self):
        body = (
            "# Rite of War Guide\n"
            "Rite of War is a guild map event.\n\n"
            "## Rewards\n"
            "Arena Trophy Parts can be claimed as a reward."
        )
        self.assertTrue(document_matches_domain("rite_of_war", title="Guild guide", body=body))
        self.assertFalse(document_matches_domain("arena", title="Guild guide", body=body))

    def test_fishing_document_is_not_eligible_for_rite_of_war(self):
        body = "# Рыбалка\nРыбалка использует шкалу поклёвки и улова."
        self.assertFalse(document_matches_domain("rite_of_war", title="Fishing", body=body))
        self.assertTrue(document_matches_domain("fishing", title="Fishing", body=body))

    def test_mixed_guide_is_scoped_to_the_active_mode_section(self):
        body = (
            "# Гильдейские режимы\n\n"
            "## Рыбалка\n"
            "Рыбалка использует шкалу поклёвки и улова.\n\n"
            "## Rite of War\n"
            "Команда Rite of War использует Dominance Смотрителей.\n\n"
            "## Арена\n"
            "Arena Skills усиливают бой."
        )
        scoped = extract_domain_sections(("rite_of_war",), body)
        self.assertIn("Команда Rite of War", scoped)
        self.assertNotIn("Рыбалка использует", scoped)
        self.assertNotIn("Arena Skills", scoped)

    def test_structured_facts_keep_mode_provenance(self):
        rite_fact = {
            "subject": "event:Rite of War",
            "subject_entity_id": "event_rite_of_war",
            "predicate": "team_stat",
            "value": "Warden Dominance determines team health",
        }
        fishing_fact = {
            "subject": "Dark Lake Temple Fishing",
            "subject_entity_id": "event_fishing",
            "predicate": "pulling_stat",
            "value": "Strength is used to pull the fish",
        }
        self.assertTrue(fact_matches_domain(rite_fact, "rite_of_war"))
        self.assertFalse(fact_matches_domain(fishing_fact, "rite_of_war"))
        self.assertTrue(fact_matches_domain(fishing_fact, "fishing"))

    def test_old_domain_outside_recent_history_is_not_inherited(self):
        history = [{"role": "user", "content": "Рыбалка в Dark Lake Temple"}]
        history.extend(
            {"role": "assistant", "content": f"Общий ответ {index}"}
            for index in range(8)
        )
        self.assertEqual(
            latest_explicit_user_domain_context(
                history, "А какую команду тогда поставить?", is_followup=True
            ),
            "",
        )

    def test_explicit_domain_id_overrides_keyword_coincidence(self):
        fact = {
            "domain_id": "fishing",
            "subject": "Rite of War",
            "predicate": "test",
            "value": "test",
        }
        self.assertFalse(fact_matches_domain(fact, "rite_of_war"))
        self.assertTrue(fact_matches_domain(fact, "fishing"))

    def test_rite_guardrail_separates_warden_teams_from_player_roles(self):
        context = format_game_domain_context("Команду Смотрителей на войну гильдий")
        self.assertIn("две команды по пять Смотрителей", context)
        self.assertIn("роли игроков гильдии", context)
        self.assertIn("Не подменяй Dominance параметром Power", context)

    def test_unmatched_mode_document_set_is_explicitly_called_out(self):
        context = format_game_domain_context(
            "Как собрать команду на Войну гильдий?",
            docs=[{
                "title": "Fishing guide",
                "source": "guide",
                "body": "# Fishing\nFishing rewards Dark Lake Coins.",
            }],
        )
        self.assertIn("не найдено режимно-релевантного руководства", context)


class GameKnowledgeDomainRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        data = self.root / "data"
        assets = self.root / "assets"
        data.mkdir()
        assets.mkdir()
        (data / "wardens.json").write_text("[]", encoding="utf-8")
        self.store = SQLiteStore(self.root / "test.sqlite3")
        self.knowledge = GameKnowledge(data, assets, self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_rite_query_excludes_fishing_arena_and_league_guides(self):
        self.store.index_document(
            "Rite of War tactics",
            "# Rite of War\n"
            "Set two teams of five Wardens. The team uses Warden Dominance. "
            "Guild roles are assigned to guild members by Guildmaster and Officers.",
            "community/rite-of-war.md",
            "guide",
        )
        self.store.index_document(
            "Fishing tactics",
            "# Рыбалка\n"
            "Fishing in Dark Lake Temple uses a timing minigame and fish pulling.",
            "community/fishing.md",
            "guide",
        )
        self.store.index_document(
            "Arena tactics",
            "# Arena\n"
            "Arena Skills and Arena Buffs influence PvP challenges.",
            "community/arena.md",
            "guide",
        )
        self.store.index_document(
            "Warden League",
            "# Лига Смотрителей\n"
            "The Warden League is an attribute contest for Wardens.",
            "community/league.md",
            "guide",
        )

        docs = self.knowledge.search_guides(
            "Команду Смотрителей на войну гильдий какую собрать?"
        )

        self.assertTrue(docs)
        self.assertEqual([item["title"] for item in docs], ["Rite of War tactics"])

    def test_current_mode_wins_over_fishing_in_combined_history_and_scopes_guide(self):
        mixed_body = (
            "# Гильдейские режимы\n\n"
            "## Рыбалка\n"
            "Рыбалка даёт Dark Lake Coins и использует мини-игру с поклёвкой.\n\n"
            "## Rite of War\n"
            "Для Войны гильдий готовятся две команды Смотрителей. "
            "Команда использует Dominance.\n\n"
            "## Arena\n"
            "Arena Skills and Arena Buffs affect PvP."
        )
        self.store.index_document(
            "Guild modes overview",
            mixed_body,
            "community/guild-modes.md",
            "guide",
        )
        combined_query = (
            "Что даёт рыбалка в Dark Lake Temple?\n"
            "А какую команду Смотрителей на войну гильдий собрать?"
        )
        docs = self.knowledge.search_guides(
            combined_query,
            domain_query="А какую команду Смотрителей на войну гильдий собрать?",
        )
        self.assertEqual([item["title"] for item in docs], ["Guild modes overview"])
        self.assertIn("две команды Смотрителей", docs[0]["excerpt"])
        self.assertNotIn("Dark Lake Coins", docs[0]["excerpt"])
        self.assertNotIn("Arena Skills", docs[0]["excerpt"])

    def test_ambiguous_followup_inherits_only_last_explicit_player_mode(self):
        mixed_body = (
            "# Гильдейские режимы\n\n"
            "## Рыбалка\n"
            "Рыбалка даёт Dark Lake Coins.\n\n"
            "## Rite of War\n"
            "Для Войны гильдий нужны две команды с Dominance.\n\n"
            "## Арена\n"
            "Arena Skills affect PvP."
        )
        self.store.index_document(
            "Guild modes overview",
            mixed_body,
            "community/guild-modes.md",
            "guide",
        )
        docs = self.knowledge.search_guides(
            "Что давала рыбалка? А какую команду тогда поставить?",
            domain_query="А какую команду тогда поставить?",
            contextual_domain_query="Война гильдий Rite of War",
        )
        self.assertEqual([item["title"] for item in docs], ["Guild modes overview"])
        self.assertIn("две команды", docs[0]["excerpt"])
        self.assertNotIn("Dark Lake Coins", docs[0]["excerpt"])
        self.assertNotIn("Arena Skills", docs[0]["excerpt"])

    def test_structured_wiki_search_obeys_current_mode_filter(self):
        self.knowledge._wiki_facts = [
            {
                "fact_id": "rite_fact",
                "domain_id": "rite_of_war",
                "subject": "Rite of War",
                "predicate": "team_stat",
                "value": "Warden Dominance determines team health",
                "status": "community",
                "source_ids": [],
                "category": "events",
            },
            {
                "fact_id": "fishing_collision",
                "domain_id": "fishing",
                "subject": "Rite of War",
                "predicate": "team_stat",
                "value": "Warden Dominance determines team health",
                "status": "community",
                "source_ids": [],
                "category": "events",
            },
        ]
        self.knowledge._wiki_sources = {}
        facts = self.knowledge.search_wiki_facts(
            "Rite of War Warden Dominance",
            domain_query="А какую команду на войну гильдий собрать?",
        )
        self.assertEqual([item["fact_id"] for item in facts], ["rite_fact"])

    def test_multi_mode_comparison_uses_neutral_intent(self):
        query = "Сравни Арену и Войну гильдий"
        self.assertEqual(
            self.knowledge._guide_intent(query, domain_query=query),
            "general",
        )

    def test_bloodtide_query_does_not_retrieve_rite_of_war_guide(self):
        self.store.index_document(
            "Rite of War tactics",
            "# Rite of War\nSet two teams of five Wardens. Warden Dominance determines team health.",
            "community/rite-of-war.md",
            "guide",
        )
        self.store.index_document(
            "Bloodtide tactics",
            "# Bloodtide\nA Warden makes one strike per day and the strike depends on Power.",
            "community/bloodtide.md",
            "guide",
        )

        docs = self.knowledge.search_guides("Какой Power нужен для удара в Bloodtide?")

        self.assertTrue(docs)
        self.assertEqual([item["title"] for item in docs], ["Bloodtide tactics"])


class SpecialistGameSystemRoutingTests(unittest.TestCase):
    def test_specialist_system_queries_are_routed_independently(self):
        cases = {
            "Проклятые руины: куда идти за сундуком?": "cursed_ruins",
            "Как лучше отправлять Смотрителей в Паутину теней?": "web_of_shadows",
            "Что поменяли в Синистрии и где теперь Journey?": "sinistria",
            "Как вывести фамильяра с нужной Узой?": "pet",
            "Как работает Сокровищница и наборы экспонатов?": "treasury",
            "Как пройти Гонку Ночных Крыльев?": "nightwings_race",
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                self.assertEqual(detect_game_domains(query), (expected,))

    def test_cursed_ruins_and_web_of_shadows_do_not_cross_match(self):
        ruins = (
            "# Проклятые руины\\n"
            "Открывай клетки за летучих мышей, ищи выход и сравнивай сундуки."
        )
        shadows = (
            "# Паутина теней\\n"
            "Отправляй Смотрителей на профильные задания по атрибутам."
        )
        self.assertTrue(document_matches_domain("cursed_ruins", title="Руины", body=ruins))
        self.assertFalse(document_matches_domain("web_of_shadows", title="Руины", body=ruins))
        self.assertTrue(document_matches_domain("web_of_shadows", title="Dispatch", body=shadows))
        self.assertFalse(document_matches_domain("cursed_ruins", title="Dispatch", body=shadows))

    def test_mixed_specialist_guide_is_scoped_to_the_requested_system(self):
        body = (
            "# Дополнительные режимы\\n\\n"
            "## Проклятые руины\\n"
            "Сравни стоимость клетки и ценность сундука.\\n\\n"
            "## Паутина теней\\n"
            "Подбирай Смотрителя по таланту нужного ресурса.\\n\\n"
            "## Синистрия\\n"
            "Открой Journey для рейтингов и наград."
        )
        scoped = extract_domain_sections(("web_of_shadows",), body)
        self.assertIn("Подбирай Смотрителя", scoped)
        self.assertNotIn("стоимость клетки", scoped)
        self.assertNotIn("Journey", scoped)

    def test_specialist_facts_match_canonical_entities(self):
        cases = (
            ({"subject_entity_id": "game_mode_cursed_ruins"}, "cursed_ruins"),
            ({"subject_entity_id": "game_mode_web_of_shadows"}, "web_of_shadows"),
            ({"subject_entity_id": "game_system_sinistria"}, "sinistria"),
            ({"subject_entity_id": "familiar_species_wyvern"}, "pet"),
            ({"subject_entity_id": "feature_treasury_system"}, "treasury"),
            ({"subject_entity_id": "event_nightwings_race"}, "nightwings_race"),
        )
        for fact, domain in cases:
            with self.subTest(fact=fact, domain=domain):
                self.assertTrue(fact_matches_domain(fact, domain))

    def test_specialist_guardrails_are_added_to_expert_context(self):
        context = format_game_domain_context("Расскажи про Сокровищницу")
        self.assertIn("Сокровищница / Музей", context)
        self.assertIn("Экспонаты", context)
        self.assertIn("точные бонусы", context)


if __name__ == "__main__":
    unittest.main()
