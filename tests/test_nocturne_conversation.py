import re
import unittest

from nocturne.bot import build_guide_query
from nocturne.conversation import is_contextual_followup, resolve_media_target


class FakeKnowledge:
    def __init__(self):
        self.wardens = [
            {"id": 10510, "name": "RUDRA", "name_ru": "Рудра", "attributes": ["strength"]},
            {"id": 10350, "name": "CARMILLA", "name_ru": "Кармилла", "attributes": ["allure"]},
        ]
        self.items = [
            {"id": 3140, "name": "BOOK_STRENGTH_100", "name_ru": "Книга Силы (100)", "category": "book", "tags": ["for_warden", "strength"], "icon_path": "items/3140.webp"},
            {"id": 3141, "name": "BOOK_STRENGTH_400", "name_ru": "Книга Силы (400)", "category": "book", "tags": ["for_warden", "strength"], "icon_path": "items/3141.webp"},
            {"id": 3160, "name": "BOOK_ALLURE_100", "name_ru": "Книга Харизмы (100)", "category": "book", "tags": ["for_warden", "allure"], "icon_path": "items/3160.webp"},
            {"id": 3028, "name": "TALENT_EXP_50", "name_ru": "Свиток опыта талантов (50)", "category": "talent", "tags": ["talent_exp"], "icon_path": "items/3028.webp"},
        ]

    @staticmethod
    def _localized_name_matches(name, text):
        value = (text or "").casefold()
        tokens = re.findall(r"[a-zа-яё0-9]+", str(name).casefold())
        if not tokens:
            return False
        # The production catalogue matcher handles Russian inflections; this
        # lightweight fake mirrors the common final-vowel case changes.
        stems = [
            token[:-1] if len(token) > 3 and token.endswith(("а", "я", "ы", "и", "у", "ю", "е", "о")) else token
            for token in tokens
        ]
        return all(stem in value for stem in stems)

    def find_entities_in_text(self, text, limit=8):
        found = []
        for entity in self.wardens:
            if (
                entity["name"].casefold() in (text or "").casefold()
                or self._localized_name_matches(entity["name_ru"], text)
            ):
                found.append(("wardens", entity))
        for entity in self.items:
            if (
                entity["name"].casefold() in (text or "").casefold()
                or self._localized_name_matches(entity["name_ru"], text)
            ):
                found.append(("items", entity))
        return found[:limit]

    def list_items(self, categories=None):
        return [
            item for item in self.items
            if categories is None or item["category"] in categories
        ]


class MediaIntentTests(unittest.TestCase):
    def setUp(self):
        self.knowledge = FakeKnowledge()

    def test_character_build_question_gets_a_contextual_portrait(self):
        target = resolve_media_target(self.knowledge, "Что лить в Рудру?", [])
        self.assertIsNotNone(target)
        self.assertEqual(target.kind, "wardens")
        self.assertEqual(target.entity["id"], 10510)
        self.assertFalse(target.explicit)

    def test_character_lookup_gets_a_portrait_after_the_answer(self):
        target = resolve_media_target(self.knowledge, "Расскажи о Кармилле", [])
        self.assertIsNotNone(target)
        self.assertEqual(target.kind, "wardens")
        self.assertEqual(target.entity["id"], 10350)

    def test_book_followup_resolves_to_item_not_previous_warden_portrait(self):
        history = [
            {"role": "user", "content": "Что лить в Рудру?"},
            {"role": "assistant", "content": "Сначала смотри на её основной атрибут и таланты."},
        ]
        target = resolve_media_target(self.knowledge, "Как выглядит его книга?", history)
        self.assertIsNotNone(target)
        self.assertEqual(target.kind, "items")
        self.assertEqual(target.entity["id"], 3140)
        self.assertEqual(target.note, "representative_strength")

    def test_book_request_with_subject_in_same_message_uses_that_subject(self):
        target = resolve_media_target(self.knowledge, "Покажи книгу Кармиллы", [])
        self.assertIsNotNone(target)
        self.assertEqual(target.kind, "items")
        self.assertEqual(target.entity["id"], 3160)

    def test_exact_book_name_returns_exact_item(self):
        target = resolve_media_target(self.knowledge, "Покажи Книгу Силы (400)", [])
        self.assertIsNotNone(target)
        self.assertEqual(target.kind, "items")
        self.assertEqual(target.entity["id"], 3141)
        self.assertEqual(target.note, "exact")

    def test_visual_followup_can_inherit_recent_character(self):
        history = [{"role": "user", "content": "Расскажи о Рудре."}]
        target = resolve_media_target(self.knowledge, "А покажи его портрет", history)
        self.assertIsNotNone(target)
        self.assertEqual(target.kind, "wardens")
        self.assertEqual(target.entity["id"], 10510)

    def test_reply_to_bot_only_context_can_resolve_a_book_without_group_transcript(self):
        history = [{"role": "assistant", "content": "У Рудры основной атрибут — Сила."}]
        target = resolve_media_target(self.knowledge, "Как выглядит его книга?", history)
        self.assertIsNotNone(target)
        self.assertEqual(target.kind, "items")
        self.assertEqual(target.entity["id"], 3140)

    def test_generic_looks_request_keeps_book_type_from_previous_turn(self):
        history = [
            {"role": "user", "content": "Что лить в Рудру?"},
            {"role": "assistant", "content": "Для Рудры основная книга — по атрибуту Сила."},
            {"role": "user", "content": "А книга?"},
        ]
        target = resolve_media_target(self.knowledge, "Как выглядит?", history)
        self.assertIsNotNone(target)
        self.assertEqual(target.kind, "items")
        self.assertEqual(target.entity["id"], 3140)

    def test_ambiguous_book_request_does_not_guess_an_image(self):
        target = resolve_media_target(self.knowledge, "Как выглядит книга?", [])
        self.assertIsNone(target)

    def test_competing_character_mentions_do_not_choose_a_random_portrait(self):
        target = resolve_media_target(
            self.knowledge,
            "Покажи портрет Рудры и Кармиллы",
            [],
        )
        self.assertIsNone(target)

    def test_numeric_game_question_does_not_trigger_unsolicited_portrait(self):
        target = resolve_media_target(self.knowledge, "Сколько крови нужно для Рудры?", [])
        self.assertIsNone(target)

    def test_contextual_followup_recognizes_short_item_questions(self):
        for phrase in ("А книга?", "И свиток?", "Как выглядит его книга?", "А где её взять?"):
            with self.subTest(phrase=phrase):
                self.assertTrue(is_contextual_followup(phrase))

    def test_short_book_followup_keeps_the_warden_for_guide_retrieval(self):
        history = [
            {"role": "user", "content": "Что лить в Рудру?"},
            {"role": "assistant", "content": "Смотри на её основной атрибут и таланты."},
        ]
        query = build_guide_query("А книга?", history)
        self.assertIn("Рудру", query)
        self.assertTrue(query.endswith("А книга?"))

    def test_standalone_new_question_is_not_a_followup(self):
        self.assertFalse(is_contextual_followup("Сколько стоит книга Силы?"))


if __name__ == "__main__":
    unittest.main()
