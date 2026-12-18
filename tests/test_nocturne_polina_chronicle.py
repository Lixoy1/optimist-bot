import json
import tempfile
import unittest
from pathlib import Path

from nocturne.expert.polina_chronicle import PolinaChronicle


class PolinaChronicleTests(unittest.TestCase):
    def test_is_lazy_and_retrieves_only_relevant_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chronicle.json"
            path.write_text(json.dumps({
                "schema_version": 1,
                "memories": [
                    {
                        "id": "m_beauty",
                        "title": "Красивые глаза и луна",
                        "text": "Владелец просил использовать образ прекрасных глаз без указания цвета и лунный мотив.",
                        "tags": ["Полина", "глаза", "луна", "красота"],
                    },
                    {
                        "id": "m_game",
                        "title": "Игровой разговор",
                        "text": "Обсуждение ресурсов и Смотрителей в игре.",
                        "tags": ["игра", "ресурсы"],
                    },
                ],
            }, ensure_ascii=False), encoding="utf-8")

            chronicle = PolinaChronicle(path)
            self.assertFalse(chronicle._loaded)
            results = chronicle.retrieve("Полина красивые глаза луна", limit=3)

            self.assertTrue(chronicle._loaded)
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0].memory_id, "m_beauty")

    def test_polina_case_forms_and_banshee_aliases_match_canonical_tags(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chronicle.json"
            path.write_text(json.dumps({
                "schema_version": 1,
                "memories": [{
                    "id": "m_banshee",
                    "title": "Банши",
                    "text": "Воспоминание о персонаже Poison.",
                    "tags": ["Полина", "Банши", "Poison"],
                }],
            }, ensure_ascii=False), encoding="utf-8")
            chronicle = PolinaChronicle(path)
            for query in ("Любил Полину", "Скучаю по Полине", "Бэнши", "Помнишь Полю?"):
                with self.subTest(query=query):
                    self.assertEqual(
                        [entry.memory_id for entry in chronicle.retrieve(query)],
                        ["m_banshee"],
                    )

    def test_rejects_bad_schema_and_invalid_memory_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chronicle.json"
            path.write_text(json.dumps({
                "schema_version": 1,
                "memories": [
                    {"id": "../escape", "title": "Bad", "text": "Must not load"},
                    {"id": "good", "title": "Good", "text": "Valid entry"},
                    {"id": "good", "title": "Duplicate", "text": "Duplicate ID"},
                ],
            }), encoding="utf-8")
            chronicle = PolinaChronicle(path)
            results = chronicle.retrieve("Valid entry")
            self.assertEqual([item.memory_id for item in results], ["good"])

            path.write_text(json.dumps({"schema_version": 2, "memories": []}), encoding="utf-8")
            self.assertEqual(chronicle.reload(), 0)
            self.assertEqual(chronicle.load_error, "bad_schema")

    def test_unavailable_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            chronicle = PolinaChronicle(Path(tmp) / "missing.json")
            self.assertFalse(chronicle._loaded)
            self.assertEqual(chronicle.retrieve("Полина луна"), [])
            self.assertEqual(chronicle.load_error, "missing")

    def test_context_labels_owner_memory_and_blocks_fabrication(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chronicle.json"
            path.write_text(json.dumps({
                "schema_version": 1,
                "memories": [{
                    "id": "m01",
                    "title": "Луна",
                    "text": "Владелец выбрал луну как художественный мотив.",
                    "tags": ["луна"],
                }],
            }, ensure_ascii=False), encoding="utf-8")
            chronicle = PolinaChronicle(path)
            entries = chronicle.retrieve("луна")
            context = chronicle.format_context(entries)
            self.assertIn("owner:m01", context)
            self.assertIn("допустимо не выбирать ни одной", context)
            self.assertIn("Не выдумывай", context)


if __name__ == "__main__":
    unittest.main()
