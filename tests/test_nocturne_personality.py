import unittest

from nocturne.personality import CORE_PERSONALITY, build_system_prompt


class ConciseOutputTests(unittest.TestCase):
    def test_prompt_keeps_sources_internal_without_routine_attribution(self):
        prompt = build_system_prompt()
        self.assertIn("Не начинай ответ с «[Ноктюрн]»", prompt)
        self.assertIn("В обычных ответах не называй каналы и сайты", prompt)
        self.assertIn("Полный список можно открыть командой /sources", prompt)
        self.assertIn("«прогноз», «официально подтверждено», «не подтверждено» или «исторические данные»", prompt)
        self.assertNotIn("используй автоматически приложенный список материалов", prompt)

    def test_polinas_persona_lore_is_preserved(self):
        prompt = build_system_prompt()
        self.assertIn("Её звали Полина", prompt)
        self.assertIn("не рассказывай эту легенду целиком без повода", prompt)

    def test_polina_reference_never_delays_practical_calculation(self):
        self.assertIn("сначала полностью реши задачу", CORE_PERSONALITY)
        self.assertIn("Не задерживай расчёт вступлением", CORE_PERSONALITY)

    def test_historical_rows_can_be_summed_without_interpolation(self):
        self.assertIn("Запрет на интерполяцию не запрещает суммирование", CORE_PERSONALITY)
        self.assertIn("используй его итог и разбивку", CORE_PERSONALITY)


if __name__ == "__main__":
    unittest.main()
