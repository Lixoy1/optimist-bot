import unittest

from nocturne.memory import extract_game_memory_candidates


class GameMemoryExtractionTests(unittest.TestCase):
    def test_extracts_only_clear_game_profile_facts(self):
        found = extract_game_memory_candidates(
            "Я играю на сервере 104, мой уровень 350, мой основной фокус интеллект."
        )
        self.assertEqual(
            [item.memory_type for item in found],
            ["server", "level", "focus"],
        )
        self.assertEqual(found[0].content, "Сервер: 104")
        self.assertEqual(found[1].content, "Уровень аккаунта: 350")
        self.assertEqual(found[2].content, "Основной фокус: интеллект")

    def test_extracts_explicit_warden_and_game_goal(self):
        found = extract_game_memory_candidates(
            "Мой основной Смотритель Lorenzo. Коплю кровь к следующему событию."
        )
        self.assertEqual(found[0].memory_type, "warden")
        self.assertIn("Lorenzo", found[0].content)
        self.assertEqual(found[1].memory_type, "goal")
        self.assertIn("кровь", found[1].content)

    def test_does_not_infer_from_generic_personal_chat(self):
        self.assertEqual(
            extract_game_memory_candidates("Я живу на 104 этаже и коплю деньги."),
            [],
        )
        self.assertEqual(
            extract_game_memory_candidates("Мой уровень стресса сегодня высокий."),
            [],
        )
        self.assertEqual(
            extract_game_memory_candidates("Уровень аккаунта 350 требует опыта."),
            [],
        )
        self.assertEqual(
            extract_game_memory_candidates("На сервере 104 сегодня новое событие."),
            [],
        )
        self.assertEqual(
            extract_game_memory_candidates("Основной Смотритель Lorenzo сейчас усилен."),
            [],
        )
        self.assertEqual(
            extract_game_memory_candidates("Основной фокус для этой стратегии — интеллект."),
            [],
        )

    def test_server_shorthand_needs_explicit_game_context(self):
        self.assertEqual(extract_game_memory_candidates("Я на 104"), [])
        found = extract_game_memory_candidates("Я на 104 сервере")
        self.assertEqual([item.memory_type for item in found], ["server"])

    def test_extracts_all_five_supported_facts_from_one_message(self):
        found = extract_game_memory_candidates(
            "Я играю на сервере 104, мой уровень 350, мой основной фокус интеллект, "
            "мой основной Смотритель Lorenzo, коплю кровь к событию."
        )
        self.assertEqual(
            [item.memory_type for item in found],
            ["server", "level", "focus", "warden", "goal"],
        )

    def test_rejects_out_of_range_game_level(self):
        self.assertEqual(
            extract_game_memory_candidates("Мой уровень 0"),
            [],
        )

    def test_commands_are_not_reinterpreted_as_memory_candidates(self):
        self.assertEqual(
            extract_game_memory_candidates("/remember goal: коплю кровь"),
            [],
        )


if __name__ == "__main__":
    unittest.main()
