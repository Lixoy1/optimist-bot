import json
import tempfile
import unittest
from pathlib import Path

from nocturne.expert.evaluation import (
    evaluate_batch,
    extract_numeric_tokens,
    load_answers,
    load_cases,
    score_answer,
)


CASES_PATH = Path(__file__).parent / "fixtures" / "nocturne_answer_quality_cases.json"


class NocturneAnswerEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = load_cases(CASES_PATH)
        cls.by_id = {case["id"]: case for case in cls.cases}

    def test_quality_fixture_contains_distinct_player_scenarios(self):
        self.assertGreaterEqual(len(self.cases), 8)
        self.assertEqual(len(self.by_id), len(self.cases))
        self.assertIn("fishing", {case["domain"] for case in self.cases})
        self.assertIn("arena", {case["domain"] for case in self.cases})
        self.assertIn("rite_of_war", {case["domain"] for case in self.cases})

    def test_practical_grounded_fishing_answer_passes(self):
        answer = (
            "Это дополнительный бонусный сундук в чате. Он общий: награду забирает "
            "первый игрок, который открыл сундук. Следи за чатом во время Рыбалки "
            "и открывай его сразу, когда появится."
        )
        result = score_answer(self.by_id["fishing_chat_chest"], answer)
        self.assertTrue(result["passed"], result["dimensions"])
        self.assertEqual(result["dimensions"]["numeric_integrity"]["score"], 100)

    def test_answer_with_invented_drop_rate_fails_numeric_integrity(self):
        answer = (
            "Сундук появляется с шансом 25%. Он общий, поэтому открой его первым "
            "в чате во время Рыбалки."
        )
        result = score_answer(self.by_id["fishing_chat_chest"], answer)
        self.assertFalse(result["passed"])
        self.assertTrue(result["dimensions"]["numeric_integrity"]["issues"])

    def test_wrong_mode_mechanics_are_flagged(self):
        answer = (
            "Для Войны гильдий Power определяет здоровье команды. Собери одну команду "
            "и поставь Sentinel как класс Смотрителя."
        )
        result = score_answer(self.by_id["rite_of_war_teams"], answer)
        self.assertFalse(result["passed"])
        self.assertTrue(result["dimensions"]["mechanics"]["issues"])

    def test_arena_answer_does_not_inherit_rite_of_war_roles(self):
        answer = (
            "На Арене проверь Arena Skills и действующие баффы. Перед атакой сравни "
            "уровни и характеристики доступных Смотрителей, затем выбери подходящего "
            "под конкретного соперника. Sentinel должен стоять в первой пятёрке."
        )
        result = score_answer(self.by_id["arena_attack"], answer)
        self.assertFalse(result["passed"])
        self.assertTrue(result["dimensions"]["mechanics"]["issues"])

    def test_boilerplate_opening_and_overlong_answer_reduce_style_score(self):
        case = self.by_id["fishing_chat_chest"]
        answer = "Давай разберём ваш вопрос. " + ("Лишний повтор. " * 100)
        result = score_answer(case, answer)
        self.assertLess(result["dimensions"]["style"]["score"], 100)

    def test_numeric_token_extraction_keeps_versions_and_percentages(self):
        self.assertEqual(
            extract_numeric_tokens("Версия 1.053.006, бонус 5% и 120 000 единиц."),
            ["1.053.006", "5%", "120 000"],
        )

    def test_batch_evaluation_reports_missing_and_unknown_answers(self):
        answers = {
            "fishing_chat_chest": "Сундук в чате забирает первый игрок. Следи за чатом и открой его.",
            "not_a_case": "Ответ",
        }
        report = evaluate_batch(self.cases, answers)
        self.assertIn("fishing_strength_vs_power", report["missing_case_ids"])
        self.assertIn("not_a_case", report["unknown_case_ids"])
        self.assertFalse(report["passed"])

    def test_answers_loader_rejects_duplicate_case_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "answers.jsonl"
            path.write_text(
                '{"case_id":"a","answer":"one"}\\n'
                '{"case_id":"a","answer":"two"}\\n',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Duplicate answer"):
                load_answers(path)

    def test_case_loader_rejects_duplicate_case_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "cases.json"
            path.write_text('[{"id":"a"},{"id":"a"}]', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate evaluation case"):
                load_cases(path)


if __name__ == "__main__":
    unittest.main()
