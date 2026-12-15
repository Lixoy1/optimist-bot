import json
import tempfile
import unittest
from pathlib import Path

from nocturne.game.calculator import (
    GameCalculator,
    calc_achievable_exp_talent_points,
    calc_bag_points,
    calc_guild_exp,
)


class CalculatorTests(unittest.TestCase):
    def test_guild_donations_are_limited_by_days_and_large_first(self):
        result = calc_guild_exp(
            {4005: 1, 4002: 3, 4821: 5},
            donation_days=2,
        )
        self.assertEqual(result["total_exp"], 1300)
        donations = {row["item_id"]: row for row in result["items"]}
        self.assertEqual(donations[4005]["counted"], 1)
        self.assertEqual(donations[4002]["counted"], 1)
        self.assertEqual(donations[4002]["unused"], 2)

    def test_intimacy_points_keep_minimum_expected_and_maximum(self):
        result = calc_bag_points({4230: 2, 4211: 3}, [4230, 4211])
        self.assertEqual(result["minimum"], 11)
        self.assertEqual(result["expected"], 23)
        self.assertEqual(result["maximum"], 103)

    def test_talent_experience_uses_bounded_subset_sum(self):
        warden = {
            "talents": [
                {"stars": 2},
                {"stars": 4},
            ]
        }
        self.assertEqual(calc_achievable_exp_talent_points(warden, 2, 1000), 4)
        self.assertEqual(calc_achievable_exp_talent_points(warden, 2, 1200), 6)

    def test_exact_blood_observation_overrides_workbook_estimate(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "blood_costs.json"
            path.write_text(json.dumps({
                "exact_api_observations": {"350": 624596836},
                "historical_workbook_estimates": {"350": 574147920},
            }), encoding="utf-8")
            calculator = GameCalculator(Path(temp), knowledge=None)
            result = calculator.blood_cost(350)
            self.assertEqual(result["cost"], 624596836)
            self.assertEqual(result["confidence"], "exact_api_observation")

    def test_natural_question_gets_only_explicit_verified_cost(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "blood_costs.json"
            path.write_text(json.dumps({
                "exact_api_observations": {"350": 624596836},
                "historical_workbook_estimates": {"351": 823114817},
            }), encoding="utf-8")
            calculator = GameCalculator(Path(temp), knowledge=None)
            context = calculator.context_for_question("Сколько крови нужно на уровень 350?")
            self.assertIn("624596836", context)
            self.assertIn("точное наблюдение API", context)
            self.assertEqual(calculator.context_for_question("Сколько крови на неизвестном уровне?"), "")

    def test_unknown_blood_cost_is_not_interpolated(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "blood_costs.json"
            path.write_text(json.dumps({
                "exact_api_observations": {"350": 624596836},
                "historical_workbook_estimates": {"351": 823114817},
            }), encoding="utf-8")
            calculator = GameCalculator(Path(temp), knowledge=None)
            self.assertIsNone(calculator.blood_cost(352))


if __name__ == "__main__":
    unittest.main()
