from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from optimist_v3.storage import StateRepository, install_state_storage


def test_sqlite_state_roundtrip_and_backup(tmp_path):
    db_path = tmp_path / "state" / "optimist.sqlite3"
    repository = StateRepository(db_path)
    try:
        payload = {
            "chat_settings": {
                "-100": {
                    "mood": "optimist",
                    "assistant_memory": [{"text": "hello", "is_bot": True}],
                }
            },
            "chat_stats": {
                "-100": {
                    "total_messages": 2,
                    "participants": [1, 2],
                    "messages": [{"text": "hello"}],
                    "daily_messages": {"2026-12-26": 2},
                    "weekly_messages": {"52": 2},
                }
            },
            "chat_stickers": {"-100": [{"file_id": "file-1", "emoji": "😄"}]},
        }
        repository.save(payload)
        assert repository.load() == payload
        creator_item = repository.creator_save(12345, "Омут", "Тихая ночь и дождь.")
        assert creator_item["version"] == 1
        exact_text = "\n  первая строка  \n\nвторая строка\n"
        formatted_item = repository.creator_save(12345, "Форматирование", exact_text)
        assert repository.creator_get(12345, formatted_item["id"])["content"] == exact_text
        backup = repository.backup(tmp_path / "backups")
        assert backup.is_file()
        import sqlite3
        connection = sqlite3.connect(backup)
        try:
            assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert connection.execute(
                "SELECT COUNT(*) FROM optimist_creator_library WHERE owner_user_id=?",
                (12345,),
            ).fetchone()[0] == 2
        finally:
            connection.close()
    finally:
        repository.close()


def test_legacy_state_is_migrated_and_restored_from_sqlite(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    json_path = data_dir / "bot_settings_complete_final.json"
    initial = {
        "chat_settings": {"-100": {"mood": "humor", "assistant_memory": []}},
        "chat_stats": {},
        "chat_stickers": {},
    }
    json_path.write_text(json.dumps(initial, ensure_ascii=False), encoding="utf-8")

    class FakeApp:
        SETTINGS_FILE = str(json_path)
        SUMMARY_MAX_MESSAGES = 3000
        STICKERS_MAX_PER_CHAT = 80
        chat_settings = defaultdict(dict)
        chat_stats = defaultdict(dict)
        chat_stickers = defaultdict(list)

        @staticmethod
        def load_settings():
            loaded = json.loads(json_path.read_text(encoding="utf-8"))
            FakeApp.chat_settings.update(loaded.get("chat_settings", {}))

    repository = install_state_storage(FakeApp, data_dir)
    try:
        FakeApp.load_settings()
        assert FakeApp.chat_settings["-100"]["mood"] == "humor"
        assert repository.load() == initial

        # Simulate a container replacement that removes only the JSON mirror.
        json_path.unlink()
        FakeApp.chat_settings.clear()
        FakeApp.load_settings()
        assert json_path.is_file()
        assert FakeApp.chat_settings["-100"]["mood"] == "humor"
    finally:
        repository.close()


def test_save_settings_writes_sqlite_before_json_mirror(tmp_path):
    class FakeApp:
        SETTINGS_FILE = str(tmp_path / "data" / "state.json")
        SUMMARY_MAX_MESSAGES = 20
        STICKERS_MAX_PER_CHAT = 10
        chat_settings = defaultdict(dict, {"-100": {"mood": "optimist"}})
        chat_stats = defaultdict(dict)
        chat_stickers = defaultdict(list)

        @staticmethod
        def load_settings():
            return None

    repository = install_state_storage(FakeApp, tmp_path / "data")
    try:
        FakeApp.save_settings()
        assert Path(FakeApp.SETTINGS_FILE).is_file()
        assert repository.load()["chat_settings"]["-100"]["mood"] == "optimist"
    finally:
        repository.close()


def test_creator_library_versions_search_and_owner_isolation(tmp_path):
    repository = StateRepository(tmp_path / "creator.sqlite3")
    try:
        first = repository.creator_save(111, "Песня Омут", "Первая версия про дождь и луну.")
        second = repository.creator_save(111, "песня омут", "Вторая версия про зелёные глаза.")
        assert first["version"] == 1
        assert second["version"] == 2

        latest = repository.creator_list(111)
        assert len(latest) == 1
        assert latest[0]["id"] == second["id"]
        assert latest[0]["version"] == 2

        versions = repository.creator_versions(111, "ПЕСНЯ ОМУТ")
        assert [item["version"] for item in versions] == [2, 1]

        found = repository.creator_search(111, "зелёные")
        assert len(found) == 1
        assert found[0]["id"] == second["id"]

        repository.creator_save(111, "Ставка 100%", "Буквальный символ процента.")
        repository.creator_save(111, "Ставка 100x", "Без символа процента.")
        literal_percent = repository.creator_search(111, "100%")
        assert len(literal_percent) == 1
        assert literal_percent[0]["title"] == "Ставка 100%"

        # Every read and delete is scoped by owner ID, not merely by entry ID.
        assert repository.creator_get(222, second["id"]) is None
        assert repository.creator_search(222, "зелёные") == []
        assert repository.creator_delete(222, second["id"]) is False
        assert repository.creator_delete(111, second["id"]) is True

        # Removing the latest version exposes the previous immutable version.
        after_delete = repository.creator_list(111)
        restored_previous_version = next(
            item for item in after_delete if item["id"] == first["id"]
        )
        assert restored_previous_version["version"] == 1
        assert all(item["id"] != second["id"] for item in after_delete)
    finally:
        repository.close()


def test_creator_library_rejects_invalid_owner_title_and_oversized_content(tmp_path):
    repository = StateRepository(tmp_path / "creator-validation.sqlite3")
    try:
        import pytest

        with pytest.raises(ValueError):
            repository.creator_save(0, "Название", "Текст")
        with pytest.raises(ValueError):
            repository.creator_save(123, "x", "Текст")
        with pytest.raises(ValueError):
            repository.creator_save(123, "Название", "x" * 12001)
    finally:
        repository.close()
