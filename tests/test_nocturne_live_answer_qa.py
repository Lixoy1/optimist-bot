from __future__ import annotations

import unittest
from pathlib import Path

from nocturne.expert.evaluation import load_cases
from nocturne.qa_runtime import build_qa_message


class NocturneLiveAnswerQATests(unittest.TestCase):
    def test_build_qa_message_creates_private_message_without_telegram_io(self):
        message = build_qa_message("Как работает Рыбалка?", 3)

        self.assertEqual(message.text, "Как работает Рыбалка?")
        self.assertEqual(message.chat.type, "private")
        self.assertEqual(message.chat.id, message.from_user.id)
        self.assertFalse(message.from_user.is_bot)
        self.assertEqual(message.message_id, 3)
        self.assertIsNone(message.photo)

    def test_quality_fixture_contains_unique_real_questions(self):
        fixture = (
            Path(__file__).parent
            / "fixtures"
            / "nocturne_answer_quality_cases.json"
        )
        cases = load_cases(fixture)

        self.assertEqual(len(cases), 8)
        self.assertEqual(len({case["id"] for case in cases}), 8)
        self.assertTrue(all(str(case.get("question") or "").strip() for case in cases))


if __name__ == "__main__":
    unittest.main()
