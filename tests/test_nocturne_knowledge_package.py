import json
import tempfile
import unittest
from pathlib import Path

from nocturne.core_v2 import apply_core_schema
from nocturne.core_v2.db import connect
from nocturne.core_v2.knowledge_package import import_knowledge_package, validate_knowledge_package


def write_json(root: Path, name: str, value):
    (root / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


class KnowledgePackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.package = self.root / "package"
        self.package.mkdir()
        self.conn = connect(":memory:")
        apply_core_schema(self.conn)
        self._write_package()

    def tearDown(self):
        self.conn.close()
        self.temp.cleanup()

    def _write_package(self):
        write_json(self.package, "manifest.json", {
            "snapshot_date": "2026-12-17", "sources": 1, "entities": 1,
            "facts": 2, "relations": 1
        })
        write_json(self.package, "sources.json", {"items": [{
            "source_id": "src_test", "type": "community_wiki", "name": "Test Wiki",
            "url": "https://example.invalid/wiki", "language": "en",
            "observed_at": "2026-12-17", "notes": "Synthetic test source."
        }]})
        write_json(self.package, "entities.json", {"items": [{
            "entity_id": "warden_test", "entity_type": "warden", "name": "Test Warden",
            "name_ru": "Тестовый смотритель", "source_ids": ["src_test"]
        }]})
        write_json(self.package, "facts.json", {"items": [
            {
                "fact_id": "fact_test_resolved", "subject_entity_id": "warden_test",
                "predicate": "test_value", "value": {"amount": 12, "unit": "items"},
                "status": "community", "confidence": 0.5,
                "source_ids": ["src_test"], "observed_at": "2026-12-17",
                "comment": "Synthetic fact."
            },
            {
                "fact_id": "fact_test_unresolved", "subject_entity_id": None,
                "predicate": "unknown_subject", "value": "quarantine me",
                "status": "community", "source_ids": ["src_test"]
            }
        ]})
        write_json(self.package, "relations.json", {"items": [{
            "relation_id": "rel_test_unresolved", "from_entity_id": "warden_test",
            "to_entity_id": "missing_entity", "type": "associated_with",
            "status": "community", "source_ids": ["src_test"],
            "from_resolution": {"status": "resolved"},
            "to_resolution": {"status": "unresolved"}
        }]})

    def test_full_curated_snapshot_imports_with_expected_quarantine(self):
        package = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "knowledge_base"
        manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
        entity_items = json.loads((package / "entities.json").read_text(encoding="utf-8"))["items"]
        fact_items = json.loads((package / "facts.json").read_text(encoding="utf-8"))["items"]
        self.assertEqual(len(entity_items), manifest["entities"])
        self.assertEqual(len(fact_items), manifest["facts"])
        entities_by_id = {item["entity_id"]: item for item in entity_items}
        # Canonical game terms have Russian display labels for user-facing replies.
        localized_names = {
            "metric_power": "Боевая мощь",
            "metric_dominance": "Господство",
            "metric_warden_dominance": "Господство Смотрителя",
            "metric_intimacy_dominance": "Вклад Близости в Господство",
            "attribute_strength": "Сила",
            "attribute_allure": "Харизма",
            "attribute_intellect": "Интеллект",
            "attribute_spirit": "Воля",
            "game_mode_exploration": "Исследование",
            "game_mode_fishing": "Рыбалка",
            "game_system_masquerade": "Маскарад",
            "game_system_arena": "Арена",
            "game_mode_catacombs": "Катакомбы",
            "game_mode_ghost_hunting": "Охота на призраков",
            "game_mode_web_of_shadows": "Паутина теней",
            "game_mode_cursed_ruins": "Проклятые руины",
            "game_mode_league": "Лига",
            "game_mode_banquet": "Банкет",
            "game_system_bloodtide": "Кровавый прилив",
            "game_system_the_castle": "Замок",
            "game_system_lover_s_lodge": "Ложа Любовников",
            "resource_blood": "Кровь",
            "resource_nectar": "Нектар",
            "resource_bats": "Летучие мыши",
            "resource_talent_exp": "Опыт талантов",
            "resource_guild_coins": "Гильдейские монеты",
            "resource_prestige": "Престиж",
        }
        for entity_id, expected_name_ru in localized_names.items():
            self.assertEqual(entities_by_id[entity_id].get("name_ru"), expected_name_ru)
        # Keep the canonical Treasury System entity singular: this caught an unused duplicate.
        self.assertEqual(
            sum(1 for item in entity_items if item.get("name") == "Treasury System"),
            1
        )

        dry_run = import_knowledge_package(self.conn, package, dry_run=True)
        self.assertTrue(dry_run["ok"], dry_run["errors"])
        self.assertEqual(dry_run["sources"], manifest["sources"])
        self.assertEqual(dry_run["entities"], manifest["entities"])
        self.assertEqual(dry_run["facts"], manifest["facts"])
        self.assertEqual(dry_run["relations"], manifest["relations"])
        # All 30 Codex facts now resolve to canonical subject entities and retain
        # their source/status metadata. Only genuinely unresolved rows belong in
        # candidate quarantine.
        codex_facts = [item for item in fact_items if "codex_import" in item.get("tags", [])]
        self.assertEqual(len(codex_facts), 43)
        self.assertTrue(all(item.get("subject_entity_id") in entities_by_id for item in codex_facts))
        self.assertEqual(dry_run["fact_candidates"], 0)
        # Four relations now have both endpoints linked to existing canonical entities;
        # the remaining four still require endpoint resolution.
        self.assertEqual(dry_run["relation_candidates"], 4)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0], 0)

        applied = import_knowledge_package(self.conn, package, dry_run=False)
        self.assertTrue(applied["applied"])
        expected_facts_imported = manifest["facts"] - dry_run["fact_candidates"]
        expected_relations_imported = manifest["relations"] - dry_run["relation_candidates"]
        self.assertEqual(applied["facts_imported"], expected_facts_imported)
        self.assertEqual(applied["relations_imported"], expected_relations_imported)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0],
            manifest["entities"]
        )
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0], expected_facts_imported)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM relations").fetchone()[0], expected_relations_imported)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM knowledge_candidates_v2 WHERE status='pending'"
        ).fetchone()[0], dry_run["fact_candidates"] + dry_run["relation_candidates"])


    def test_47_chapter_encyclopedia_is_searchable_with_editorial_provenance(self):
        package = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "knowledge_base"
        manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
        facts = json.loads((package / "facts.json").read_text(encoding="utf-8"))["items"]
        entities = json.loads((package / "entities.json").read_text(encoding="utf-8"))["items"]
        registry = json.loads((package / "source_registry.json").read_text(encoding="utf-8"))["items"]

        chapter_facts = [
            item for item in facts
            if item.get("fact_id", "").startswith("kb_nocturne_encyclopedia_chapter_")
        ]
        chapter_entities = [
            item for item in entities
            if item.get("entity_id", "").startswith("encyclopedia_chapter_")
        ]
        self.assertEqual(len(chapter_facts), 47)
        self.assertEqual(len(chapter_entities), 47)
        entity_ids = {item["entity_id"] for item in chapter_entities}
        self.assertTrue(all(item["subject_entity_id"] in entity_ids for item in chapter_facts))
        self.assertTrue(all(item["status"] == "community" for item in chapter_facts))
        self.assertTrue(all("src_nocturne_encyclopedia_2026_12_18" in item["source_ids"] for item in chapter_facts))
        self.assertTrue(all(item.get("value_ru") for item in chapter_facts))

        source = next(
            item for item in registry
            if item.get("source_id") == "src_nocturne_encyclopedia_2026_12_18"
        )
        facts_by_id = {item["fact_id"]: item for item in facts}
        self.assertEqual(facts_by_id["kb_1461c18c55fd"]["status"], "community")
        self.assertEqual(facts_by_id["kb_fb7f3cac61aa"]["status"], "community")
        self.assertEqual(facts_by_id["kb_71a9c2f01137"]["status"], "community")
        for fact_id in (
            "kb_6bcd23404c7c", "kb_7938599816e8", "kb_71a9c2f01151",
            "kb_71a9c2f01152", "kb_b2614cf126a3", "kb_cc4a87d14882",
            "kb_fb7f3cac61aa",
        ):
            self.assertTrue(facts_by_id[fact_id].get("value_ru"), fact_id)
            self.assertFalse(facts_by_id[fact_id]["value_ru"][0].isascii(), fact_id)
        self.assertIn("Боевая мощь", facts_by_id["kb_6bcd23404c7c"]["value_ru"])
        self.assertIn("Смотрителя", facts_by_id["kb_b2614cf126a3"]["value_ru"])
        self.assertEqual(source["source_status"], "community")
        self.assertFalse(source["live_game_verified"])
        self.assertFalse(source["sync_enabled"])
        self.assertEqual(manifest["encyclopedia"]["chapters"], 47)
        self.assertEqual(manifest["encyclopedia"]["indexed_volumes"], 6)
        self.assertEqual(manifest["facts"], len(facts))
        self.assertEqual(manifest["entities"], len(entities))

    def test_treasury_preview_and_sinistria_event_facts_keep_community_provenance(self):
        package = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "knowledge_base"
        facts = json.loads((package / "facts.json").read_text(encoding="utf-8"))["items"]
        entities = json.loads((package / "entities.json").read_text(encoding="utf-8"))["items"]
        sources = json.loads((package / "source_registry.json").read_text(encoding="utf-8"))["items"]
        package_sources = json.loads((package / "sources.json").read_text(encoding="utf-8"))["items"]
        by_id = {item["fact_id"]: item for item in facts}
        entity_ids = {item["entity_id"] for item in entities}
        treasury_ids = [key for key in by_id if key.startswith("kb_academy_20261215_")]
        sinistria_ids = [key for key in by_id if key.startswith("kb_academy_20261106_")]
        self.assertEqual(len(treasury_ids), 11)
        self.assertEqual(len(sinistria_ids), 11)
        for fact_id in treasury_ids + sinistria_ids:
            fact = by_id[fact_id]
            self.assertEqual(fact["status"], "community")
            self.assertIn("src_academy_vampires_tg", fact["source_ids"])
            self.assertIn(fact["subject_entity_id"], entity_ids)
            self.assertEqual(fact["translation_language"], "ru")
            self.assertEqual(fact["translation_status"], "editorial_adaptation_unverified")
        self.assertIn("15.12.2026", by_id[treasury_ids[0]]["comment"])
        self.assertIn("06.11.2026", by_id[sinistria_ids[0]]["comment"])
        official = by_id["rel_1052015_sinistria_timed_events"]
        self.assertEqual(official["status"], "official")
        self.assertEqual(official["game_version"], "1.052.015")
        academy = next(item for item in sources if (item.get("source_id") or item.get("id")) == "src_academy_vampires_tg")
        self.assertEqual(academy["source_status"], "community")
        self.assertFalse(academy["sync_enabled"])
        self.assertTrue(any(item["source_id"] == "src_academy_vampires_tg" for item in package_sources))

    def test_new_sinistria_event_relations_resolve_to_parent(self):
        package = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "knowledge_base"
        entities = json.loads((package / "entities.json").read_text(encoding="utf-8"))["items"]
        relations = json.loads((package / "relations.json").read_text(encoding="utf-8"))["items"]
        entity_ids = {item["entity_id"] for item in entities}
        by_id = {item["relation_id"]: item for item in relations}
        for relation_id in ("rel_academy_20261218_citadel_sinistria", "rel_academy_20261218_old_storage_sinistria"):
            relation = by_id[relation_id]
            self.assertEqual(relation["from_resolution"]["status"], "resolved")
            self.assertEqual(relation["to_resolution"]["status"], "resolved")
            self.assertIn(relation["from_entity_id"], entity_ids)
            self.assertEqual(relation["to_entity_id"], "event_sinistria")

    def test_official_release_history_facts_keep_version_and_source_provenance(self):
        package = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "knowledge_base"
        facts = json.loads((package / "facts.json").read_text(encoding="utf-8"))["items"]
        release_facts = [x for x in facts if x["fact_id"].startswith("rel_")]

        self.assertEqual(len(release_facts), 35)
        self.assertTrue(all(x["status"] == "official" for x in release_facts))
        self.assertTrue(all("src_appstore_release_1053006" in x["source_ids"] for x in release_facts))
        self.assertTrue(all(x.get("game_version") for x in release_facts))

        cross_server_arena = next(x for x in release_facts if x["fact_id"] == "rel_1047012_cross_server_arena")
        self.assertEqual(cross_server_arena["game_version"], "1.047.012")
        self.assertIn("Cross-server Arena", cross_server_arena["value"])

        sinistria_infirmary = next(x for x in release_facts if x["fact_id"] == "rel_1046010_infirmary_beacon_rally_troop_buffs")
        self.assertIn("Infirmary", sinistria_infirmary["value"])
        self.assertIn("spawn/muster", sinistria_infirmary["value"])

    def test_power_formula_is_retained_as_usable_community_estimate(self):
        package = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "knowledge_base"
        manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
        facts = json.loads((package / "facts.json").read_text(encoding="utf-8"))["items"]

        self.assertEqual(manifest["formulas_executable"], False)
        candidate = next(x for x in facts if x["fact_id"] == "kb_56c8ea30d73e")
        self.assertEqual(candidate["category"], "candidate_formula")
        self.assertEqual(candidate["status"], "community")
        self.assertIn("src_worldofgeek_resources_guide", candidate["source_ids"])
        self.assertIn("src_worldofgeek_best_warden_guide", candidate["source_ids"])
        self.assertIn("множителей талантов Силы", candidate["value_ru"])
        # The model is usable through its dedicated calculator; the global manifest
        # flag remains false because not every formula-like fact is executable code.

    def test_warden_potential_facts_preserve_historical_scope_and_conflicts(self):
        package = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "knowledge_base"
        facts = json.loads((package / "facts.json").read_text(encoding="utf-8"))["items"]
        by_id = {x["fact_id"]: x for x in facts}

        talent_stars = by_id["kb_71a9c2f01160"]
        self.assertEqual(talent_stars["status"], "community")
        self.assertIn("src_worldofgeek_best_warden_guide", talent_stars["source_ids"])
        self.assertIn("2024", talent_stars["comment"])

        caps = by_id["kb_71a9c2f01161"]
        self.assertEqual(caps["category"], "warden_profile")
        self.assertIn("historical", caps["comment"].casefold())

        two_star = by_id["kb_71a9c2f01164"]
        self.assertEqual(two_star["status"], "disputed")
        self.assertIn("src_gov_warden_guide", two_star["source_ids"])

    def test_historical_nightwings_source_is_registered_without_promoting_live_rules(self):
        package = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "knowledge_base"
        manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
        sources = json.loads((package / "sources.json").read_text(encoding="utf-8"))["items"]
        registry = json.loads((package / "source_registry.json").read_text(encoding="utf-8"))["items"]
        facts = json.loads((package / "facts.json").read_text(encoding="utf-8"))["items"]

        source_id = "src_worldofgeek_nightwings_race_guide"
        source = next(item for item in sources if item["source_id"] == source_id)
        canonical = next(item for item in registry if item["source_id"] == source_id)
        fact = next(
            item for item in facts
            if item["fact_id"] == "kb_nocturne_nightwings_s17_historical_details"
        )
        self.assertEqual(source["source_status"], "community")
        self.assertFalse(source["live_game_verified"])
        self.assertFalse(canonical["sync_enabled"])
        self.assertEqual(source["url"], "https://www.worldofgeekstuff.com/game-of-vampires-nightwings-race-guide/")
        self.assertEqual(canonical["url"], source["url"])
        self.assertEqual(fact["status"], "community")
        self.assertEqual(fact["source_ids"], [source_id])
        self.assertEqual(fact["subject_entity_id"], "event_nightwings_race")
        self.assertIn("historical", fact["comment"].casefold())
        self.assertEqual(manifest["sources"], len(sources))
        self.assertEqual(manifest["facts"], len(facts))

    def test_codex_local_sources_are_all_in_canonical_registry_and_not_auto_synced(self):
        package = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "knowledge_base"
        sources = json.loads((package / "sources.json").read_text(encoding="utf-8"))["items"]
        registry = json.loads((package / "source_registry.json").read_text(encoding="utf-8"))["items"]
        codex_sources = [
            item for item in sources
            if str(item.get("source_id", "")).startswith("src_nocturne_")
        ]
        registry_by_id = {item["source_id"]: item for item in registry}
        self.assertTrue(
            codex_sources,
            "Expected local Codex sources to be present in the knowledge package.",
        )
        for source in codex_sources:
            with self.subTest(source_id=source["source_id"]):
                self.assertIn(source["source_id"], registry_by_id)
                self.assertTrue(str(source.get("url") or "").startswith("repo:"))
                canonical = registry_by_id[source["source_id"]]
                self.assertEqual(canonical["url"], source["url"])
                self.assertFalse(canonical["sync_enabled"])

    def test_validation_reports_unresolved_records_for_quarantine(self):
        report = validate_knowledge_package(self.package)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["fact_candidates"], 1)
        self.assertEqual(report["relation_candidates"], 1)

    def test_dry_run_does_not_write_to_core(self):
        report = import_knowledge_package(self.conn, self.package, dry_run=True)
        self.assertTrue(report["ok"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0], 0)

    def test_apply_imports_resolved_records_and_quarantines_ambiguous(self):
        report = import_knowledge_package(self.conn, self.package, dry_run=False)
        self.assertTrue(report["applied"])
        self.assertEqual(report["facts_imported"], 1)
        self.assertEqual(report["relations_imported"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM relations").fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM knowledge_candidates_v2 WHERE status='pending'"
        ).fetchone()[0], 2)
        source = self.conn.execute(
            "SELECT url_status FROM sources WHERE source_id='src_test'"
        ).fetchone()
        self.assertEqual(source["url_status"], "unverified")

    def test_reimport_is_idempotent(self):
        import_knowledge_package(self.conn, self.package, dry_run=False)
        first_versions = self.conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
        import_knowledge_package(self.conn, self.package, dry_run=False)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0], first_versions)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM entities").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM relations").fetchone()[0], 0)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM knowledge_candidates_v2 WHERE status='pending'"
        ).fetchone()[0], 2)

