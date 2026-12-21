from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from nocturne.expert.evaluation import load_cases
from nocturne.qa_runtime import (
    DUMMY_TELEGRAM_TOKEN,
    build_qa_message,
    validate_qa_isolation,
)


def isolated_settings(database_path: Path, **overrides):
    values = {
        "telegram_token": DUMMY_TELEGRAM_TOKEN,
        "database_path": database_path,
        "sync_enabled": False,
        "sync_on_start": False,
        "community_feeds_enabled": False,
        "web_search_enabled": False,
        "listen_group_history": False,
        "ambient_group_replies": False,
        "polina_memory_enabled": False,
        "easter_eggs_enabled": False,
        "purge_inactive_group_history_on_start": False,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class NocturneLiveAnswerQATests(unittest.TestCase):
    def test_build_qa_message_creates_private_message_without_telegram_io(self):
        message = build_qa_message("Как работает Рыбалка?", 3)

        self.assertEqual(message.text, "Как работает Рыбалка?")
        self.assertEqual(message.chat.type, "private")
        self.assertEqual(message.chat.id, message.from_user.id)
        self.assertFalse(message.from_user.is_bot)
        self.assertEqual(message.message_id, 3)
        self.assertIsNone(message.photo)

    def test_isolation_accepts_dummy_token_and_database_inside_runner_temp(self):
        with tempfile.TemporaryDirectory() as root:
            settings = isolated_settings(Path(root) / "qa.sqlite3")
            validate_qa_isolation(settings, root)

    def test_isolation_rejects_real_telegram_token(self):
        with tempfile.TemporaryDirectory() as root:
            settings = isolated_settings(
                Path(root) / "qa.sqlite3",
                telegram_token="987654321:REAL_TOKEN_SHOULD_NEVER_BE_USED",
            )
            with self.assertRaisesRegex(RuntimeError, "dummy Telegram token"):
                validate_qa_isolation(settings, root)

    def test_isolation_rejects_database_outside_runner_temp(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as elsewhere:
            settings = isolated_settings(Path(elsewhere) / "production.sqlite3")
            with self.assertRaisesRegex(RuntimeError, "strictly inside RUNNER_TEMP"):
                validate_qa_isolation(settings, root)

    def test_isolation_rejects_live_network_and_memory_flags(self):
        with tempfile.TemporaryDirectory() as root:
            settings = isolated_settings(
                Path(root) / "qa.sqlite3",
                web_search_enabled=True,
                polina_memory_enabled=True,
            )
            with self.assertRaisesRegex(RuntimeError, "must be disabled"):
                validate_qa_isolation(settings, root)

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
