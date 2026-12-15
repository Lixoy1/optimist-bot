import random
import unittest

from nocturne.easter_eggs import EasterEggEngine


class EasterEggTests(unittest.TestCase):
    def setUp(self):
        self.engine = EasterEggEngine(rng=random.Random(4), cooldown_seconds=60)

    def test_polina_current_telegram_handle_triggers_memory(self):
        for handle in ("@Poli_Mixa", "Poli-Mixa", "polimixa"):
            engine = EasterEggEngine(rng=random.Random(4), cooldown_seconds=60)
            result = engine.maybe_react(
                f"{handle} опять появилась в чате", now=1000
            )
            self.assertIsNotNone(result, handle)
            self.assertEqual(result.category, "polina_name", handle)

    def test_direct_polina_trigger(self):
        result = self.engine.maybe_react("Полина опять появилась в чате", now=1000)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_name")
        self.assertTrue(result.next_state["polina_memory_unlocked"])

    def test_polinas_old_and_new_telegram_aliases_trigger_the_same_memory(self):
        for index, alias in enumerate(("@Poison_me", "@Poli_Mixa")):
            with self.subTest(alias=alias):
                result = self.engine.maybe_react(
                    f"{alias} опять сменила имя пользователя",
                    now=1000 + index * 400,
                    user_id=77 + index,
                )
                self.assertIsNotNone(result)
                self.assertEqual(result.category, "polina_name")
                self.assertTrue(result.next_state["polina_memory_unlocked"])

    def test_green_eyes_need_recent_name_context(self):
        no_context = self.engine.maybe_react("У неё зелёные глаза", now=1000)
        self.assertIsNone(no_context)

        with_context = self.engine.maybe_react(
            "У неё зелёные глаза", ["Вчера говорили о Полине"], now=1000
        )
        self.assertIsNotNone(with_context)
        self.assertEqual(with_context.category, "green_eyes")

    def test_polina_game_question_keeps_the_practical_intent(self):
        result = self.engine.maybe_react(
            "Полина, сколько крови нужно на уровень 350?", now=1000, user_id=77
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_game")
        self.assertIn("Давай", result.phrase)

    def test_polya_greeting_gets_a_personal_reminiscence(self):
        result = self.engine.maybe_react(
            "Поля, как дела?", now=1000, user_id=77
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polya_greeting")

    def test_creator_mention_gets_a_callback(self):
        result = self.engine.maybe_react(
            "Ну Вася опять что-то придумал", now=1000, user_id=77
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "creator")

    def test_flirt_and_dark_romance_cues(self):
        result = self.engine.maybe_react(
            "Ты читала дарк-романы?", now=1000, user_id=77
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "flirt")

    def test_song_lyric_cue_requires_unlocked_memory(self):
        no_memory = self.engine.maybe_react("Ты слишком близко — опасный яд", now=1000, user_id=77)
        self.assertIsNone(no_memory)
        memory = self.engine.maybe_react(
            "Ты слишком близко — опасный яд",
            state={"polina_memory_unlocked": True},
            now=1000,
            user_id=77,
        )
        self.assertIsNotNone(memory)
        self.assertEqual(memory.category, "sweet_risk")

    def test_omut_reacts_to_prior_legend(self):
        result = self.engine.maybe_react(
            "А я в тебя как в омут вниз",
            ["Полина сегодня снова всех удивила"],
            now=1000,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "omut")

    def test_plain_lowercase_field_does_not_trigger_polya_legend(self):
        result = self.engine.maybe_react("На поле у замка никого не было", now=1000)
        self.assertIsNone(result)

    def test_serious_context_disables_egg(self):
        result = self.engine.maybe_react(
            "Я переживаю из-за развода, Полина написала", now=1000
        )
        self.assertIsNone(result)

    def test_cooldown_is_per_participant(self):
        first = self.engine.maybe_react("Поля, как дела?", now=1000, user_id=10)
        self.assertIsNotNone(first)
        second = self.engine.maybe_react(
            "Полина", ["Поля"], first.next_state, now=1010, user_id=10
        )
        self.assertIsNone(second)
        third = self.engine.maybe_react(
            "Полина", ["Поля"], first.next_state, now=1010, user_id=11
        )
        self.assertIsNotNone(third)


if __name__ == "__main__":
    unittest.main()
