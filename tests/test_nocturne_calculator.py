import json
import tempfile
import unittest
from pathlib import Path

from nocturne.game.calculator import (
    GameCalculator,
    build_presence_curves_map,
    calc_aura_percent,
    calc_presence_percents,
    calc_achievable_exp_talent_points,
    calc_bag_points,
    calc_guild_exp,
    calc_warden_power_estimate,
)


class CalculatorTests(unittest.TestCase):
    def test_warden_power_estimate_uses_separate_talent_and_book_inputs(self):
        result = calc_warden_power_estimate(
            warden_level=100,
            total_strength_talents=20,
            strength_book_bonus=400,
        )
        self.assertEqual(result["talent_component"], 40000)
        self.assertEqual(result["book_component"], 2000)
        self.assertEqual(result["estimated_power"], 42000)
        self.assertEqual(result["rounded_power"], 42000)
        self.assertEqual(result["model"], "community_guide_estimate")

    def test_warden_power_estimate_rejects_negative_inputs(self):
        with self.assertRaises(ValueError):
            calc_warden_power_estimate(100, -1, 400)
        with self.assertRaises(ValueError):
            calc_warden_power_estimate(100, 20, -1)

    def test_power_calculator_command_returns_a_community_estimate(self):
        with tempfile.TemporaryDirectory() as temp:
            calculator = GameCalculator(Path(temp), knowledge=None)
            answer = calculator.execute([
                "мощь", "уровень=100", "множители_талантов_силы=20",
                "бонус_книг_силы=400",
            ])
            self.assertIn("Оценка Боевой мощи Смотрителя", answer)
            self.assertIn("Итоговая оценка: 42 000", answer)
            self.assertIn("рабочей модели сообщества", answer)
            self.assertNotIn("не подтверждено разработчиком", answer)


    def test_power_calculator_accepts_decimal_talent_and_book_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            calculator = GameCalculator(Path(temp), knowledge=None)
            answer = calculator.execute([
                "power",
                "level=100",
                "strength_talents=20.5",
                "book_bonus=400.5",
            ])
            self.assertIn("20.5", answer)
            self.assertIn("400.5", answer)
            self.assertIn("Оценка Боевой мощи Смотрителя", answer)

    def test_power_calculator_rejects_fractional_warden_level(self):
        with self.assertRaisesRegex(ValueError, "целым числом"):
            calc_warden_power_estimate(100.5, 20, 400)

        with tempfile.TemporaryDirectory() as temp:
            calculator = GameCalculator(Path(temp), knowledge=None)
            answer = calculator.execute([
                "power",
                "level=100.5",
                "strength_talents=20",
                "book_bonus=400",
            ])
            self.assertIn("целым числом", answer)

    def test_item_count_calculator_rejects_fractional_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            calculator = GameCalculator(Path(temp), knowledge=None)
            answer = calculator.execute(["intimacy", "4211=1.5"])
            self.assertIn("должно быть целым числом", answer)

    def test_natural_power_question_uses_named_formula_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            calculator = GameCalculator(Path(temp), knowledge=None)
            context = calculator.context_for_question(
                "Посчитай Боевую мощь: уровень 100, сумма множителей талантов Силы 20, бонус книг Силы 400"
            )
            self.assertIn("Итоговая оценка: 42 000", context)
            self.assertIn("Множители талантов Силы", context)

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


    def test_aura_calculation_returns_unknown_when_required_source_values_are_missing(self):
        self.assertIsNone(calc_aura_percent({"aura_type": "not_updatable"}, 10))
        self.assertIsNone(calc_aura_percent({"start_percent": 5}, 10))
        self.assertEqual(
            calc_aura_percent({"aura_type": "not_updatable", "start_percent": 0}, 10),
            0.0,
        )
        self.assertIsNone(calc_aura_percent({
            "start_percent": 5, "min_lvl": 1, "max_lvl": 10,
        }, 5))

    def test_presence_curve_missing_level_or_attribute_is_unknown_not_zero(self):
        presence = {
            "presence_type": "updatable", "level_curve": "main",
            "min_lvl": 1, "max_lvl": 10,
        }
        self.assertIsNone(calc_presence_percents(presence, 5, {}))
        self.assertIsNone(calc_presence_percents(
            presence, 5, build_presence_curves_map([{
                "curve": "main", "lvl": 5, "strength_percent": 1.5,
                "allure_percent": 0, "intellect_percent": 0,
            }]),
        ))

    def test_presence_curve_preserves_explicit_zero_values(self):
        presence = {
            "presence_type": "updatable", "level_curve": "main",
            "min_lvl": 1, "max_lvl": 10,
        }
        result = calc_presence_percents(
            presence, 5, build_presence_curves_map([{
                "curve": "main", "lvl": 5, "strength_percent": 1.5,
                "allure_percent": 0, "intellect_percent": 0, "spirit_percent": 0,
            }]),
        )
        self.assertEqual(result, {
            "strength": 1.5, "allure": 0.0, "intellect": 0.0, "spirit": 0.0,
        })

    def test_aura_and_presence_reject_fractional_levels(self):
        self.assertIsNone(calc_aura_percent({
            "aura_type": "not_updatable", "start_percent": 10,
        }, 10.5))
        self.assertIsNone(calc_presence_percents({
            "presence_type": "fixed", "start_percent": 1,
            "upgrade_percent_step": [0.5],
        }, 10.5, {}))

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

    def test_blood_range_sums_all_transitions_from_start_up_to_target(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "blood_costs.json"
            values = {
                "143": 1056594,
                "144": 1075496,
                "145": 1094597,
                "146": 1113897,
                "147": 1133395,
                "148": 1153092,
                "149": 1172987,
            }
            path.write_text(json.dumps({
                "exact_api_observations": {},
                "historical_workbook_estimates": values,
            }), encoding="utf-8")
            calculator = GameCalculator(Path(temp), knowledge=None)
            result = calculator.blood_cost_range(143, 150)

            self.assertTrue(result["complete"])
            self.assertEqual(len(result["steps"]), 7)
            self.assertEqual(result["total_cost"], 7800058)
            self.assertEqual(result["confidence_counts"]["historical_workbook_estimate"], 7)

    def test_blood_range_prefers_exact_observation_and_excludes_target_level(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "blood_costs.json"
            path.write_text(json.dumps({
                "exact_api_observations": {"143": 1000},
                "historical_workbook_estimates": {"143": 900, "144": 2000, "145": 3000},
            }), encoding="utf-8")
            calculator = GameCalculator(Path(temp), knowledge=None)
            result = calculator.blood_cost_range(143, 145)

            self.assertEqual(result["total_cost"], 3000)
            self.assertEqual([step["level"] for step in result["steps"]], [143, 144])
            self.assertEqual(result["confidence_counts"]["exact_api_observation"], 1)
            self.assertEqual(result["confidence_counts"]["historical_workbook_estimate"], 1)

    def test_natural_range_question_includes_deterministic_total(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "blood_costs.json"
            values = {
                "143": 1056594,
                "144": 1075496,
                "145": 1094597,
                "146": 1113897,
                "147": 1133395,
                "148": 1153092,
                "149": 1172987,
            }
            path.write_text(json.dumps({
                "exact_api_observations": {},
                "historical_workbook_estimates": values,
            }), encoding="utf-8")
            calculator = GameCalculator(Path(temp), knowledge=None)
            context = calculator.context_for_question(
                "Сколько крови нужно Кармилле с 143 до 150?"
            )

            self.assertIn("ИТОГО 7 800 058", context)
            self.assertIn("143→144", context)
            self.assertIn("149→150", context)
            self.assertIn("Не утверждай, что данных не хватает", context)

    def test_natural_range_question_reports_only_real_gaps(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "blood_costs.json"
            path.write_text(json.dumps({
                "exact_api_observations": {},
                "historical_workbook_estimates": {"143": 1000, "145": 3000},
            }), encoding="utf-8")
            calculator = GameCalculator(Path(temp), knowledge=None)
            context = calculator.context_for_question(
                "Сколько крови нужно с 143 до 146 уровня?"
            )

            self.assertIn("143→144", context)
            self.assertIn("144→145", context)
            self.assertIn("нет данных только по переходам: 144→145", context)
            self.assertNotIn("ИТОГО", context)

    def test_blood_command_calculates_a_range(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "blood_costs.json"
            path.write_text(json.dumps({
                "exact_api_observations": {},
                "historical_workbook_estimates": {"143": 1000, "144": 2000},
            }), encoding="utf-8")
            calculator = GameCalculator(Path(temp), knowledge=None)
            answer = calculator.execute(["blood", "from=143", "to=145"])

            self.assertIn("<b>Итого: 3 000</b>", answer)
            self.assertIn("143 → 144", answer)
            self.assertIn("144 → 145", answer)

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
