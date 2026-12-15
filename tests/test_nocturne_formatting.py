import unittest

from nocturne.bot import clean_assistant_answer


class AssistantFormattingTests(unittest.TestCase):
    def test_strips_repeated_nokturne_prefixes(self):
        self.assertEqual(
            clean_assistant_answer("[Ноктюрн]\n[Ноктюрн]\nОтвет."),
            "Ответ.",
        )

    def test_strips_colon_prefix_and_keeps_answer(self):
        self.assertEqual(clean_assistant_answer("Ноктюрн: Ответ."), "Ответ.")

    def test_does_not_remove_nokturne_mentioned_in_body(self):
        self.assertEqual(
            clean_assistant_answer("Поговорим о Ноктюрне после расчёта."),
            "Поговорим о Ноктюрне после расчёта.",
        )


if __name__ == "__main__":
    unittest.main()
