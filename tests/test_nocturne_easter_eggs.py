import random
import unittest

from nocturne.easter_eggs import EasterEggEngine


class EasterEggTests(unittest.TestCase):
    def setUp(self):
        self.engine = EasterEggEngine(rng=random.Random(4), cooldown_seconds=60)

    def test_public_name_aliases_trigger_memory_when_owner_access_is_granted(self):
        for alias in ("Полина", "Банши", "Poison"):
            engine = EasterEggEngine(rng=random.Random(4), cooldown_seconds=60)
            result = engine.maybe_react(
                f"{alias} опять появилась в чате", now=1000, user_id=55, allow_personal_memory=True
            )
            self.assertIsNotNone(result, alias)
            self.assertEqual(result.category, "polina_name", alias)

    def test_account_handles_do_not_trigger_or_need_to_be_published(self):
        for handle in ("@Poli_Mixa", "Poli-Mixa", "polimixa", "@Poison_me", "Poison_me"):
            with self.subTest(handle=handle):
                result = self.engine.maybe_react(
                    f"{handle} опять появилась в чате", now=1000, user_id=55,
                    allow_personal_memory=True,
                )
                self.assertIsNone(result)

    def test_creator_banter_does_not_disclose_private_lore(self):
        result = self.engine.maybe_react("Ну Вася опять что-то придумал", now=1000, user_id=77)
        self.assertIsNotNone(result)
        self.assertNotIn("Полин", result.phrase)
        self.assertNotIn("девуш", result.phrase)

    def test_personal_trigger_is_disabled_by_default(self):
        self.assertIsNone(self.engine.maybe_react("Полина опять появилась", now=1000, user_id=55))

    def test_chat_state_never_has_global_polina_unlock(self):
        result = self.engine.maybe_react(
            "Полина опять появилась", now=1000, user_id=55, allow_personal_memory=True
        )
        self.assertIsNotNone(result)
        self.assertNotIn("polina_memory_unlocked", result.next_state)
        self.assertTrue(result.next_state["participants"]["55"]["memory_unlocked"])

    def test_direct_polina_trigger(self):
        result = self.engine.maybe_react("Полина опять появилась в чате", now=1000, user_id=55, allow_personal_memory=True)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_name")
        self.assertTrue(result.next_state["participants"]["55"]["memory_unlocked"])

    def test_polinas_old_and_new_telegram_aliases_trigger_the_same_memory(self):
        for index, alias in enumerate(("@Poison_me", "@Poli_Mixa")):
            with self.subTest(alias=alias):
                result = self.engine.maybe_react(
                    f"{alias} опять сменила имя пользователя",
                    now=1000 + index * 400,
                    user_id=77 + index,
                    allow_personal_memory=True,
                )
                self.assertIsNotNone(result)
                self.assertEqual(result.category, "polina_name")
                self.assertTrue(result.next_state["participants"][str(77 + index)]["memory_unlocked"])

    def test_green_eyes_need_recent_name_context(self):
        no_context = self.engine.maybe_react("У неё зелёные глаза", now=1000)
        self.assertIsNone(no_context)

        with_context = self.engine.maybe_react(
            "У неё зелёные глаза", state={"participants":{"unknown":{"memory_unlocked":True}}}, now=1000,
            allow_personal_memory=True
        )
        self.assertIsNotNone(with_context)
        self.assertEqual(with_context.category, "green_eyes")

    def test_polina_game_question_keeps_the_practical_intent(self):
        result = self.engine.maybe_react(
            "Полина, сколько крови нужно на уровень 350?", now=1000, user_id=77,
            allow_personal_memory=True
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_game")
        self.assertIn("Давай", result.phrase)

    def test_polya_greeting_gets_a_personal_reminiscence(self):
        result = self.engine.maybe_react(
            "Поля, как дела?", now=1000, user_id=77, allow_personal_memory=True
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
            state={"participants":{"77":{"memory_unlocked":True}}},
            now=1000,
            user_id=77,
            allow_personal_memory=True,
        )
        self.assertIsNotNone(memory)
        self.assertEqual(memory.category, "sweet_risk")

    def test_omut_reacts_to_prior_legend(self):
        result = self.engine.maybe_react(
            "А я в тебя как в омут вниз",
            ["Полина сегодня снова всех удивила"],
            state={"participants":{"unknown":{"memory_unlocked":True}}},
            now=1000,
            allow_personal_memory=True,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "omut")

    def test_plain_lowercase_field_does_not_trigger_polya_legend(self):
        result = self.engine.maybe_react("На поле у замка никого не было", now=1000)
        self.assertIsNone(result)

    def test_serious_context_disables_egg(self):
        result = self.engine.maybe_react(
            "Я переживаю из-за развода, Полина написала", now=1000,
            allow_personal_memory=True
        )
        self.assertIsNone(result)

    def test_cooldown_is_per_participant(self):
        first = self.engine.maybe_react("Поля, как дела?", now=1000, user_id=10, allow_personal_memory=True)
        self.assertIsNotNone(first)
        second = self.engine.maybe_react(
            "Полина", ["Поля"], first.next_state, now=1010, user_id=10, allow_personal_memory=True
        )
        self.assertIsNone(second)
        third = self.engine.maybe_react(
            "Полина", ["Поля"], first.next_state, now=1010, user_id=11, allow_personal_memory=True
        )
        self.assertIsNotNone(third)


if __name__ == "__main__":
    unittest.main()
