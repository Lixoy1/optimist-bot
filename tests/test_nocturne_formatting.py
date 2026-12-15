import unittest

from nocturne.bot import clean_assistant_answer, resolve_portrait_target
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
                if "Кармилла" in text:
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


if __name__ == "__main__":
    unittest.main()
