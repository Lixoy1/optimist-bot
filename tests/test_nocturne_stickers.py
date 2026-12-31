import json
import tempfile
import unittest
from pathlib import Path

from nocturne.stickers import (
    CuratedStickerEngine,
    STICKER_DEFINITIONS,
    is_serious_sticker_context,
    resolve_sticker_catalog_path,
 )


class CuratedStickerEngineTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.catalog_path = Path(self.temp_dir.name) / "stickers.json"
        self.catalog_path.write_text(
            json.dumps(
                {
                    "title": "Nocturne",
                    "stickers": [
                        {
                            "index": index,
                            "file_id": f"telegram-file-{index}",
                            "emoji": "🦇",
                            "is_animated": False,
                            "is_video": False,
                            "category": "unclassified",
                            "trigger": None,
                        }
                        for index in range(1, 19)
                    ],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        self.engine = CuratedStickerEngine(
            self.catalog_path,
            user_cooldown_seconds=300,
            chat_cooldown_seconds=120,
        )

    def test_catalogue_path_falls_back_to_first_existing_release_or_data_path(self):
        root = Path(self.temp_dir.name)
        missing = root / "missing" / "nocturne_stickers.json"
        fallback = root / "assets" / "stickers" / "nocturne_stickers.json"
        fallback.parent.mkdir(parents=True)
        fallback.write_text('{"stickers": []}', encoding="utf-8")

        self.assertEqual(
            resolve_sticker_catalog_path(missing, (root / "data" / "stickers" / "nocturne_stickers.json", fallback)),
            fallback,
        )
        self.assertEqual(resolve_sticker_catalog_path(missing, ()), missing)

    def test_all_verified_stickers_are_classified_from_the_contact_sheet(self):
        self.assertTrue(self.engine.available)
        self.assertEqual(len(self.engine.stickers), 18)
        for index, (category, trigger) in STICKER_DEFINITIONS.items():
            with self.subTest(index=index):
                item = self.engine.stickers[index]
                self.assertEqual(item["category"], category)
                self.assertEqual(item["trigger"], trigger)
                self.assertEqual(item["file_id"], f"telegram-file-{index}")

    def test_explanation_selects_sticker_one(self):
        result = self.engine.select(
            "Объясни, как работает механика.",
            "Разберём механику по шагам и проверим условия.",
            user_id=101,
            now=10_000,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.index, 1)
        self.assertEqual(result.category, "explain")
        self.assertEqual(result.file_id, "telegram-file-1")

    def test_game_love_has_priority_over_generic_explanation(self):
        result = self.engine.select(
            "Люблю Наследие Вампиров. Объясни механику.",
            "Разберём механику по шагам.",
            user_id=101,
            now=10_000,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.index, 18)
        self.assertEqual(result.category, "game_love")

    def test_archive_context_selects_fourteen(self):
        result = self.engine.select(
            "Проверь старые игровые материалы.",
            "Открываем архивы и сверяем запись с каталогом.",
            user_id=101,
            now=10_000,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.index, 14)

    def test_explicit_farewell_selects_twelve(self):
        result = self.engine.select(
            "Ну всё, пока!",
            "До встречи. Ночь ещё длинная.",
            user_id=101,
            now=10_000,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.index, 12)

    def test_word_poka_inside_an_unfinished_thought_is_not_farewell(self):
        result = self.engine.select(
            "Пока не знаю, какой вариант лучше.",
            "Сначала сравним оба варианта.",
            user_id=101,
            now=10_000,
        )
        self.assertIsNone(result)

    def test_serious_context_detector_blocks_fallback_reactions_too(self):
        for text in (
            "Переживаю из-за развода.",
            "У меня серьёзный диагноз, жду врача.",
            "Не справляюсь с долгами и ипотекой.",
            "Потерял близкого человека.",
        ):
            with self.subTest(text=text):
                self.assertTrue(is_serious_sticker_context(text))
        self.assertFalse(is_serious_sticker_context("Объясни механику события."))

    def test_serious_personal_context_suppresses_all_stickers(self):
        result = self.engine.select(
            "Переживаю из-за развода и долгов.",
            "Давай спокойно разберём варианты и сроки.",
            user_id=101,
            now=10_000,
        )
        self.assertIsNone(result)

    def test_no_semantic_signal_means_no_sticker(self):
        result = self.engine.select(
            "Какой сегодня день события?",
            "Событие заканчивается в воскресенье.",
            user_id=101,
            now=10_000,
        )
        self.assertIsNone(result)

    def test_user_cooldown_is_persisted_without_mutating_input_state(self):
        first = self.engine.select(
            "Объясни механику.",
            "Разберём всё по шагам.",
            {"existing_key": "preserve"},
            user_id=101,
            now=10_000,
        )
        self.assertIsNotNone(first)
        self.assertEqual(first.next_state["existing_key"], "preserve")
        self.assertNotIn("curated_stickers", {"existing_key": "preserve"})

        blocked = self.engine.select(
            "Объясни механику ещё раз.",
            "Сначала проверим условия.",
            first.next_state,
            user_id=101,
            now=10_299,
        )
        self.assertIsNone(blocked)

    def test_catalogue_diagnostics_report_missing_and_rejected_entries(self):
        self.catalog_path.write_text(
            json.dumps(
                {
                    "stickers": [
                        {"index": 1, "file_id": "valid-1"},
                        {"index": 2, "file_id": ""},
                        {"index": 3, "file_id": "animated-3", "is_animated": True},
                        {"index": 99, "file_id": "unknown"},
                        {"index": 4, "file_id": "duplicate-a"},
                        {"index": 4, "file_id": "duplicate-b"},
                    ]
                }
            ),
            encoding="utf-8",
        )
        engine = CuratedStickerEngine(self.catalog_path)
        diagnostics = engine.diagnostics

        self.assertEqual(diagnostics["catalog_entries"], 6)
        self.assertEqual(diagnostics["loaded_indices"], [1, 4])
        self.assertEqual(diagnostics["rejected"]["missing_file_id"], 1)
        self.assertEqual(diagnostics["rejected"]["unsupported_format"], 1)
        self.assertEqual(diagnostics["rejected"]["unknown_index"], 1)
        self.assertEqual(diagnostics["rejected"]["duplicate_index"], 1)
        self.assertIn(2, diagnostics["missing_indices"])
        self.assertTrue(engine.quarantine(4))
        self.assertEqual(engine.diagnostics["quarantined_indices"], [4])
        self.assertNotIn(4, engine.diagnostics["loaded_indices"])

    def test_chat_cooldown_is_shared_but_user_cooldown_is_per_participant(self):
        first = self.engine.select(
            "Объясни механику.",
            "Разберём всё по шагам.",
            user_id=101,
            now=10_000,
        )
        self.assertIsNotNone(first)

        blocked_by_chat = self.engine.select(
            "Ха-ха, вот это шутка.",
            "Тут действительно смешно.",
            first.next_state,
            user_id=202,
            now=10_050,
        )
        self.assertIsNone(blocked_by_chat)

        allowed_after_chat_cooldown = self.engine.select(
            "Ха-ха, вот это шутка.",
            "Тут действительно смешно.",
            first.next_state,
            user_id=202,
            now=10_121,
        )
        self.assertIsNotNone(allowed_after_chat_cooldown)
        self.assertEqual(allowed_after_chat_cooldown.index, 4)

    def test_animated_and_video_items_are_rejected(self):
        payload = {
            "stickers": [
                {
                    "index": 1,
                    "file_id": "animated",
                    "is_animated": True,
                    "is_video": False,
                },
                {
                    "index": 2,
                    "file_id": "video",
                    "is_animated": False,
                    "is_video": True,
                },
            ]
        }
        self.catalog_path.write_text(json.dumps(payload), encoding="utf-8")
        engine = CuratedStickerEngine(self.catalog_path)
        self.assertFalse(engine.available)

    def test_missing_or_invalid_catalog_is_a_safe_noop(self):
        missing = CuratedStickerEngine(Path(self.temp_dir.name) / "missing.json")
        invalid_path = Path(self.temp_dir.name) / "invalid.json"
        invalid_path.write_text("{broken", encoding="utf-8")
        invalid = CuratedStickerEngine(invalid_path)
        self.assertFalse(missing.available)
        self.assertFalse(invalid.available)
        self.assertIsNone(
            missing.select("Объясни механику.", "Разберём по шагам.", user_id=1)
        )


if __name__ == "__main__":
    unittest.main()
