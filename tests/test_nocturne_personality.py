import unittest

from nocturne.personality import build_system_prompt


class ConciseOutputTests(unittest.TestCase):
    def test_prompt_forbids_repeated_name_and_automatic_link_footers(self):
        prompt = build_system_prompt()
        self.assertIn("Не начинай ответ с «[Ноктюрн]»", prompt)
        self.assertIn("Источники доступны по команде /sources", prompt)
        self.assertNotIn("используй автоматически приложенный список материалов", prompt)

    def test_polinas_persona_lore_is_preserved(self):
        prompt = build_system_prompt()
        self.assertIn("Её звали Полина", prompt)
        self.assertIn("не рассказывай эту легенду целиком без повода", prompt)


if __name__ == "__main__":
    unittest.main()
