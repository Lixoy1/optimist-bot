from __future__ import annotations

import unittest
from types import SimpleNamespace

from nocturne.bot import NocturneApplication
from nocturne.translation import (
    detect_text_language,
    source_is_eligible_for_translation,
    translation_integrity_errors,
)


class TranslationIntegrityTests(unittest.TestCase):
    def test_detects_russian_and_english_text(self):
        self.assertEqual(detect_text_language("Это русский текст о Смотрителях и талантах." * 4), "ru")
        self.assertEqual(detect_text_language("This is an English guide about Wardens and talents. " * 4), "en")

    def test_detects_short_guide_snippets_without_url_language_bias(self):
        self.assertEqual(
            detect_text_language("У Смотрителя шанс 25%. Читай https://example.com/guide."),
            "ru",
        )
        self.assertEqual(detect_text_language("Warden guide has a 25% chance."), "en")

    def test_translation_keeps_numbers_percentages_and_urls(self):
        original = "A 4-star Warden has 25% chance. Read https://example.com/guide."
        translated = "У Смотрителя с 4 звёздами шанс составляет 25%. Читай https://example.com/guide."
        self.assertEqual(translation_integrity_errors(original, translated), [])

    def test_rejects_changed_numeric_value(self):
        errors = translation_integrity_errors(
            "A 4-star Warden has a 25% chance.",
            "У Смотрителя с 4 звёздами шанс 20%.",
        )
        self.assertIn("numeric_tokens_changed", errors)

    def test_rejects_removed_or_changed_url(self):
        errors = translation_integrity_errors(
            "Open https://example.com/guide.",
            "Открой https://example.com/other.",
        )
        self.assertIn("urls_changed", errors)

    def test_rejects_non_russian_output(self):
        errors = translation_integrity_errors(
            "This is an English source.",
            "This is still an English translation.",
        )
        self.assertIn("translation_is_not_russian", errors)

    def test_video_and_oversized_sources_are_not_auto_translated(self):
        self.assertFalse(source_is_eligible_for_translation(
            {"language": "en", "source_type": "community_video"},
            "This is an English video description. " * 20,
        ))
        self.assertFalse(source_is_eligible_for_translation(
            {"language": "en", "source_type": "community_guide"},
            "This is an English guide. " * 1000,
        ))


class ApprovedGuideTranslationTests(unittest.IsolatedAsyncioTestCase):
    async def test_approved_english_guide_indexes_derivative_with_original_source(self):
        original = (
            "# Warden guide\n\n"
            "A 4-star Warden has 25% chance. Read https://example.com/guide."
        )
        translated = (
            "# Руководство по Смотрителям\n\n"
            "У Смотрителя с 4 звёздами шанс составляет 25%. "
            "Читай https://example.com/guide."
        )

        class FakeLLM:
            async def complete(self, messages, *, task, max_tokens):
                self.messages = messages
                self.task = task
                self.max_tokens = max_tokens
                return translated

        class FakeStore:
            def __init__(self):
                self.documents = []

            def index_document(self, **kwargs):
                self.documents.append(kwargs)

        app = object.__new__(NocturneApplication)
        app.settings = SimpleNamespace(auto_translate_approved_guides=True)
        app.knowledge = SimpleNamespace(_sources=[{
            "id": "test_guide",
            "source_id": "test_guide",
            "title": "Test guide",
            "url": "https://example.com/guide",
            "language": "en",
            "source_type": "community_guide",
            "trust": "medium",
        }])
        app.llm = FakeLLM()
        app.store = FakeStore()

        status, note = await app._translate_approved_guide({
            "source_id": "test_guide",
            "source_url": "https://example.com/guide",
            "title": "Warden guide",
            "body": original,
            "version_number": 2,
            "reviewed_at": 1797493378.0,
            "trust": "medium",
        })

        self.assertEqual(status, "created")
        self.assertIn("производная копия", note)
        self.assertEqual(len(app.store.documents), 1)
        indexed = app.store.documents[0]
        self.assertEqual(indexed["source"], "translation:test_guide")
        self.assertEqual(indexed["category"], "guide_translation_ru")
        self.assertIn("https://example.com/guide", indexed["body"])
        self.assertIn("версия оригинала", indexed["body"].lower())

    async def test_rejected_translation_is_not_indexed(self):
        class FakeLLM:
            async def complete(self, messages, *, task, max_tokens):
                return "У Смотрителя с 4 звёздами шанс составляет 20%."

        class FakeStore:
            def __init__(self):
                self.documents = []

            def index_document(self, **kwargs):
                self.documents.append(kwargs)

        app = object.__new__(NocturneApplication)
        app.settings = SimpleNamespace(auto_translate_approved_guides=True)
        app.knowledge = SimpleNamespace(_sources=[{
            "id": "test_guide",
            "url": "https://example.com/guide",
            "language": "en",
            "source_type": "community_guide",
        }])
        app.llm = FakeLLM()
        app.store = FakeStore()

        status, _ = await app._translate_approved_guide({
            "source_id": "test_guide",
            "source_url": "https://example.com/guide",
            "title": "Warden guide",
            "body": "A 4-star Warden has a 25% chance.",
            "version_number": 1,
        })

        self.assertEqual(status, "integrity_failed")
        self.assertEqual(app.store.documents, [])


if __name__ == "__main__":
    unittest.main()
