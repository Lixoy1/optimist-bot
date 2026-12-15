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


if __name__ == "__main__":
    unittest.main()
