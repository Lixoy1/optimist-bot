import json
import unittest

from deploy import nocturne_ops as ops


def test_release_pins_match_the_audited_integration_branch():
    assert ops.REHEARSAL_BRANCH == ops.DEPLOY_BRANCH
    assert ops.REHEARSAL_COMMIT == ops.DEPLOY_COMMIT == (
        "3f928821b7e382c1a9e913002ba4c2e1c9c6bb7a"
    )


def test_journal_summary_reports_signatures_without_raw_log_content():
    journal = "\n".join([
        "2026-12-20T11:00:00+00:00 host app[1]: NOCTURNE expert response used safe fallback after 2 attempts; errors=['invalid_json']; prompt=PRIVATE_USER_TEXT",
        "2026-12-20T11:01:00+00:00 host app[1]: TelegramServerError: Telegram server says - Bad Gateway bot_token=123456:SUPERSECRET",
        '2026-12-20T11:02:00+00:00 host app[1]: File "/opt/nocturne/nocturne/bot.py", line 123, in handle',
    ])

    result = ops.summarize_journal(journal)

    assert "invalid_json=1" in result
    assert "safe_fallbacks=1" in result
    assert "bad_gateway=1" in result
    assert "telegram_server_errors=1" in result
    assert "TelegramServerError" in result
    assert "bot.py:123" in result
    assert "PRIVATE_USER_TEXT" not in result
    assert "SUPERSECRET" not in result
    assert "123456:" not in result
    assert "prompt=" not in result



def test_journal_summary_aggregates_privacy_safe_usage_events_and_group_names():
    events = [
        {
            "event": "private_message_received",
            "chat_type": "private",
            "user_ref": "0123456789abcdef",
            "message_kind": "text",
            "command": "",
        },
        {
            "event": "reply_sent",
            "chat_type": "private",
            "user_ref": "0123456789abcdef",
            "message_kind": "text",
        },
        {
            "event": "group_membership",
            "chat_type": "supergroup",
            "chat_id": "-1001234567890",
            "chat_title": "Vampire Guild",
            "chat_username": "vampire_guild",
            "action": "added",
        },
        {
            "event": "group_interaction_received",
            "chat_type": "supergroup",
            "chat_id": "-1001234567890",
            "chat_title": "Vampire Guild",
            "chat_username": "vampire_guild",
            "message_kind": "text",
        },
        {
            "event": "reply_sent",
            "chat_type": "supergroup",
            "chat_id": "-1001234567890",
            "chat_title": "Vampire Guild",
            "chat_username": "vampire_guild",
            "message_kind": "text",
        },
    ]
    journal = "\\n".join(
        json.dumps({
            "__REALTIME_TIMESTAMP": str(1797764400000000 + index * 1000000),
            "PRIORITY": "6",
            "MESSAGE": "NOCTURNE_USAGE " + json.dumps(event),
        })
        for index, event in enumerate(events)
    )

    result = ops.summarize_journal(journal)

    assert "private_message_received=1" in result
    assert "private_unique_users=1" in result
    assert "group_membership=1" in result
    assert "group_interaction_received=1" in result
    assert "reply_sent=2" in result
    assert "group_chats_seen=1" in result
    assert "Vampire Guild (@vampire_guild)" in result
    assert "chat_id=-1001234567890" in result
    assert "interactions=1" in result
    assert "replies=1" in result

def test_empty_journal_is_reported_without_errors():
    result = ops.summarize_journal("")
    assert "Journal entries scanned: 0" in result
    assert "No recognized warning/error signatures" in result


def test_python_virtualenv_is_never_run_as_root(monkeypatch):
    monkeypatch.setattr(ops.os, "geteuid", lambda: 0)
    assert ops.python_version_command() == (
        "runuser", "-u", "optimist", "--", str(ops.PYTHON), "--version"
    )


def test_python_version_runs_directly_when_unprivileged(monkeypatch):
    monkeypatch.setattr(ops.os, "geteuid", lambda: 1001)
    assert ops.python_version_command() == (str(ops.PYTHON), "--version")



