import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from nocturne.core_v2 import CoreKnowledgeAdapter, apply_core_schema, import_local_catalog
from nocturne.core_v2.db import connect
from nocturne.core_v2.fact_store import (
    add_evidence_snapshot, add_relation, get_latest_facts, get_latest_relations,
    knowledge_stats, register_entity, register_source, upsert_fact,
)


def write_json(root: Path, name: str, value):
    (root / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


class NocturneCoreV2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.database = self.root / "nocturne.sqlite3"
        self.conn = connect(self.database)

    def tearDown(self):
        self.conn.close()
        self.temp.cleanup()

    def _catalogue(self):
        data = self.root / "data"
        data.mkdir(exist_ok=True)
        write_json(data, "catalogue_manifest.json", {
            "schema_version": 1,
            "game": "Vampire Dominion / Наследие Вампиров: Новолуние",
            "data_source": {
                "repository": "https://github.com/Lixoy1/Vampire-Dominion-Calculator",
                "ref": "d125061b0ece7019dd95c5e0371cb007703d5ce3",
                "imported_on": "2026-12-15",
                "note": "Static archive, not a live game API."
            },
            "records": {"wardens":1,"lovers":1,"items":1}
        })
        write_json(data, "wardens.json", [{
            "id":10010,"name":"LORENZO","attributes":["intellect"],"lover_id":20010,
            "icon_path":"wardens/10010.webp",
            "talents":[{"id":120000,"name":"TALENT_120000","attribute":"strength","stars":2,
                        "script_item_id":4151,"scroll_item_id":4176}],
            "auras":[],
            "skins":[{"id":10013101,"name":"LORENZO_SKIN_1","icon_path":"skins/10013101.webp"}]
        }])
        write_json(data, "lovers.json", [{
            "id":20010,"name":"MICHAEL","attributes":["intellect"],"warden_id":10010,
            "icon_path_male":"lovers/20010.male.webp","icon_path_female":"lovers/20010.female.webp",
            "scarlet_bonds":[{"id":101,"name":"BOND_101","attribute":"strength"}],
            "presences":[{"id":501,"name":"PRESENCE_501","level_curve":1}],
            "skins":[{"id":20013101,"name":"MICHAEL_SKIN_1","icon_path":"skins/20013101.webp"}]
        }])
        write_json(data, "items.json", [{
            "id":4151,"name":"TALENT_ATTRIBUTE_STRENGTH","category":"talent",
            "icon_path":"items/4151.webp"
        }])
        write_json(data, "conclave_levels.json", [{"id":1,"attribute_bonus":50,"book_percent":"1.00","cost":5307}])
        write_json(data, "courtyard_levels.json", [{"id":1,"attributes_count":1,"strength_bonus":500,"cost":10}])
        write_json(data, "lover_presence_levels.json", [{
            "id":10000,"curve":1,"lvl":0,"strength_percent":"0.00","allure_percent":"0.00",
            "intellect_percent":"0.00","spirit_percent":"0.00","cost":50
        }])
        write_json(data, "warden_promotes.json", [{"id":1,"name":"NEOPHYTE","min_warden_lvl":1,"max_warden_lvl":100}])
        write_json(data, "names_ru.json", {
            "warden":{"LORENZO":"Лоренцо"},"lover":{"MICHAEL":"Майкл"},
            "item":{"TALENT_ATTRIBUTE_STRENGTH":"Рукопись Силы"}
        })
        write_json(data, "names_en.json", {
            "warden":{"LORENZO":"Lorenzo"},"lover":{"MICHAEL":"Michael"},
            "item":{"TALENT_ATTRIBUTE_STRENGTH":"Strength Manuscript"}
        })
        return data

    def test_migration_preserves_legacy_candidate_queue_and_fts(self):
        self.conn.execute(
            "CREATE TABLE knowledge_candidates(id INTEGER PRIMARY KEY,title TEXT,status TEXT)"
        )
        self.conn.execute(
            "INSERT INTO knowledge_candidates VALUES(1,'Legacy review item','pending')"
        )
        self.conn.execute("CREATE VIRTUAL TABLE knowledge_fts USING fts5(title,body)")
        self.conn.execute("INSERT INTO knowledge_fts VALUES('legacy','existing guide')")
        self.conn.commit()

        backup = self.root / "pre-core-v2.bak"
        result = apply_core_schema(self.conn, backup_path=backup)
        self.assertTrue(result.applied)
        self.assertTrue(backup.is_file())
        backup_conn = sqlite3.connect(backup)
        self.assertEqual(
            backup_conn.execute("SELECT title,status FROM knowledge_candidates").fetchone(),
            ("Legacy review item","pending"),
        )
        backup_conn.close()
        self.assertEqual(
            tuple(self.conn.execute("SELECT title,status FROM knowledge_candidates WHERE id=1").fetchone()),
            ("Legacy review item","pending"),
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM knowledge_fts").fetchone()[0],1
        )
        tables = {r[0] for r in self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        self.assertIn("knowledge_candidates_v2",tables)
        self.assertEqual(self.conn.execute("PRAGMA foreign_keys").fetchone()[0],1)

    def test_schema_migration_is_idempotent(self):
        first = apply_core_schema(self.conn)
        second = apply_core_schema(self.conn)
        self.assertTrue(first.applied)
        self.assertFalse(second.applied)
        self.assertEqual(first.schema_sha256,second.schema_sha256)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM nocturne_core_schema_migrations").fetchone()[0],2
        )

    def test_latest_fact_and_relation_reads_include_evidence_provenance(self):
        apply_core_schema(self.conn)
        register_source(self.conn, {
            "source_id": "src_evidence_test",
            "source_type": "official",
            "title": "Official test page",
            "url": "https://example.com/game",
            "url_status": "verified_opened",
            "access_status": "public",
            "metadata": {"test": True},
        })
        register_entity(self.conn, "entity_evidence_a", "item", "Test item A")
        register_entity(self.conn, "entity_evidence_b", "item", "Test item B")
        add_evidence_snapshot(self.conn, {
            "evidence_id": "ev_evidence_test",
            "source_id": "src_evidence_test",
            "source_url": "https://example.com/game",
            "page_title": "Official test page",
            "captured_at": "2026-12-17T00:00:00Z",
            "evidence_kind": "official_page",
            "review_status": "reviewed",
            "locator": {"section": "mechanics"},
        })
        upsert_fact(self.conn, {
            "fact_id": "fact_evidence_test",
            "subject_id": "entity_evidence_a",
            "predicate": "test_rule",
            "value": {"amount": 42},
            "status": "official",
            "claim_confidence": 0.95,
            "primary_source_id": "src_evidence_test",
            "evidence": [{"evidence_id": "ev_evidence_test", "stance": "supports"}],
        })
        add_relation(
            self.conn,
            relation_id="relation_evidence_test",
            from_entity_id="entity_evidence_a",
            to_entity_id="entity_evidence_b",
            relation_type="related_to",
            status="confirmed",
            source_id="src_evidence_test",
            evidence_ids=["ev_evidence_test"],
        )

        facts = get_latest_facts(self.conn, "entity_evidence_a", include_evidence=True)
        relations = get_latest_relations(
            self.conn, "entity_evidence_a", include_evidence=True
        )
        self.assertEqual(facts[0]["evidence"][0]["review_status"], "reviewed")
        self.assertEqual(facts[0]["evidence"][0]["source_title"], "Official test page")
        self.assertEqual(relations[0]["evidence"][0]["stance"], "supports")
        self.assertEqual(relations[0]["evidence"][0]["review_status"], "reviewed")

    def test_local_catalogue_import_is_archive_only_and_idempotent(self):
        apply_core_schema(self.conn)
        data = self._catalogue()
        first = import_local_catalog(self.conn,data)
        first_stats = knowledge_stats(self.conn)
        second = import_local_catalog(self.conn,data)
        second_stats = knowledge_stats(self.conn)
        self.assertEqual(first["status"],"archive_record_only_not_live_game_confirmation")
        self.assertEqual(first_stats,second_stats)
        self.assertGreaterEqual(first_stats["entities"],10)
        self.assertGreater(first_stats["latest_facts"],0)
        self.assertGreater(first_stats["relations"],0)
        self.assertGreater(first_stats["open_conflicts"],0)
        self.assertGreater(first_stats["open_gaps"],0)
        relation_types = {
            row["relation_type"] for row in self.conn.execute(
                "SELECT relation_type FROM relations WHERE version=1"
            ).fetchall()
        }
        self.assertIn("paired_with",relation_types)
        self.assertIn("uses_item",relation_types)
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM facts WHERE status!='archive_record'").fetchone()[0],0
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0],6
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM knowledge_candidates_v2").fetchone()[0],0
        )

    def test_real_repository_catalogue_import_counts_and_integrity(self):
        apply_core_schema(self.conn)
        data_dir = Path(__file__).resolve().parents[1] / "nocturne" / "data"
        result = import_local_catalog(self.conn,data_dir)
        stats = knowledge_stats(self.conn)
        self.assertEqual(result["catalogue_counts"]["wardens"],68)
        self.assertEqual(result["catalogue_counts"]["lovers"],45)
        self.assertEqual(result["catalogue_counts"]["items"],237)
        self.assertEqual(result["catalogue_counts"]["conclave_levels"],180)
        self.assertEqual(result["catalogue_counts"]["courtyard_levels"],210)
        self.assertEqual(stats["entities"],1856)
        self.assertEqual(stats["evidence"],1)
        self.assertEqual(stats["sources"],1)
        self.assertEqual(stats["latest_facts"],
                         self.conn.execute(
                             "SELECT COUNT(DISTINCT fact_id) FROM facts"
                         ).fetchone()[0])
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0],496
        )
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM facts WHERE status!='archive_record'").fetchone()[0],0
        )
        self.assertEqual(self.conn.execute("PRAGMA integrity_check").fetchone()[0],"ok")
        self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(),[])
        before = knowledge_stats(self.conn)
        import_local_catalog(self.conn,data_dir)
        self.assertEqual(before,knowledge_stats(self.conn))

    def test_adapter_resolves_localized_names_and_marks_archive(self):
        apply_core_schema(self.conn)
        import_local_catalog(self.conn,self._catalogue())
        adapter = CoreKnowledgeAdapter(self.conn)
        context = adapter.format_context("Расскажи про Лоренцо и его таланты")
        self.assertIn("Лоренцо",context)
        self.assertIn("archive_record",context)
        self.assertIn("не подтверждение текущей механики",context)
        before = knowledge_stats(self.conn)
        self.assertEqual(adapter.format_context("Совершенно неизвестный объект"),"")
        strategy_context = adapter.format_context("Как прокачивать Смотрителей?")
        self.assertIn("не выдумывай",strategy_context.casefold())
        self.assertIn("архивные значения",strategy_context.casefold())
        self.assertEqual(before,knowledge_stats(self.conn))


    def test_adapter_returns_exact_fact_and_relation_references(self):
        apply_core_schema(self.conn)
        import_local_catalog(self.conn, self._catalogue())
        adapter = CoreKnowledgeAdapter(self.conn)
        facts, relations = adapter.evidence_bundle("Расскажи про Лоренцо и его таланты")
        self.assertTrue(facts)
        self.assertTrue(relations)
        self.assertTrue(all(item.get("fact_id") and "value" in item for item in facts))
        self.assertTrue(all(item.get("relation_id") and item.get("status") for item in relations))
        context = adapter.format_context("Расскажи про Лоренцо и его таланты")
        self.assertIn(f"ref={facts[0]['fact_id']}", context)
        self.assertIn(f"ref={relations[0]['relation_id']}", context)

    def test_existing_version_one_database_upgrades_to_v2_additively(self):
        from nocturne.core_v2.migrations import MIGRATION_TABLE, SCHEMA_PATH

        schema_text = SCHEMA_PATH.read_text(encoding="utf-8")
        self.conn.executescript(schema_text)
        self.conn.execute(
            f"""CREATE TABLE {MIGRATION_TABLE} (
                version INTEGER PRIMARY KEY,
                schema_sha256 TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )"""
        )
        digest = hashlib.sha256(schema_text.encode("utf-8")).hexdigest()
        self.conn.execute(
            f"INSERT INTO {MIGRATION_TABLE}(version,schema_sha256,applied_at) VALUES(1,?,?)",
            (digest, "2026-12-16T00:00:00Z"),
        )
        self.conn.execute(
            "INSERT INTO meta(key,value_json,updated_at) VALUES(?,?,?)",
            ("legacy_v1_marker", '{"preserve":true}', "2026-12-16T00:00:00Z"),
        )
        self.conn.commit()

        backup = self.root / "version-one-before-events.bak"
        result = apply_core_schema(self.conn, backup_path=backup)
        self.assertTrue(result.applied)
        self.assertEqual(result.version, 2)
        self.assertTrue(backup.is_file())
        self.assertEqual(
            self.conn.execute(
                f"SELECT MAX(version) FROM {MIGRATION_TABLE}"
            ).fetchone()[0],
            2,
        )
        self.assertEqual(
            self.conn.execute(
                "SELECT value_json FROM meta WHERE key='legacy_v1_marker'"
            ).fetchone()[0],
            '{"preserve":true}',
        )
        tables = {
            row[0] for row in self.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        self.assertIn("event_aliases", tables)
        self.assertIn("event_template_evidence", tables)
        self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])

        backup_conn = sqlite3.connect(backup)
        backup_tables = {
            row[0] for row in backup_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        self.assertNotIn("event_aliases", backup_tables)
        self.assertEqual(
            backup_conn.execute(
                f"SELECT MAX(version) FROM {MIGRATION_TABLE}"
            ).fetchone()[0],
            1,
        )
        self.assertEqual(
            backup_conn.execute(
                "SELECT value_json FROM meta WHERE key='legacy_v1_marker'"
            ).fetchone()[0],
            '{"preserve":true}',
        )
        backup_conn.close()


if __name__ == "__main__":
    unittest.main()