class ExpandedResearchReconciliationTests(unittest.TestCase):
    def test_expanded_guides_and_atomic_facts_keep_source_status_and_provenance(self):
        package = Path(__file__).resolve().parents[1] / "nocturne" / "data" / "knowledge_base"
        manifest = json.loads((package / "manifest.json").read_text(encoding="utf-8"))
        sources = json.loads((package / "sources.json").read_text(encoding="utf-8"))["items"]
        registry = json.loads((package / "source_registry.json").read_text(encoding="utf-8"))["items"]
        entities = json.loads((package / "entities.json").read_text(encoding="utf-8"))["items"]
        facts = json.loads((package / "facts.json").read_text(encoding="utf-8"))["items"]
        source_ids = {item["source_id"] for item in sources}
        registry_ids = {item["source_id"] for item in registry}
        entity_ids = {item["entity_id"] for item in entities}

        expected_guides = (
            "ru_34_web_of_shadows_dispatch.md",
            "ru_35_workshop_retorts_and_bonds.md",
            "ru_36_arena_skill_formula_historical.md",
            "ru_37_explore_map_boss_recovery.md",
            "ru_38_ingame_ui_observations_2026-12-19.md",
            "ru_39_winter_solstice_2026_new_systems.md",
        )
        for filename in expected_guides:
            self.assertTrue((package.parents[1] / "guides" / "community" / filename).is_file())

        expected_fact_ids = {
            "kb_nocturne_web_shadows_dispatch_rule",
            "kb_nocturne_workshop_daily_retort_milestones",
            "kb_nocturne_workshop_retort_bond_groups",
            "kb_nocturne_workshop_bond_extra_reward",
            "kb_nocturne_workshop_bond_probability_by_level",
            "kb_nocturne_arena_historical_hp_formula_2024",
            "kb_nocturne_arena_historical_attack_formula_2024",
            "kb_nocturne_exploration_boss_recovery_tile_route_2025",
            "kb_nocturne_exploration_boss_hp_persistence_report_2025",
            "kb_nocturne_ui_talent_upgrade_methods_2026_12_19",
            "kb_nocturne_ui_talent_upgrade_preview_2026_12_19",
            "kb_nocturne_ui_mass_talent_item_use_vip_6_2026_12_19",
            "kb_nocturne_ui_offline_collection_cap_3_days_2026_12_19",
            "kb_nocturne_ui_treasury_intro_function_2026_12_19",
            "kb_nocturne_ui_treasury_location_2026_12_19",
            "kb_nocturne_airlords_island_count_announcement_2026_12_19",
            "kb_nocturne_airlords_magic_coal_per_flight_2026_12_19",
            "kb_nocturne_airlords_flight_rewards_2026_12_19",
            "kb_nocturne_airlords_guild_negotiations_2026_12_19",
        }
        added = {item["fact_id"]: item for item in facts if item.get("fact_id") in expected_fact_ids}
        self.assertEqual(set(added), expected_fact_ids)
        for fact in added.values():
            self.assertIn(fact["subject_entity_id"], entity_ids)
            self.assertTrue(fact.get("source_ids"))
            self.assertTrue(set(fact["source_ids"]).issubset(source_ids))

        for fact_id in (
            "kb_nocturne_arena_historical_hp_formula_2024",
            "kb_nocturne_arena_historical_attack_formula_2024",
            "kb_nocturne_exploration_boss_recovery_tile_route_2025",
            "kb_nocturne_exploration_boss_hp_persistence_report_2025",
        ):
            self.assertEqual(added[fact_id]["status"], "outdated")

        ui_facts = [item for key, item in added.items() if "_ui_" in key]
        self.assertTrue(all(item["status"] == "community" for item in ui_facts))
        self.assertTrue(all(item.get("game_version") == "CV 2000_1.053.006" for item in ui_facts))

        new_source_ids = {
            "src_worldofgeek_web_of_shadows",
            "src_worldofgeek_arena_formula",
            "src_youtube_map_boss_2025",
            "src_nocturne_memu_ui_observation_2026_12_19",
        }
        self.assertTrue(new_source_ids.issubset(source_ids))
        self.assertTrue(new_source_ids.issubset(registry_ids))
        for source in registry:
            if source.get("source_id") in new_source_ids:
                self.assertFalse(source["sync_enabled"])
                self.assertEqual(source["sync_policy"], "manual_review")

        self.assertEqual(manifest["facts"], len(facts))
        self.assertEqual(manifest["entities"], len(entities))
        self.assertEqual(manifest["sources"], len(sources))
        self.assertEqual(manifest["relations"], len(json.loads(
            (package / "relations.json").read_text(encoding="utf-8")
        )["items"]))


if __name__ == "__main__":
    unittest.main()
