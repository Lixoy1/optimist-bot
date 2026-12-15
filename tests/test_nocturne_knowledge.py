import json
import tempfile
import unittest
from pathlib import Path

from nocturne.knowledge import GameKnowledge
from nocturne.store import SQLiteStore


class KnowledgeTests(unittest.TestCase):
    def test_find_and_render_warden(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "wardens.json").write_text(json.dumps([{
                "id": 10010,
                "name": "LORENZO",
                "attributes": ["intellect"],
                "talents": [{"attribute": "intellect", "stars": 4}],
                "lover": {"name": "MICHAEL"},
                "skins": []
            }]), encoding="utf-8")
            (data / "aliases_ru.json").write_text(
                json.dumps({"wardens": {"LORENZO": ["Лоренцо"]}}, ensure_ascii=False),
                encoding="utf-8"
            )
            store = SQLiteStore(root / "test.sqlite3")
            knowledge = GameKnowledge(data, assets, store)
            entity = knowledge.find_entity("wardens", "Лоренцо")
            self.assertIsNotNone(entity)
            card = knowledge.character_card("wardens", entity)
            self.assertIn("Лоренцо", card)
            self.assertIn("Интеллект", card)
            store.close()

    def test_natural_context_finds_localized_character(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "wardens.json").write_text(json.dumps([{
                "id": 10010,
                "name": "LORENZO",
                "attributes": ["intellect"],
                "talents": [{"attribute": "intellect", "stars": 4}],
                "lover": {"name": "MICHAEL"},
                "skins": []
            }]), encoding="utf-8")
            (data / "names_ru.json").write_text(
                json.dumps({"warden": {"LORENZO": "Лоренцо"}}, ensure_ascii=False),
                encoding="utf-8"
            )
            store = SQLiteStore(root / "test.sqlite3")
            knowledge = GameKnowledge(data, assets, store)
            context = knowledge.format_entity_context("Стоит ли качать Лоренцо?")
            self.assertIn("Лоренцо", context)
            self.assertIn("Интеллект", context)
            store.close()

    def test_external_guide_context_keeps_source_trust_labels(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "sources.json").write_text(json.dumps({
                "sources": [{
                    "id": "community_guide",
                    "title": "Community guide",
                    "url": "https://example.com/guide",
                    "source_type": "community_wiki",
                    "trust": "medium_low"
                }]
            }), encoding="utf-8")
            store = SQLiteStore(root / "test.sqlite3")
            store.index_document(
                "Guide",
                "This guide discusses an unverified strategy.",
                "external:community_guide",
                "external:community_wiki",
            )
            knowledge = GameKnowledge(data, assets, store)
            docs = store.search_documents("unverified strategy")
            context = knowledge.format_guide_context(docs)
            self.assertIn("community_wiki", context)
            self.assertIn("medium_low", context)
            self.assertIn("не является официальной документацией", context)
            store.close()

    def test_guide_source_citations_are_linked_and_show_trust(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "sources.json").write_text(json.dumps({
                "sources": [{
                    "id": "community_guide",
                    "title": "Community guide",
                    "url": "https://example.com/guide",
                    "source_type": "community_wiki",
                    "trust": "medium_low"
                }]
            }), encoding="utf-8")
            store = SQLiteStore(root / "test.sqlite3")
            store.index_document(
                "Warden priorities",
                "A guide on choosing and developing wardens.",
                "external:community_guide",
                "external:community_wiki",
            )
            knowledge = GameKnowledge(data, assets, store)
            docs = store.search_documents("choosing developing wardens")
            citations = knowledge.format_guide_source_citations_html(docs)
            self.assertIn('href="https://example.com/guide"', citations)
            self.assertIn("Community guide", citations)
            self.assertIn("community_wiki", citations)
            self.assertIn("доверие: medium_low", citations)
            store.close()

    def test_entity_source_citation_uses_pinned_archive_revision(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "data"
            assets = root / "assets"
            data.mkdir()
            assets.mkdir()
            (data / "catalogue_manifest.json").write_text(json.dumps({
                "data_source": {
                    "repository": "https://github.com/example/game-data",
                    "ref": "0123456789abcdef0123456789abcdef01234567",
                    "imported_on": "2026-12-15"
                }
            }), encoding="utf-8")
            (data / "wardens.json").write_text(json.dumps([{
                "id": 10010,
                "name": "LORENZO",
                "attributes": ["intellect"],
                "talents": [{"attribute": "intellect", "stars": 4}]
            }]), encoding="utf-8")
            store = SQLiteStore(root / "test.sqlite3")
            knowledge = GameKnowledge(data, assets, store)
            citation = knowledge.format_entity_source_citation_html("Посмотри LORENZO")
            self.assertIn('href="https://github.com/example/game-data/tree/0123456789abcdef0123456789abcdef01234567"', citation)
            self.assertIn("0123456789ab", citation)
            self.assertIn("2026-12-15", citation)
            store.close()

    def test_bundled_character_catalogue_loads_and_localizes(self):
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temp:
            store = SQLiteStore(Path(temp) / "catalogue.sqlite3")
            knowledge = GameKnowledge(
                Path("nocturne/data"),
                Path("nocturne/assets"),
                store,
            )
            self.assertEqual(len(knowledge._data["wardens"]), 68)
            self.assertEqual(len(knowledge._data["lovers"]), 45)
            entity = knowledge.find_entity("wardens", "Лоренцо")
            self.assertIsNotNone(entity)
            self.assertEqual(entity["name"], "LORENZO")
            card = knowledge.character_card("wardens", entity)
            self.assertIn("Лоренцо", card)
            store.close()


if __name__ == "__main__":
    unittest.main()
