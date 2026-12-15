import json
import tempfile
import unittest
from pathlib import Path

from nocturne.knowledge import GameKnowledge
from nocturne.store import SQLiteStore


class KnowledgeSearchV2Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = self.root / "data"
        self.assets = self.root / "assets"
        self.data.mkdir()
        self.assets.mkdir()
        self.store = SQLiteStore(self.root / "test.sqlite3")
        self.knowledge = GameKnowledge(self.data, self.assets, self.store)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_comparison_language_retrieves_warden_strategy(self):
        self.store.index_document(
            "Warden comparison",
            "# Сравнение Смотрителей\n"
            "Общий вводный текст о развитии аккаунта и долгосрочном планировании.\n\n"
            "## Сила и боевая мощь\n"
            "При сравнении Смотрителей учитывай профильные таланты, роль в составе, "
            "связанных Партнёров и цену дальнейшей прокачки. Высокая Сила сама по себе "
            "не доказывает превосходство во всех режимах.",
            "strategy/warden-comparison.md",
            "guide",
        )

        docs = self.knowledge.search_guides("Кто сильнее Кармилла или Рудра?")

        self.assertTrue(docs)
        self.assertEqual(docs[0]["title"], "Warden comparison")
        self.assertIn("профильные таланты", docs[0]["excerpt"])
        self.assertIn("сила", docs[0]["matched_terms"])

    def test_relevant_excerpt_is_selected_from_middle_not_document_start(self):
        body = (
            "# Общая информация\n"
            "Вступление о мире игры и истории вампиров.\n\n"
            "## Редкие ресурсы\n"
            "Сохраняй редкие материалы до подходящего события.\n\n"
            "## Кровные узы Рэйвена\n"
            "Кровные узы Рэйвена связаны с четырьмя атрибутами и партнёрской системой. "
            "Профильные бонусы нужно отличать от обычных атрибутов."
        )
        self.store.index_document(
            "Lover mechanics",
            body,
            "mechanics/lover-mechanics.md",
            "guide",
        )

        docs = self.knowledge.search_guides("Какие бонусы дают кровные узы Рэйвена?")

        self.assertTrue(docs)
        self.assertIn("Кровные узы Рэйвена", docs[0]["excerpt"])
        self.assertNotIn("Вступление о мире игры", docs[0]["excerpt"])

    def test_search_returns_multiple_relevant_documents(self):
        for index in range(3):
            self.store.index_document(
                f"Смотрители {index}",
                "# Развитие Смотрителей\n"
                "Прокачка талантов, выбор основного атрибута и распределение ресурсов.",
                f"guide/warden-{index}.md",
                "guide",
            )

        docs = self.knowledge.search_guides("Как развивать Смотрителей и распределять ресурсы?", limit=5)

        self.assertEqual(len(docs), 3)
        self.assertTrue(all(doc.get("relevance_score", 0) > 0 for doc in docs))
        self.assertTrue(all(doc.get("excerpt") for doc in docs))


if __name__ == "__main__":
    unittest.main()
