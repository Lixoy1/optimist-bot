import unittest

from nocturne.easter_eggs import EasterEggEngine, PHRASES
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

    def test_short_followups_do_not_repeat_the_previous_advice(self):
        prompt = CORE_PERSONALITY.casefold()
        self.assertIn("не пересказывай только что выданный совет", prompt)
        self.assertIn("ответь на эмоцию, шутку или новую мысль", prompt)

    def test_personal_legend_hint_gets_a_natural_but_bounded_reply(self):
        prompt = build_system_prompt(egg_hint="Красивые глаза и лунный мотив.")
        self.assertIn("ответь именно на него", prompt)
        self.assertIn("не используй отстранённые штампы", prompt)
        self.assertIn("не даёт права утверждать факты о реальном человеке", prompt)

    def test_beauty_reactions_use_green_eyes_as_a_fictional_motif(self):
        phrases = PHRASES["polina_beauty"] + PHRASES["polina_eyes"]
        for phrase in phrases:
            lowered = phrase.casefold()
            self.assertIn("зелён", lowered)
            self.assertIn("полин", lowered)
            self.assertIn("люб", lowered)
            self.assertNotIn("это уже про человека", lowered)
            self.assertNotIn("не знаю реального человека", lowered)
        self.assertTrue(any("летописи" in phrase.casefold() for phrase in phrases))


    def test_green_eyes_are_an_explicit_fictional_motif_not_a_biographical_claim(self):
        phrases = PHRASES["polina_green_eyes"]
        self.assertTrue(phrases)
        self.assertTrue(all("зелён" in phrase.casefold() for phrase in phrases))
        self.assertTrue(all("полин" in phrase.casefold() for phrase in phrases))
        self.assertTrue(all("люб" in phrase.casefold() for phrase in phrases))
        self.assertIn("зелёными глазами", CORE_PERSONALITY.casefold())
        self.assertIn("пусечка", CORE_PERSONALITY.casefold())
        prompt = build_system_prompt(egg_hint="Зелёные глаза и старая история.")
        self.assertIn("художественный мотив легенды", prompt)
        self.assertIn("не как проверенная биографическая деталь", prompt)

    def test_emotional_memory_keeps_love_without_return_pressure(self):
        for phrase in PHRASES["memory"]:
            lowered = phrase.casefold()
            self.assertIn("полин", lowered)
            self.assertIn("люб", lowered)
            self.assertNotIn("возвращайся", lowered)
            self.assertNotIn("вернись", lowered)
            self.assertNotIn("жди меня", lowered)


class PublicPolinaEasterEggTests(unittest.TestCase):
    def setUp(self):
        self.engine = EasterEggEngine(cooldown_seconds=60, global_cooldown_seconds=10)

    def react(self, text, *, history=None, state=None, user_id=101, now=1000):
        return self.engine.maybe_react(
            text, history=history or [], state=state or {},
            user_id=user_id, now=now,
        )

    def test_every_polinas_lore_variant_recalls_the_shared_love_story(self):
        categories = (
            "polina_playing", "polina_affect", "polina_praise", "polina_game", "polya_greeting",
            "polina_name", "polina_beauty", "polina_green_eyes", "polina_petname",
            "polina_moon", "omut", "polina_eyes", "memory", "sweet_risk", "dream",
        )
        for category in categories:
            for phrase in PHRASES[category]:
                with self.subTest(category=category, phrase=phrase):
                    lowered = phrase.casefold()
                    self.assertIn("полин", lowered)
                    self.assertTrue("люб" in lowered or "любов" in lowered)

    def test_public_polina_trigger_does_not_require_private_memory_flag(self):
        reaction = self.react("Полина")
        self.assertIsNotNone(reaction)
        self.assertEqual(reaction.category, "polina_name")
        self.assertIn("люб", reaction.phrase.casefold())
        self.assertTrue(reaction.next_state.get("public_polina_lore_active"))
        participant = reaction.next_state["participants"]["101"]
        self.assertNotIn("memory_unlocked", participant)

    def test_playing_in_game_is_not_misrouted_to_blood_or_resources(self):
        reaction = self.react("Полина играет в игру")
        self.assertIsNotNone(reaction)
        self.assertEqual(reaction.category, "polina_playing")
        self.assertNotIn("кров", reaction.phrase.casefold())

    def test_direct_question_about_whether_polina_affects_nocturne_has_own_reply(self):
        reaction = self.react("Полина тебя цепляет?")
        self.assertIsNotNone(reaction)
        self.assertEqual(reaction.category, "polina_affect")
        self.assertTrue(any(word in reaction.phrase.casefold() for word in ("люб", "цепля", "не пустое")))

    def test_name_aliases_are_recognized_without_private_memory(self):
        aliases = (
            "Полиночка", "Полечка", "Полинчик", "Полюшка",
            "Банши", "Баньши", "Бэнши", "Banshee", "Poison",
        )
        for alias in aliases:
            with self.subTest(alias=alias):
                reaction = self.react(alias, now=1000)
                self.assertIsNotNone(reaction)
                self.assertEqual(reaction.category, "polina_name")

    def test_polya_address_and_non_name_field_are_distinguished(self):
        greeting = self.react("Поля, привет")
        self.assertIsNotNone(greeting)
        self.assertEqual(greeting.category, "polya_greeting")
        self.assertIsNone(self.react("На поле выросли цветы"))

    def test_moon_and_omut_have_distinct_lore_reactions(self):
        moon = self.react("Луна")
        omut = self.react("Омут")
        self.assertIsNotNone(moon)
        self.assertIsNotNone(omut)
        self.assertEqual(moon.category, "polina_moon")
        self.assertEqual(omut.category, "omut")

    def test_public_lore_continues_for_another_participant_without_private_data(self):
        first = self.react("Полина", user_id=101)
        second = self.react(
            "Мне снова приснилась эта история",
            state=first.next_state,
            user_id=202,
            now=1001,
        )
        self.assertIsNotNone(second)
        self.assertEqual(second.category, "dream")
        self.assertNotIn("memory_unlocked", second.next_state["participants"]["202"])

    def test_practical_game_question_keeps_its_game_category(self):
        reaction = self.react("Полина, сколько крови нужно на следующий уровень?")
        self.assertIsNotNone(reaction)
        self.assertEqual(reaction.category, "polina_game")

    def test_serious_personal_messages_suppress_the_easter_egg(self):
        self.assertIsNone(self.react("Полина умерла, мне очень тяжело"))


