import json

from deploy import nocturne_ops as ops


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
        "python-script-outside-app-dir"
    )
    assert ops.extract_process_entrypoint(["python", "--token", "SECRET"]) == "not-identified"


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
