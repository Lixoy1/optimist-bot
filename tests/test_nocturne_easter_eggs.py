import random
import unittest

from nocturne.easter_eggs import EasterEggEngine


class EasterEggTests(unittest.TestCase):
    def setUp(self):
        self.engine = EasterEggEngine(rng=random.Random(4), cooldown_seconds=60)

    def test_direct_polina_trigger(self):
        result = self.engine.maybe_react("Полина опять появилась в чате", now=1000)
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "name")
        self.assertIn("active_until", result.next_state)

    def test_green_eyes_need_recent_name_context(self):
        no_context = self.engine.maybe_react("У неё зелёные глаза", now=1000)
        self.assertIsNone(no_context)

        with_context = self.engine.maybe_react(
            "У неё зелёные глаза", ["Вчера говорили о Полине"], now=1000
        )
        self.assertIsNotNone(with_context)
        self.assertEqual(with_context.category, "green_eyes")

    def test_omut_reacts_to_prior_legend(self):
        result = self.engine.maybe_react(
            "А я в тебя как в омут вниз",
            ["Полина сегодня снова всех удивила"],
            now=1000,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.category, "depth")

    def test_plain_lowercase_field_does_not_trigger_polya_legend(self):
        result = self.engine.maybe_react("На поле у замка никого не было", now=1000)
        self.assertIsNone(result)

    def test_serious_context_disables_egg(self):
        result = self.engine.maybe_react(
            "Я переживаю из-за развода, Полина написала", now=1000
        )
        self.assertIsNone(result)

    def test_cooldown_prevents_repetition(self):
        first = self.engine.maybe_react("Поля", now=1000)
        self.assertIsNotNone(first)
        second = self.engine.maybe_react("Полина", ["Поля"], first.next_state, now=1010)
        self.assertIsNone(second)


if __name__ == "__main__":
    unittest.main()
