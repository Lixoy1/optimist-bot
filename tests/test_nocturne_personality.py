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


if __name__ == "__main__":
    unittest.main()
