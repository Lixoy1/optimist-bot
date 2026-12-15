import json
import unittest

from nocturne.player_advisor import build_player_plan


class FakeKnowledge:
    def __init__(self):
        self.rows = {
            "10010": {
                "id": 10010,
                "name": "LORENZO",
                "talents": [
                    {"attribute": "intellect", "stars": 4},
                    {"attribute": "intellect", "stars": 3},
                    {"attribute": "strength", "stars": 2},
                ],
            },
            "10011": {
                "id": 10011,
                "name": "MARCUS",
                "talents": [
                    {"attribute": "intellect", "stars": 2},
                    {"attribute": "allure", "stars": 4},
                ],
            },
        }

    def find_entity(self, kind, query):
        return self.rows.get(str(query)) if kind == "wardens" else None

    def _display_name(self, kind, entity):
        return {"LORENZO": "Лоренцо", "MARCUS": "Маркус"}.get(
            entity["name"], entity["name"].title()
        )


class FakeCalculator:
    def __init__(self, value):
        self.value = value

    def blood_cost(self, level):
        return self.value


class PlayerAdvisorTests(unittest.TestCase):
    def setUp(self):
        self.knowledge = FakeKnowledge()

    def test_builds_focus_aware_roster_report_and_exact_blood_shortfall(self):
        profile = {
            "server": "104",
            "region": "EU",
            "level": 350,
            "profile_json": json.dumps({
                "focus": "intellect",
                "blood": 1000,
                "_field_updated_at": {"blood": 1000},
                "wardens": [{"id": 10010}, {"id": 10011}],
            }),
        }
        calculator = FakeCalculator({
            "cost": 1200,
            "confidence": "exact_api_observation",
            "note": "Captured next_cost observation.",
        })
        result = build_player_plan(profile, self.knowledge, calculator, now=1060)
        self.assertIn("Лоренцо", result)
        self.assertIn("Маркус", result)
        self.assertIn("Интеллект", result)
        self.assertIn("9★", result)
        self.assertIn("По свежему снимку до перехода не хватает", result)
        self.assertIn("наблюдение API", result)
        self.assertIn("не текущий уровень прокачки", result)

    def test_stale_blood_snapshot_is_not_used_for_a_confident_shortfall(self):
        profile = {
            "server": "104",
            "level": 350,
            "updated_at": 1000,
            "profile_json": json.dumps({
                "blood": 1000,
                "_field_updated_at": {"blood": 1000},
            }),
        }
        calculator = FakeCalculator({
            "cost": 1200,
            "confidence": "exact_api_observation",
            "note": "Captured next_cost observation.",
        })
        result = build_player_plan(
            profile, self.knowledge, calculator, now=1000 + 48 * 3600
        )
        self.assertIn("старше 24 часов", result)
        self.assertNotIn("По свежему снимку до перехода не хватает", result)
        self.assertIn("Обнови профиль", result)

    def test_unknown_blood_timestamp_is_not_treated_as_fresh(self):
        profile = {
            "level": 350,
            "profile_json": json.dumps({"blood": 1000}),
        }
        calculator = FakeCalculator({
            "cost": 1200,
            "confidence": "exact_api_observation",
            "note": "Captured next_cost observation.",
        })
        result = build_player_plan(profile, self.knowledge, calculator, now=100000)
        self.assertIn("дата снимка неизвестна", result)
        self.assertNotIn("По свежему снимку", result)

    def test_import_upload_time_does_not_make_undated_blood_fresh(self):
        profile = {
            "level": 350,
            "profile_json": json.dumps({
                "blood": 1000,
                "import_source": "user_supplied_json",
                "imported_at": "2026-12-15T10:00:00Z",
                "_field_updated_at": {"blood": 99_900},
                "_import_timestamp_fields": [],
            }),
        }
        calculator = FakeCalculator({
            "cost": 1200,
            "confidence": "exact_api_observation",
            "note": "Captured next_cost observation.",
        })
        result = build_player_plan(profile, self.knowledge, calculator, now=100_000)
        self.assertIn("дата снимка неизвестна", result)
        self.assertNotIn("По свежему снимку", result)

    def test_imported_blood_uses_original_source_timestamp(self):
        profile = {
            "level": 350,
            "profile_json": json.dumps({
                "blood": 1000,
                "import_source": "user_supplied_json",
                "_field_updated_at": {"blood": 1000},
                "_import_timestamp_fields": ["blood"],
            }),
        }
        calculator = FakeCalculator({
            "cost": 1200,
            "confidence": "exact_api_observation",
            "note": "Captured next_cost observation.",
        })
        result = build_player_plan(profile, self.knowledge, calculator, now=1000 + 48 * 3600)
        self.assertIn("старше 24 часов", result)
        self.assertNotIn("По свежему снимку до перехода не хватает", result)

    def test_estimate_is_explicitly_labelled_and_no_stock_is_invented(self):
        profile = {
            "level": 400,
            "profile_json": json.dumps({"wardens": [{"id": 99999}]}),
        }
        calculator = FakeCalculator({
            "cost": 12345,
            "confidence": "historical_workbook_estimate",
            "note": "Historical workbook estimate.",
        })
        result = build_player_plan(profile, self.knowledge, calculator)
        self.assertIn("историческая оценка", result)
        self.assertIn("Запас крови не указан", result)
        self.assertIn("Не распознаны", result)

    def test_missing_profile_returns_clear_instructions(self):
        result = build_player_plan(None, self.knowledge, FakeCalculator(None))
        self.assertIn("/setprofile", result)
        self.assertIn("JSON", result)

    def test_unrecognized_focus_does_not_create_false_ranking(self):
        profile = {
            "level": 10,
            "profile_json": json.dumps({
                "focus": "mystery",
                "wardens": [{"id": 10010}],
            }),
        }
        result = build_player_plan(profile, self.knowledge, FakeCalculator(None))
        self.assertIn("не распознан", result)
        self.assertNotIn("наибольшим архивным набором по этому атрибуту", result)


if __name__ == "__main__":
    unittest.main()
