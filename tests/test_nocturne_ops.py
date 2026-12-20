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
    assert "Journal records scanned: 0" in result
    assert "No recognized warning/error signatures" in result


def test_python_virtualenv_is_never_run_as_root(monkeypatch):
    monkeypatch.setattr(ops.os, "geteuid", lambda: 0)
    assert ops.python_version_command() == (
        "runuser", "-u", "optimist", "--", str(ops.PYTHON), "--version"
    )


def test_python_version_runs_directly_when_unprivileged(monkeypatch):
    monkeypatch.setattr(ops.os, "geteuid", lambda: 1001)
    assert ops.python_version_command() == (str(ops.PYTHON), "--version")