class ConciseOutputRegressionTests(unittest.TestCase):
    def test_prompt_keeps_sources_internal_without_routine_attribution(self):
        prompt = build_system_prompt()
        self.assertIn("Не начинай ответ с «[Ноктюрн]»", prompt)
        self.assertIn("Не вставляй ссылки, названия файлов, каналов, авторов, источников", prompt)
        self.assertIn("Полный список можно открыть командой /sources", prompt)
        self.assertIn("«прогноз», «официально подтверждено», «не подтверждено» или «исторические данные»", prompt)
        self.assertNotIn("используй автоматически приложенный список материалов", prompt)
        contextual_prompt = build_system_prompt("Источник: external:dampirology\\nМатериал: прогноз рейтинга")
        self.assertIn("внутренний контекст для проверки фактов", contextual_prompt)
        self.assertNotIn("Указывай точное название материала", contextual_prompt)
        self.assertIn("опытный игрок", CORE_PERSONALITY.casefold())
        self.assertIn("накопил знания об игре", CORE_PERSONALITY.casefold())
        self.assertNotIn("по собранным гайдам сообщества", CORE_PERSONALITY.casefold())
        self.assertIn("в архивном сообщении указано", CORE_PERSONALITY.casefold())

    def test_nocturne_is_both_a_live_conversationalist_and_game_strategist(self):
        self.assertIn("человеческий смысл и естественно включись", CORE_PERSONALITY.casefold())
        self.assertIn("умеренный мат", CORE_PERSONALITY)
        self.assertIn("цену упущенной возможности", CORE_PERSONALITY.casefold())
        self.assertIn("Не изображай личный игровой аккаунт", CORE_PERSONALITY)

    def test_public_polinas_legend_is_shared_but_private_chronicle_is_not(self):
        prompt = build_system_prompt()
        self.assertIn("когда-то знал", prompt)
        self.assertIn("не нужны флаг приватной памяти", prompt)
        self.assertIn("приватную хронику", prompt)
        self.assertNotIn("@Poli_Mixa", prompt)
        self.assertNotIn("Её звали Полина", prompt)
        self.assertIn("только если приложение явно передало", prompt)
        owner_prompt = build_system_prompt(egg_hint="Некоторые воспоминания остаются со мной.")
        self.assertIn("СЕЙЧАС СРАБОТАЛ ОДИН КОНТЕКСТНЫЙ ОТГОЛОС", owner_prompt)

    def test_polina_reference_never_delays_practical_calculation(self):
        self.assertIn("сначала полностью реши", CORE_PERSONALITY)
        self.assertIn("Не задерживай расчёт вступлением", CORE_PERSONALITY)

    def test_historical_rows_can_be_summed_without_interpolation(self):
        self.assertIn("Запрет на интерполяцию не запрещает суммирование", CORE_PERSONALITY)
        self.assertIn("используй его итог и разбивку", CORE_PERSONALITY)

    def test_complex_game_answers_are_complete_and_not_limited_to_three_bullets(self):
        prompt = CORE_PERSONALITY.casefold()
        self.assertIn("не ограничивай сложный ответ тремя пунктами", prompt)
        self.assertIn("заканчивай мысль и шаг", prompt)
        self.assertIn("порядок действий", prompt)


if __name__ == "__main__":
    unittest.main()
