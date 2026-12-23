import unittest

from nocturne.reactions import ContextReactionEngine, classify_context_reaction


class ContextReactionEngineTests(unittest.TestCase):
    def setUp(self):
        self.engine = ContextReactionEngine(
            chance=0.12,
            chat_cooldown_seconds=75,
            user_cooldown_seconds=180,
            hourly_limit=6,
        )

    def test_strong_context_signals_map_to_one_emoji(self):
        examples = {
            "Ахах, вот это угар 😂": ("laughter", "😂"),
            "Поздравляю, ты победил!": ("celebration", "🎉"),
            "Спасибо, очень помог!": ("gratitude", "❤️"),
            "Ничего себе, вот это поворот!": ("surprise", "😮"),
            "Круто получилось, огонь!": ("approval", "🔥"),
            "Интересно, не знал об этом.": ("curiosity", "🤔"),
        }
        for text, expected in examples.items():
            with self.subTest(text=text):
                self.assertEqual(classify_context_reaction(text), expected)

    def test_no_reaction_for_questions_neutral_or_serious_contexts(self):
        for text in (
            "Как у тебя дела?",
            "Сегодня обновили таблицу.",
            "Переживаю из-за развода, но спасибо за помощь.",
            "Врач назначил новые лекарства, ничего себе.",
            "Не получилось выиграть.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(classify_context_reaction(text))

    def test_probability_gate_and_cooldowns(self):
        first = self.engine.select(
            "Ахах, вот это смешно!",
            user_id=11,
            now=10_000,
            random_value=0.05,
        )
        self.assertIsNotNone(first)
        self.assertEqual(first.emoji, "😂")

        blocked_chat = self.engine.select(
            "Поздравляю, ты победил!",
            first.next_state,
            user_id=22,
            now=10_050,
            random_value=0.01,
        )
        self.assertIsNone(blocked_chat)

        allowed_after_chat_cooldown = self.engine.select(
            "Поздравляю, ты победил!",
            first.next_state,
            user_id=22,
            now=10_076,
            random_value=0.01,
        )
        self.assertIsNotNone(allowed_after_chat_cooldown)
        self.assertEqual(allowed_after_chat_cooldown.emoji, "🎉")

        self.assertIsNone(
            self.engine.select(
                "Спасибо, очень помог!",
                first.next_state,
                user_id=11,
                now=10_179,
                random_value=0.01,
            )
        )
        self.assertIsNone(
            self.engine.select(
                "Ахах, вот это угар!",
                user_id=33,
                now=10_200,
                random_value=0.20,
            )
        )


    def test_corrupted_persisted_timestamps_are_ignored_safely(self):
        state = {
            "context_reactions": {
                "chat_last_sent_at": "not-a-number",
                "sent_at": ["bad", None, 9_950],
                "participants": {"42": {"last_sent_at": "broken"}},
            }
        }
        selected = self.engine.select(
            "Круто!",
            state,
            user_id=42,
            now=10_000,
            random_value=0.01,
        )
        self.assertIsNotNone(selected)
        self.assertEqual(selected.emoji, "🔥")

    def test_hourly_limit_is_enforced(self):
        state = {}
        base = 100_000
        for index in range(6):
            selected = self.engine.select(
                "Круто!",
                state,
                user_id=index + 1,
                now=base + index * 80,
                random_value=0.01,
            )
            self.assertIsNotNone(selected)
            state = selected.next_state
        self.assertIsNone(
            self.engine.select(
                "Круто!",
                state,
                user_id=99,
                now=base + 6 * 80,
                random_value=0.01,
            )
        )


if __name__ == "__main__":
    unittest.main()
