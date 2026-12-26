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
        backup = repository.backup(tmp_path / "backups")
        assert backup.is_file()
        import sqlite3
        connection = sqlite3.connect(backup)
        try:
            assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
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
