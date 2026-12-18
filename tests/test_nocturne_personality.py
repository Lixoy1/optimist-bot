import unittest

from nocturne.easter_eggs import PHRASES
from nocturne.personality import CORE_PERSONALITY, build_system_prompt


class NocturnePersonalityTests(unittest.TestCase):
    def test_four_warden_slots_are_not_equal_early_spending_orders(self):
        prompt = CORE_PERSONALITY.casefold()
        self.assertIn("четыре смотрителя по атрибутам", prompt)
        self.assertIn("четыре равные части", prompt)
        self.assertIn("одного доступного основного смотрителя", prompt)

    def test_player_recommendations_must_be_analyzed_against_catalogue_data(self):
        prompt = CORE_PERSONALITY.casefold()
        self.assertIn("полезное свидетельство для проверки", prompt)
        self.assertIn("локальную карточку героя", prompt)
        self.assertIn("сформулируй предварительный вердикт", prompt)

    def test_social_observation_is_not_forced_back_into_game_advice(self):
        prompt = CORE_PERSONALITY.casefold()
        self.assertIn("переключись вместе с ним", prompt)
        self.assertIn("не тащи его насильно обратно к билду", prompt)

    def test_personal_legend_hint_gets_a_natural_but_bounded_reply(self):
        prompt = build_system_prompt(egg_hint="Красивые глаза и лунный мотив.")
        self.assertIn("ответь именно на него", prompt)
        self.assertIn("не используй отстранённые штампы", prompt)
        self.assertIn("не даёт права утверждать факты о реальном человеке", prompt)

    def test_beauty_reactions_are_warm_without_inventing_eye_colour(self):
        phrases = PHRASES["polina_beauty"] + PHRASES["polina_eyes"]
        for phrase in phrases:
            lowered = phrase.casefold()
            self.assertNotIn("это уже про человека", lowered)
            self.assertNotIn("не знаю реального человека", lowered)
            self.assertNotIn("зелён", lowered)
            self.assertNotIn("изумруд", lowered)
        self.assertTrue(any("летописи" in phrase.casefold() for phrase in phrases))


class ConciseOutputRegressionTests(unittest.TestCase):
    def test_prompt_keeps_sources_internal_without_routine_attribution(self):
        prompt = build_system_prompt()
        self.assertIn("Не начинай ответ с «[Ноктюрн]»", prompt)
        self.assertIn("В обычных ответах не называй каналы и сайты", prompt)
        self.assertIn("Полный список можно открыть командой /sources", prompt)
        self.assertIn("«прогноз», «официально подтверждено», «не подтверждено» или «исторические данные»", prompt)
        self.assertNotIn("используй автоматически приложенный список материалов", prompt)
        contextual_prompt = build_system_prompt("Источник: external:dampirology\\nМатериал: прогноз рейтинга")
        self.assertIn("внутренний контекст для проверки фактов", contextual_prompt)
        self.assertNotIn("Указывай точное название материала", contextual_prompt)

    def test_nocturne_is_both_a_live_conversationalist_and_game_strategist(self):
        self.assertIn("человеческий смысл и естественно включись", CORE_PERSONALITY.casefold())
        self.assertIn("умеренный мат", CORE_PERSONALITY)
        self.assertIn("цену упущенной возможности", CORE_PERSONALITY.casefold())
        self.assertIn("Не изображай личный игровой аккаунт", CORE_PERSONALITY)

    def test_private_polinas_lore_is_not_in_the_shared_base_prompt(self):
        prompt = build_system_prompt()
        self.assertNotIn("@Poli_Mixa", prompt)
        self.assertNotIn("Её звали Полина", prompt)
        self.assertIn("только тогда, когда приложение явно передало разрешённую", prompt)
        owner_prompt = build_system_prompt(egg_hint="Некоторые воспоминания остаются со мной.")
        self.assertIn("СЕЙЧАС СРАБОТАЛ ОДИН КОНТЕКСТНЫЙ ОТГОЛОС", owner_prompt)

    def test_polina_reference_never_delays_practical_calculation(self):
        self.assertIn("сначала полностью реши", CORE_PERSONALITY)
        self.assertIn("Не задерживай расчёт вступлением", CORE_PERSONALITY)

    def test_historical_rows_can_be_summed_without_interpolation(self):
        self.assertIn("Запрет на интерполяцию не запрещает суммирование", CORE_PERSONALITY)
        self.assertIn("используй его итог и разбивку", CORE_PERSONALITY)

if __name__ == "__main__":
    unittest.main()
