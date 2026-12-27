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
        backup_dir = tmp_path / "backups"
        backup = repository.backup(backup_dir)
        assert backup.is_file()
        import os
        import stat
        assert stat.S_IMODE(backup_dir.stat().st_mode) == 0o700
        assert stat.S_IMODE(backup.stat().st_mode) == 0o600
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



def _storage_test_app(json_path: Path):
    from collections import defaultdict
    from types import SimpleNamespace

    app = SimpleNamespace(
        SETTINGS_FILE=str(json_path),
        SUMMARY_MAX_MESSAGES=20,
        STICKERS_MAX_PER_CHAT=10,
        chat_settings=defaultdict(dict),
        chat_stats=defaultdict(dict),
        chat_stickers=defaultdict(list),
    )

    def load_settings():
        if not json_path.is_file():
            return
        loaded = json.loads(json_path.read_text(encoding="utf-8"))
        app.chat_settings.clear()
        app.chat_settings.update(loaded.get("chat_settings", {}))
        app.chat_stats.clear()
        app.chat_stats.update(loaded.get("chat_stats", {}))
        app.chat_stickers.clear()
        app.chat_stickers.update(loaded.get("chat_stickers", {}))

    app.load_settings = load_settings
    return app


def test_newer_recovery_journal_is_replayed_after_sqlite_write_failure(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    json_path = data_dir / "bot_settings_complete_final.json"
    data_dir.mkdir()

    initial = {
        "chat_settings": {"-100": {"mood": "optimist"}},
        "chat_stats": {},
        "chat_stickers": {},
    }
    old_repository = StateRepository(data_dir / "optimist_v3.sqlite3")
    old_repository.save(initial)
    old_repository.close()

    first_app = _storage_test_app(json_path)
    repository = install_state_storage(first_app, data_dir)
    assert repository is not None
    first_app.load_settings()

    def failed_save(payload):
        raise OSError("simulated temporary SQLite failure")

    monkeypatch.setattr(repository, "save", failed_save)
    first_app.chat_settings["-100"]["mood"] = "humor"
    first_app.save_settings()

    journal = data_dir / "optimist_state_recovery.json"
    assert journal.is_file()
    assert json.loads(journal.read_text(encoding="utf-8"))["payload"]["chat_settings"]["-100"]["mood"] == "humor"
    repository.close()

    second_app = _storage_test_app(json_path)
    recovered_repository = install_state_storage(second_app, data_dir)
    assert recovered_repository is not None
    try:
        second_app.load_settings()
        assert second_app.chat_settings["-100"]["mood"] == "humor"
        assert recovered_repository.load()["chat_settings"]["-100"]["mood"] == "humor"
        assert not journal.exists()
    finally:
        recovered_repository.close()


def test_older_recovery_journal_does_not_override_newer_sqlite_state(tmp_path):
    from datetime import datetime, timedelta, timezone

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    json_path = data_dir / "bot_settings_complete_final.json"
    current = {
        "chat_settings": {"-100": {"mood": "pessimist"}},
        "chat_stats": {},
        "chat_stickers": {},
    }
    repository = StateRepository(data_dir / "optimist_v3.sqlite3")
    saved_at = repository.save(current)
    journal_time = (datetime.fromisoformat(saved_at) - timedelta(days=1)).replace(tzinfo=timezone.utc)
    journal = data_dir / "optimist_state_recovery.json"
    journal.write_text(json.dumps({
        "updated_at": journal_time.isoformat(),
        "payload": {
            "chat_settings": {"-100": {"mood": "optimist"}},
            "chat_stats": {},
            "chat_stickers": {},
        },
    }), encoding="utf-8")

    app = _storage_test_app(json_path)
    installed_repository = install_state_storage(app, data_dir)
    assert installed_repository is not None
    try:
        app.load_settings()
        assert app.chat_settings["-100"]["mood"] == "pessimist"
        assert installed_repository.load()["chat_settings"]["-100"]["mood"] == "pessimist"
        assert not journal.exists()
    finally:
        installed_repository.close()
    repository.close()



def test_database_path_cannot_escape_persistent_data_dir(tmp_path, monkeypatch):
    data_dir = tmp_path / "data"
    outside = tmp_path / "outside" / "escape.sqlite3"
    monkeypatch.setenv("OPTIMIST_V3_DB_PATH", str(outside))
    app = _storage_test_app(data_dir / "bot_settings_complete_final.json")

    try:
        install_state_storage(app, data_dir)
    except ValueError as exc:
        assert "inside DATA_DIR" in str(exc)
    else:
        raise AssertionError("database path outside DATA_DIR must be rejected")


def test_storage_directory_is_private(tmp_path):
    import stat

    repository = StateRepository(tmp_path / "private" / "state.sqlite3")
    try:
        assert stat.S_IMODE(repository.path.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(repository.path.stat().st_mode) == 0o600
    finally:
        repository.close()