def test_journal_json_scans_all_priorities_and_hides_private_messages():
    journal = "\n".join([
        json.dumps({
            "__REALTIME_TIMESTAMP": "1797764400000000",
            "PRIORITY": "6",
            "MESSAGE": "NOCTURNE expert response used safe fallback; errors=['invalid_json']; prompt=PRIVATE_USER_TEXT",
        }),
        json.dumps({
            "__REALTIME_TIMESTAMP": "1797764460000000",
            "PRIORITY": "3",
            "MESSAGE": "TelegramServerError: Bad Gateway bot_token=123456:SUPERSECRET",
        }),
    ])

    result = ops.summarize_journal(journal)

    assert "Journal entries scanned: 2" in result
    assert "error_or_worse=1" in result
    assert "notice_info_debug=1" in result
    assert "invalid_json=1" in result
    assert "safe_fallbacks=1" in result
    assert "telegram_server_errors=1" in result
    assert "PRIVATE_USER_TEXT" not in result
    assert "SUPERSECRET" not in result
    assert "123456:" not in result


def test_code_fingerprint_includes_hidden_knowledge_dirs_but_skips_runtime_and_git(tmp_path):
    hidden_knowledge = tmp_path / ".knowledge"
    hidden_knowledge.mkdir()
    (hidden_knowledge / "facts.json").write_text('{"fact": "safe"}', encoding="utf-8")
    (tmp_path / "main.py").write_text("print('ok')", encoding="utf-8")

    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config.json").write_text('{"ignored": true}', encoding="utf-8")
    (tmp_path / "venv").mkdir()
    (tmp_path / "venv" / "runtime.py").write_text("ignored = True", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=never-read", encoding="utf-8")

    inventory = ops.code_file_inventory(tmp_path)
    assert inventory is not None
    entries, stats, extensions = inventory
    assert len(entries) == 2
    assert extensions == {".json": 1, ".py": 1}
    assert stats["excluded_directories"] == 2
    assert stats["environment_files_skipped"] == 1

    fingerprint = ops.code_fingerprint(tmp_path, entries)
    assert fingerprint is not None
    assert fingerprint[1] == 2


def test_python_environment_probe_drops_privileges_when_root(monkeypatch):
    monkeypatch.setattr(ops.os, "geteuid", lambda: 0)
    command = ops.python_environment_command()
    assert command[:4] == ("runuser", "-u", "optimist", "--")
    assert command[4] == str(ops.PYTHON)
    assert command[5] == "-c"
    assert "sys.prefix != sys.base_prefix" in command[6]


def test_python_environment_probe_runs_directly_when_unprivileged(monkeypatch):
    monkeypatch.setattr(ops.os, "geteuid", lambda: 1001)
    command = ops.python_environment_command()
    assert command[0] == str(ops.PYTHON)
    assert command[1] == "-c"
    assert "sys.prefix != sys.base_prefix" in command[2]


def test_extract_process_entrypoint_exposes_only_app_script_or_safe_module():
    script = str(ops.APP_DIR / "nocturne_bot.py")
    assert ops.extract_process_entrypoint([
        str(ops.APP_DIR / "venv" / "bin" / "python"), "-u", script
    ]) == script
    assert ops.extract_process_entrypoint(["python", "-m", "nocturne.bot"]) == "module:nocturne.bot"
    assert ops.extract_process_entrypoint(["python", "-u", "/tmp/private_runner.py"]) == (
        "external-script:/tmp/private_runner.py"
    )
    assert ops.extract_process_entrypoint(["python", "--token", "SECRET"]) == "python-unrecognized-option"


def test_path_metadata_never_reads_or_reports_environment_file_size(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("TOKEN=do-not-read", encoding="utf-8")

    result = ops.describe_path_metadata(env_file, include_size=False)

    assert result.startswith("file, ")
    assert "mode=" in result
    assert "bytes=" not in result
    assert "do-not-read" not in result


def test_file_layout_summary_counts_extensions_without_exposing_names(tmp_path):
    nocturne = tmp_path / "nocturne"
    (nocturne / "data" / "knowledge_base").mkdir(parents=True)
    (nocturne / "bot.py").write_text("pass", encoding="utf-8")
    (nocturne / "data" / "knowledge_base" / "facts.json").write_text("{}", encoding="utf-8")

    knowledge = tmp_path / "knowledge" / "vampire_new_moon"
    knowledge.mkdir(parents=True)
    (knowledge / "guide.md").write_text("# guide", encoding="utf-8")

    hidden = tmp_path / ".knowledge"
    hidden.mkdir()
    (hidden / "hidden.yaml").write_text("safe: true", encoding="utf-8")

    (tmp_path / ".env").write_text("TOKEN=never-read", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config.json").write_text("ignored", encoding="utf-8")
    (tmp_path / "venv").mkdir()
    (tmp_path / "venv" / "runtime.py").write_text("ignored", encoding="utf-8")

    result = ops.file_layout_summary(tmp_path)

    assert result is not None
    assert result["stats"]["regular_files"] == 4
    assert result["stats"]["environment_files_skipped"] == 1
    assert result["top_level"] == {"knowledge": 1, "nocturne": 2, "other": 1}
    assert result["extensions"] == {".json": 1, ".md": 1, ".py": 1, ".yaml": 1}
    assert "facts.json" not in str(result)
    assert "TOKEN" not in str(result)



def test_process_entrypoint_handles_relative_scripts_and_python_inline_code_without_exposing_code():
    relative = ops.extract_process_entrypoint(
        ["python", "-u", "bot.py"], cwd=ops.APP_DIR
    )
    assert relative == (ops.APP_DIR / "bot.py").as_posix()

    inline = ops.extract_process_entrypoint([
        "python", "-c", "TOKEN='must-never-be-shown'"
    ])
    assert inline == "python-inline"
    assert "must-never-be-shown" not in inline


def test_process_entrypoint_supports_python_flags_before_module_or_script():
    assert ops.extract_process_entrypoint([
        "python", "-X", "utf8", "-m", "nocturne.bot"
    ]) == "module:nocturne.bot"
    assert ops.extract_process_entrypoint([
        "python", "-I", "-u", "nocturne_bot.py"
    ]) == (ops.APP_DIR / "nocturne_bot.py").as_posix()


def test_systemd_execstart_parser_returns_only_sanitized_entrypoint():
    value = (
        "{ path=/opt/nocturne/venv/bin/python ; "
        "argv[]=/opt/nocturne/venv/bin/python -u nocturne_bot.py ; "
        "ignore_errors=no ; start_time=[n/a] }"
    )
    assert ops.systemd_execstart_entrypoint(value) == (
        ops.APP_DIR / "nocturne_bot.py"
    ).as_posix()

    inline = (
        "{ path=/usr/bin/python3 ; "
        "argv[]=/usr/bin/python3 -c 'TOKEN=private' ; "
        "ignore_errors=no }"
    )
    result = ops.systemd_execstart_entrypoint(inline)
    assert result == "python-inline"
    assert "private" not in result


def test_safe_file_inventory_reports_metadata_but_skips_secrets_and_env(tmp_path):
    (tmp_path / "nocturne").mkdir()
    (tmp_path / "nocturne" / "bot.py").write_text("PRIVATE SOURCE", encoding="utf-8")
    (tmp_path / "state.sqlite3").write_bytes(b"NOT READ")
    (tmp_path / "state.sqlite3-wal").write_bytes(b"WAL")
    (tmp_path / "runtime").write_text("opaque", encoding="utf-8")
    (tmp_path / "bot_token.txt").write_text("SECRET", encoding="utf-8")
    (tmp_path / ".env").write_text("TOKEN=SECRET", encoding="utf-8")

    result = ops.safe_file_inventory(tmp_path)
    assert result is not None
    items, stats = result
    paths = {str(item["path"]) for item in items}
    assert paths == {
        "nocturne/bot.py", "state.sqlite3", "state.sqlite3-wal", "runtime"
    }
    assert stats["sensitive_paths_skipped"] == 1
    assert stats["environment_files_skipped"] == 1
    assert all("PRIVATE SOURCE" not in str(item) for item in items)
    assert all("SECRET" not in str(item) for item in items)
    assert all("bytes" in item and "mode" in item for item in items)


def test_safe_file_inventory_does_not_follow_symlinks(tmp_path):
    real = tmp_path / "real.sqlite3"
    real.write_bytes(b"database")
    link = tmp_path / "linked.sqlite3"
    link.symlink_to(real)

    result = ops.safe_file_inventory(tmp_path)
    assert result is not None
    items, stats = result
    assert [item["path"] for item in items] == ["real.sqlite3"]
    assert stats["symlink_files_skipped"] == 1



def test_process_entrypoint_splits_proc_cmdline_on_nul_bytes(monkeypatch):
    def fake_read_bytes(path):
        if str(path) == "/proc/123/cmdline":
            return b"python\0-u\0nocturne_bot.py\0"
        raise AssertionError("Unexpected file read")

    monkeypatch.setattr(ops.Path, "read_bytes", fake_read_bytes)
    monkeypatch.setattr(ops.os, "readlink", lambda _path: str(ops.APP_DIR))

    assert ops.process_entrypoint("123") == (
        ops.APP_DIR / "nocturne_bot.py"
    ).as_posix()



class ActiveSqliteHandleInventoryTests(unittest.TestCase):
    def test_reports_only_sqlite_descriptor_names_and_metadata(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            proc_root = root / "proc"
            fd_dir = proc_root / "123" / "fd"
            fd_dir.mkdir(parents=True)
            database = root / "nocturne.sqlite3"
            wal = root / "nocturne.sqlite3-wal"
            other = root / "ordinary.txt"
            secret = root / "session.sqlite3"
            database.write_bytes(b"PRIVATE DATABASE CONTENT")
            wal.write_bytes(b"PRIVATE WAL CONTENT")
            other.write_text("ordinary", encoding="utf-8")
            secret.write_bytes(b"SECRET DATABASE")
            (fd_dir / "10").symlink_to(database)
            (fd_dir / "11").symlink_to(wal)
            (fd_dir / "12").symlink_to(other)
            (fd_dir / "13").symlink_to(secret)

            result = ops.process_sqlite_handle_inventory("123", proc_root=proc_root)
            self.assertIsNotNone(result)
            items, stats = result
            self.assertEqual(
                [item["path"] for item in items],
                sorted([str(database), str(wal)]),
            )
            self.assertEqual(stats["fd_entries_scanned"], 4)
            self.assertEqual(stats["sensitive_paths_skipped"], 1)
            self.assertTrue(all("bytes" in item and "mode" in item for item in items))
            self.assertNotIn("PRIVATE DATABASE CONTENT", repr(items))
            self.assertNotIn("PRIVATE WAL CONTENT", repr(items))
            self.assertNotIn("SECRET DATABASE", repr(items))

    def test_missing_process_or_descriptor_directory_is_unavailable(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temporary:
            self.assertIsNone(
                ops.process_sqlite_handle_inventory("0", proc_root=Path(temporary))
            )
            self.assertIsNone(
                ops.process_sqlite_handle_inventory("123", proc_root=Path(temporary))
            )

    def test_sqlite_handle_inventory_respects_limit(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fd_dir = root / "proc" / "321" / "fd"
            fd_dir.mkdir(parents=True)
            for index in range(3):
                database = root / f"db{index}.sqlite3"
                database.write_bytes(b"x")
                (fd_dir / str(index + 3)).symlink_to(database)

            result = ops.process_sqlite_handle_inventory(
                "321", proc_root=root / "proc", limit=1
            )
            self.assertIsNotNone(result)
            items, stats = result
            self.assertEqual(len(items), 1)
            self.assertEqual(stats["truncated_items"], 2)


def test_process_environment_summary_exposes_only_allowlisted_paths_and_presence(tmp_path):
    proc = tmp_path / "123"
    proc.mkdir()
    (proc / "environ").write_bytes(
        b"NOCTURNE_DATABASE_PATH=/var/lib/nocturne/nocturne.sqlite3\0"
        b"NOCTURNE_CORE_V2_ENABLED=true\0"
        b"NOCTURNE_BOT_TOKEN=123456:SECRET\0"
        b"DEEPSEEK_API_KEY=very-secret\0"
        b"UNRELATED_PRIVATE=value\0"
    )

    result = ops.process_environment_summary("123", proc_root=tmp_path)

    assert result is not None
    assert result["NOCTURNE_DATABASE_PATH"] == "/var/lib/nocturne/nocturne.sqlite3"
    assert result["NOCTURNE_CORE_V2_ENABLED"] == "true"
    assert result["NOCTURNE_BOT_TOKEN_CONFIGURED"] == "true"
    assert result["DEEPSEEK_API_KEY_CONFIGURED"] == "true"
    assert "SECRET" not in repr(result)
    assert "UNRELATED_PRIVATE" not in repr(result)


def test_external_repository_summary_rejects_unexpected_checkout_and_entrypoint():
    assert ops.external_repository_summary(
        "external-script:/tmp/unknown.py"
    ) is None
    assert ops.external_repository_summary(
        "external-script:/opt/optimist/repo/nocturne_bot.py",
        user="../root",
    ) is None


def test_sqlite_schema_summary_is_read_only_and_reports_only_schema_metadata(tmp_path):
    import sqlite3

    database = tmp_path / "nocturne.sqlite3"
    conn = sqlite3.connect(database)
    conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, body TEXT)")
    conn.execute("INSERT INTO messages(body) VALUES('PRIVATE USER MESSAGE')")
    conn.execute(
        "CREATE TABLE nocturne_core_schema_migrations "
        "(version INTEGER PRIMARY KEY, schema_sha256 TEXT, applied_at TEXT)"
    )
    conn.execute(
        "INSERT INTO nocturne_core_schema_migrations VALUES(7,'digest','now')"
    )
    conn.commit()
    conn.close()

    before = database.stat().st_mtime_ns
    result = ops.sqlite_schema_summary(database)
    after = database.stat().st_mtime_ns

    assert result is not None
    assert result["quick_check"] == "ok"
    assert result["core_v2_schema_version"] == "7"
    assert "messages" in result["tables"]
    assert "PRIVATE USER MESSAGE" not in repr(result)
    assert after == before


def test_process_environment_summary_reads_only_allowlisted_dotenv_values(tmp_path):
    proc = tmp_path / "321"
    proc.mkdir()
    (proc / "environ").write_bytes(b"PROCESS_FLAG=private\0")
    env_file = tmp_path / ".env"
    env_file.write_text(
        "NOCTURNE_DATA_DIR=/opt/nocturne/data\n"
        "NOCTURNE_DATABASE_PATH=/opt/nocturne/data/nocturne.sqlite3\n"
        "NOCTURNE_CORE_V2_ENABLED=false\n"
        "NOCTURNE_BOT_TOKEN=123456:NEVER-PRINT\n"
        "UNKNOWN_PRIVATE=value\n",
        encoding="utf-8",
    )

    result = ops.process_environment_summary(
        "321", proc_root=tmp_path, env_file=env_file
    )

    assert result is not None
    assert result["NOCTURNE_DATA_DIR"] == "/opt/nocturne/data"
    assert result["NOCTURNE_DATABASE_PATH"] == "/opt/nocturne/data/nocturne.sqlite3"
    assert result["NOCTURNE_CORE_V2_ENABLED"] == "false"
    assert result["NOCTURNE_BOT_TOKEN_CONFIGURED"] == "true"
    assert "NEVER-PRINT" not in repr(result)
    assert "UNKNOWN_PRIVATE" not in repr(result)



def test_safe_user_allowlist_accepts_service_account_names():
    assert ops._SAFE_USER_RE.fullmatch("optimist")
    assert ops._SAFE_USER_RE.fullmatch("nocturne_ops")
    assert not ops._SAFE_USER_RE.fullmatch("../root")
    assert not ops._SAFE_USER_RE.fullmatch("root;id")
    assert not ops._SAFE_USER_RE.fullmatch("")


def test_ops_command_line_accepts_explicit_core_v2_rehearsal(monkeypatch):
    monkeypatch.delenv("SSH_ORIGINAL_COMMAND", raising=False)
    monkeypatch.setattr(ops.sys, "argv", ["nocturne-ops", "rehearse-core-v2"])
    monkeypatch.setattr(ops, "core_v2_rehearsal", lambda: 0)
    assert ops.main() == 0

def test_ops_command_line_accepts_explicit_core_v2_deploy(monkeypatch):
    monkeypatch.delenv("SSH_ORIGINAL_COMMAND", raising=False)
    monkeypatch.setattr(ops.sys, "argv", ["nocturne-ops", "deploy-core-v2"])
    monkeypatch.setattr(ops, "core_v2_deploy", lambda: 0)
    assert ops.main() == 0

def test_ops_command_line_accepts_ssh_gateway_check(monkeypatch, capsys):
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "ssh-gateway-check")
    monkeypatch.setattr(ops.sys, "argv", ["nocturne-ops"])
    assert ops.main() == 0
    assert "NOCTURNE_SSH_GATEWAY=ready" in capsys.readouterr().out


def test_create_sqlite_backup_is_wal_safe_verified_and_private(tmp_path):
    import sqlite3
    import stat

    source = tmp_path / "source.sqlite3"
    source_conn = sqlite3.connect(source)
    source_conn.execute("PRAGMA journal_mode=WAL")
    source_conn.execute("CREATE TABLE sample (value TEXT)")
    source_conn.execute("INSERT INTO sample VALUES('committed-in-wal')")
    source_conn.commit()

    backup_dir = tmp_path / "protected"
    backup_dir.mkdir(mode=0o700)
    destination = backup_dir / "backup.sqlite3"

    report = ops.create_sqlite_backup(source, destination)

    assert report["integrity_check"] == "ok"
    assert report["mode"] == "0600"
    assert int(report["backup_bytes"]) > 0
    assert len(report["backup_sha256"]) == 64
    assert stat.S_IMODE(destination.stat().st_mode) == 0o600
    copied = sqlite3.connect(destination)
    assert copied.execute("SELECT value FROM sample").fetchone()[0] == "committed-in-wal"
    copied.close()
    source_conn.close()


def test_create_sqlite_backup_refuses_to_overwrite(tmp_path):
    import sqlite3

    source = tmp_path / "source.sqlite3"
    sqlite3.connect(source).close()
    destination = tmp_path / "existing.sqlite3"
    destination.write_bytes(b"keep-me")

    try:
        ops.create_sqlite_backup(source, destination)
    except FileExistsError:
        pass
    else:
        raise AssertionError("existing backup must not be overwritten")
    assert destination.read_bytes() == b"keep-me"


def test_ops_command_line_only_accepts_explicit_backup_mode(monkeypatch, capsys):
    monkeypatch.delenv("SSH_ORIGINAL_COMMAND", raising=False)
    monkeypatch.setattr(ops.sys, "argv", ["nocturne-ops", "backup-live-db"])
    monkeypatch.setattr(ops, "backup_live_database", lambda: 0)
    assert ops.main() == 0

    monkeypatch.setattr(ops.sys, "argv", ["nocturne-ops", "rm -rf /"])
    assert ops.main() == 2
    assert "Unsupported NOCTURNE operations command." in capsys.readouterr().out
