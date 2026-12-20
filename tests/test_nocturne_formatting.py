import unittest

from nocturne.bot import asks_for_sources, clean_assistant_answer, resolve_portrait_gender, resolve_portrait_target
from nocturne.personality import build_system_prompt


class AssistantFormattingTests(unittest.TestCase):
    def test_strips_repeated_nokturne_prefixes(self):
        self.assertEqual(
            clean_assistant_answer("[Ноктюрн]\n[Ноктюрн]\nОтвет."),
            "Ответ.",
        )

    def test_strips_colon_prefix_and_keeps_answer(self):
        self.assertEqual(clean_assistant_answer("Ноктюрн: Ответ."), "Ответ.")


    def test_strips_four_repeated_nokturne_prefixes(self):
        self.assertEqual(
            clean_assistant_answer(
                "[Ноктюрн]\n[Ноктюрн]\n[Ноктюрн]\n[Ноктюрн]\nКармилла."
            ),
            "Кармилла.",
        )

    def test_detects_natural_portrait_request_and_resolves_declined_name(self):
        class FakeKnowledge:
            def find_entities_in_text(self, text, limit=6):
                if "Кармиллу" in text or "Кармилла" in text:
                    return [("wardens", {"id": 10350, "name": "CARMILLA"})]
                return []

        target = resolve_portrait_target(
            FakeKnowledge(), "Покажи Кармиллу", []
        )
        self.assertEqual(target[0], "wardens")
        self.assertEqual(target[1]["id"], 10350)

    def test_resolves_pronoun_portrait_request_from_recent_context(self):
        class FakeKnowledge:
            def find_entities_in_text(self, text, limit=6):
                if "Кармилл" in text:
                    return [("wardens", {"id": 10350, "name": "CARMILLA"})]
                return []

        target = resolve_portrait_target(
            FakeKnowledge(),
            "Покажи её",
            [{"role": "user", "content": "Расскажи о Кармилле"}],
        )
        self.assertEqual(target[1]["id"], 10350)

    def test_does_not_guess_portrait_when_multiple_characters_are_mentioned(self):
        class FakeKnowledge:
            def find_entities_in_text(self, text, limit=6):
                return [
                    ("wardens", {"id": 10350, "name": "CARMILLA"}),
                    ("wardens", {"id": 10010, "name": "LORENZO"}),
                ]

        self.assertIsNone(resolve_portrait_target(FakeKnowledge(), "Покажи Кармиллу", []))


    def test_prompt_prioritizes_dialogue_continuity_and_detail_without_filler(self):
        prompt = build_system_prompt()
        self.assertIn("Непрерывность беседы", prompt)
        self.assertIn("связывай его с последним однозначно обсуждавшимся героем", prompt)
        self.assertIn("Подробный разбор", prompt)
        self.assertIn("Не путай атрибуты героя с талантами", prompt)

    def test_does_not_remove_nokturne_mentioned_in_body(self):
        self.assertEqual(
            clean_assistant_answer("Поговорим о Ноктюрне после расчёта."),
            "Поговорим о Ноктюрне после расчёта.",
        )

    def test_removes_bare_urls_from_ordinary_answers(self):
        self.assertEqual(
            clean_assistant_answer("Механика описана в подробном гайде. https://example.com/guide"),
            "Механика описана в подробном гайде.",
        )

    def test_keeps_markdown_link_label_without_url(self):
        self.assertEqual(
            clean_assistant_answer("Посмотри [гайд по рыбалке](https://example.com/fishing)."),
            "Посмотри гайд по рыбалке.",
        )

    def test_keeps_html_link_label_without_url(self):
        self.assertEqual(
            clean_assistant_answer('Гайд: <a href="https://example.com">Рыбалка</a>.'),
            "Гайд: Рыбалка.",
        )

    def test_preserves_markdown_link_url_when_requested(self):
        self.assertEqual(
            clean_assistant_answer(
                "Посмотри [гайд по рыбалке](https://example.com/fishing).",
                allow_links=True,
            ),
            "Посмотри гайд по рыбалке (https://example.com/fishing).",
        )

    def test_detects_explicit_source_requests(self):
        for text in (
            "Дай ссылку на гайд",
            "Какие источники использовал?",
            "Откуда информация?",
            "Покажи источник",
        ):
            with self.subTest(text=text):
                self.assertTrue(asks_for_sources(text))

    def test_does_not_confuse_source_with_ordinary_word_usage(self):
        self.assertFalse(asks_for_sources("Источник проблемы — нехватка энергии."))

    def test_natural_lover_portrait_honors_explicit_gender(self):
        self.assertEqual(resolve_portrait_gender("lovers", "Покажи Michael female"), "female")
        self.assertEqual(resolve_portrait_gender("lovers", "Покажи её"), "female")
        self.assertEqual(resolve_portrait_gender("lovers", "Покажи Michael male"), "male")
        self.assertEqual(resolve_portrait_gender("lovers", "Покажи Michael"), "male")
        self.assertEqual(resolve_portrait_gender("wardens", "Покажи её"), "male")



if __name__ == "__main__":
    unittest.main()
