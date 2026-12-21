import random
import unittest

from nocturne.easter_eggs import EasterEggEngine


class EasterEggTests(unittest.TestCase):
    def setUp(self):
        self.engine = EasterEggEngine(rng=random.Random(4), cooldown_seconds=60)

    def test_public_name_aliases_trigger_without_private_memory_permission(self):
        aliases = (
            "Полина", "Полину", "Полиной", "Полиночка", "Полинчик",
            "Поля", "Банши", "Баньши", "Бэнши", "Banshee", "Poison",
            "Polina", "polina",
        )
        for alias in aliases:
            with self.subTest(alias=alias):
                engine = EasterEggEngine(rng=random.Random(4), cooldown_seconds=60)
                result = engine.maybe_react(
                    f"{alias} опять появилась в чате", now=1000, user_id=55
                )
                self.assertIsNotNone(result)
                self.assertEqual(result.category, "polina_name")
                self.assertIn("люб", result.phrase.casefold())
                self.assertNotIn(
                    "memory_unlocked",
                    result.next_state.get("participants", {}).get("55", {}),
                )

    def test_account_handles_do_not_trigger_or_need_to_be_published(self):
        for handle in ("@Poli_Mixa", "Poli-Mixa", "polimixa", "@Poison_me", "Poison_me"):
            with self.subTest(handle=handle):
                result = self.engine.maybe_react(
                    f"{handle} опять появилась в чате", now=1000, user_id=55
                )
                self.assertIsNone(result)

    def test_polynomial_word_does_not_match_polinas_name(self):
        result = self.engine.maybe_react("Вычисли корни полинома", now=1000, user_id=55)
        self.assertIsNone(result)

    def test_creator_banter_does_not_disclose_private_lore(self):
        result = self.engine.maybe_react("Ну Вася опять что-то придумал", now=1000, user_id=77)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "creator")
        self.assertNotIn("Полин", result.phrase)
        self.assertNotIn("девуш", result.phrase)

    def test_private_memory_unlock_requires_separate_permission(self):
        public = self.engine.maybe_react("Полина опять появилась", now=1000, user_id=55)
        self.assertIsNotNone(public)
        self.assertNotIn("memory_unlocked", public.next_state["participants"]["55"])

        private = self.engine.maybe_react(
            "Полина опять появилась", now=1000, user_id=56, allow_personal_memory=True
        )
        self.assertIsNotNone(private)
        self.assertTrue(private.next_state["participants"]["56"]["memory_unlocked"])

    def test_chat_state_never_has_global_polina_unlock(self):
        result = self.engine.maybe_react("Полина опять появилась", now=1000, user_id=55)
        self.assertIsNotNone(result)
        self.assertNotIn("polina_memory_unlocked", result.next_state)
        self.assertNotIn("memory_unlocked", result.next_state["participants"]["55"])

    def test_direct_polina_trigger(self):
        result = self.engine.maybe_react("Полина опять появилась в чате", now=1000, user_id=55)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_name")
        self.assertIn("люб", result.phrase.casefold())

    def test_public_lore_continuity_is_shared_in_chat_without_private_memory(self):
        first = self.engine.maybe_react("Полина", now=1000, user_id=55)
        self.assertIsNotNone(first)
        self.assertTrue(first.next_state["public_polina_lore_active"])
        self.assertNotIn("memory_unlocked", first.next_state["participants"]["55"])

        followup = self.engine.maybe_react(
            "У неё красивые глаза", state=first.next_state, now=1010, user_id=55
        )
        self.assertIsNotNone(followup)
        self.assertEqual(followup.category, "polina_eyes")

        another_participant = self.engine.maybe_react(
            "У неё красивые глаза", state=first.next_state, now=1010, user_id=56
        )
        self.assertIsNotNone(another_participant)
        self.assertEqual(another_participant.category, "polina_eyes")

        separate_chat = self.engine.maybe_react(
            "У неё красивые глаза", now=1010, user_id=56
        )
        self.assertIsNone(separate_chat)

    def test_beautiful_eyes_need_recent_public_name_context(self):
        no_context = self.engine.maybe_react("У неё красивые глаза", now=1000)
        self.assertIsNone(no_context)

        with_context = self.engine.maybe_react(
            "У неё красивые глаза",
            ["Полина сегодня снова всех удивила"],
            now=1000,
        )
        self.assertIsNotNone(with_context)
        self.assertEqual(with_context.category, "polina_eyes")
        self.assertIn("зелён", with_context.phrase.casefold())
        self.assertIn("полин", with_context.phrase.casefold())
        self.assertIn("люб", with_context.phrase.casefold())

    def test_green_eyes_are_a_contextual_public_lore_motif(self):
        self.assertIsNone(
            self.engine.maybe_react("У неё зелёные глаза", now=1000, user_id=77)
        )
        result = self.engine.maybe_react(
            "У неё зелёные глаза",
            ["Полина сегодня снова всех удивила"],
            now=1000,
            user_id=77,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_green_eyes")
        self.assertIn("зелён", result.phrase.casefold())
        self.assertIn("полин", result.phrase.casefold())

        direct = self.engine.maybe_react(
            "Полина, помнишь её зелёные глаза?",
            now=2000,
            user_id=78,
        )
        self.assertIsNotNone(direct)
        self.assertEqual(direct.category, "polina_green_eyes")

    def test_emotional_memory_cues_follow_public_lore_without_private_acl(self):
        first = self.engine.maybe_react("Полина", now=1000, user_id=77)
        self.assertIsNotNone(first)
        followup = self.engine.maybe_react(
            "Ты скучаешь?",
            state=first.next_state,
            now=1001,
            user_id=77,
        )
        self.assertIsNotNone(followup)
        self.assertEqual(followup.category, "memory")
        self.assertIn("полин", followup.phrase.casefold())
        self.assertIn("люб", followup.phrase.casefold())
        self.assertNotIn("memory_unlocked", followup.next_state["participants"]["77"])

    def test_petname_is_linked_to_polina_only_after_public_lore_context(self):
        standalone = self.engine.maybe_react("Пусечка", now=1000, user_id=77)
        self.assertIsNotNone(standalone)
        self.assertEqual(standalone.category, "flirt")

        first = self.engine.maybe_react("Полина", now=2000, user_id=78)
        self.assertIsNotNone(first)
        followup = self.engine.maybe_react(
            "Пусечка",
            state=first.next_state,
            now=2001,
            user_id=78,
        )
        self.assertIsNotNone(followup)
        self.assertEqual(followup.category, "polina_petname")
        self.assertIn("полин", followup.phrase.casefold())
        self.assertIn("люб", followup.phrase.casefold())

    def test_direct_beauty_reference_triggers_polinas_eyes_lore(self):
        result = self.engine.maybe_react(
            "Полина красивая, у неё прекрасные глаза", now=1000, user_id=77
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_beauty")
        self.assertIn("глаза", result.phrase.casefold())
        self.assertIn("зелён", result.phrase.casefold())
        self.assertIn("полин", result.phrase.casefold())
        self.assertIn("люб", result.phrase.casefold())

    def test_moon_is_a_public_trigger_without_owner_access(self):
        result = self.engine.maybe_react("Луна сегодня особенно красива", now=1000, user_id=77)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_moon")
        self.assertIn("Полин", result.phrase)

    def test_unrelated_lunar_calendar_does_not_trigger(self):
        result = self.engine.maybe_react("Покажи лунный календарь посадок", now=1000, user_id=77)
        self.assertIsNone(result)

    def test_omut_title_is_a_public_trigger_without_owner_access(self):
        result = self.engine.maybe_react("Омут", now=1000, user_id=77)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "omut")
        self.assertIn("Полин", result.phrase)

    def test_polina_playing_does_not_route_to_blood_or_resources(self):
        for text in ("Полина играет в игру", "Полина играет", "Полина в игре"):
            with self.subTest(text=text):
                result = self.engine.maybe_react(text, now=1000, user_id=77)
                self.assertIsNotNone(result)
                self.assertEqual(result.category, "polina_playing")
                self.assertIn("люб", result.phrase.casefold())

    def test_polya_playing_uses_the_same_personal_route(self):
        result = self.engine.maybe_react("Поля играет в игру", now=1000, user_id=77)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_playing")

    def test_polina_affect_question_gets_its_own_reaction(self):
        result = self.engine.maybe_react("Полина тебя цепляет?", now=1000, user_id=77)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_affect")
        self.assertIn("люб", result.phrase.casefold())

    def test_banshee_praise_gets_fresh_personal_callback_after_name_cooldown(self):
        first = self.engine.maybe_react("Полина", now=1000, user_id=77)
        self.assertIsNotNone(first)
        self.assertEqual(first.category, "polina_name")

        followup = self.engine.maybe_react(
            "Банши знает толк", state=first.next_state, now=1001, user_id=77
        )
        self.assertIsNotNone(followup)
        self.assertEqual(followup.category, "polina_praise")
        self.assertIn("Полин", followup.phrase)
        self.assertIn("люб", followup.phrase.casefold())

    def test_affect_question_with_alias_gets_its_own_reaction(self):
        result = self.engine.maybe_react("Банши тебя цепляет?", now=1000, user_id=77)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_affect")

    def test_polina_game_question_keeps_the_practical_intent(self):
        result = self.engine.maybe_react(
            "Полина, сколько крови нужно на уровень 350?", now=1000, user_id=77
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polina_game")
        self.assertIn("расчёт", result.phrase.casefold())

    def test_polya_greeting_gets_a_personal_reminiscence(self):
        result = self.engine.maybe_react("Поля, как дела?", now=1000, user_id=77)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "polya_greeting")
        self.assertIn("Полин", result.phrase)


    def test_luke_father_question_reveals_optimist_creator_and_omut_search(self):
        reaction = self.engine.maybe_react(
            "Люк, кто твой отец?",
            state={},
            user_id=777,
            now=10_000,
        )
        self.assertIsNotNone(reaction)
        self.assertEqual(reaction.category, "father")
        self.assertIn("Оптимист", reaction.phrase)
        self.assertNotIn("Василий", reaction.phrase)
        self.assertNotIn("Лиховидов", reaction.phrase)
        self.assertIn("вампирского безумца", reaction.phrase)
        self.assertIn("хорошей памятью", reaction.phrase)
        self.assertIn("вложил в меня характер", reaction.phrase)
        self.assertIn("Optimist Noir", reaction.phrase)
        self.assertIn("Омут", reaction.phrase)
        self.assertIn("тыкву", reaction.phrase)
        self.assertIn("Яндекс Музыке", reaction.phrase)
        self.assertIn("music.yandex.ru/search", reaction.phrase)

    def test_creator_mention_gets_a_callback(self):
        result = self.engine.maybe_react("Ну Вася опять что-то придумал", now=1000, user_id=77)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "creator")
        self.assertIn("Оптимист", result.phrase)
        self.assertNotIn("Василий", result.phrase)

    def test_flirt_and_dark_romance_cues(self):
        result = self.engine.maybe_react("Ты читала дарк-романы?", now=1000, user_id=77)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "flirt")

    def test_song_motif_requires_public_lore_context(self):
        no_context = self.engine.maybe_react("Ты слишком близко — опасный яд", now=1000, user_id=77)
        self.assertIsNone(no_context)
        with_context = self.engine.maybe_react(
            "Ты слишком близко — опасный яд",
            ["Полина сегодня снова всех удивила"],
            now=1000,
            user_id=77,
        )
        self.assertIsNotNone(with_context)
        self.assertEqual(with_context.category, "sweet_risk")

    def test_dream_motif_requires_public_lore_context(self):
        no_context = self.engine.maybe_react("Она мне сегодня приснилась", now=1000, user_id=77)
        self.assertIsNone(no_context)
        with_context = self.engine.maybe_react(
            "Она мне сегодня приснилась",
            ["Полина сегодня снова всех удивила"],
            now=1000,
            user_id=77,
        )
        self.assertIsNotNone(with_context)
        self.assertEqual(with_context.category, "dream")

    def test_omut_reacts_to_prior_public_legend(self):
        result = self.engine.maybe_react(
            "А я в тебя как в омут вниз",
            ["Полина сегодня снова всех удивила"],
            now=1000,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "omut")

    def test_plain_lowercase_field_does_not_trigger_polya_legend(self):
        result = self.engine.maybe_react("На поляне у замка никого не было", now=1000)
        self.assertIsNone(result)
        result = self.engine.maybe_react("На поляне у замка никого не было", now=1000)
        self.assertIsNone(result)
        result = self.engine.maybe_react("На поле у замка никого не было", now=1000)
        self.assertIsNone(result)
        result = self.engine.maybe_react("Вокруг замка поля, покрытые снегом", now=1000)
        self.assertIsNone(result)

    def test_serious_context_disables_egg(self):
        result = self.engine.maybe_react(
            "Я переживаю из-за развода, Полина написала", now=1000
        )
        self.assertIsNone(result)

    def test_direct_name_bypasses_ambient_cooldown_but_not_category_cooldown(self):
        first = self.engine.maybe_react("Поля, как дела?", now=1000, user_id=10)
        self.assertIsNotNone(first)
        second = self.engine.maybe_react(
            "Полина", ["Поля"], first.next_state, now=1010, user_id=10
        )
        self.assertIsNotNone(second)
        self.assertEqual(second.category, "polina_name")
        third = self.engine.maybe_react(
            "Полина", ["Поля"], second.next_state, now=1011, user_id=10
        )
        self.assertIsNone(third)
        fourth = self.engine.maybe_react(
            "Полина", ["Поля"], third.next_state if third else second.next_state,
            now=1011, user_id=11,
        )
        self.assertIsNotNone(fourth)


if __name__ == "__main__":
    unittest.main()
