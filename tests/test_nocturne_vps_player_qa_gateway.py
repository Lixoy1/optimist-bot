from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
GATEWAY_PATH = ROOT / "ops" / "nocturne_ops_gateway.py"
QA_HELPER_PATH = ROOT / "ops" / "nocturne_player_answer_qa.py"


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NocturnePlayerAnswerQAGatewayTests(unittest.TestCase):
    def test_gateway_dispatches_only_the_fixed_argument_free_qa_command(self):
        gateway = load_module(GATEWAY_PATH, "nocturne_ops_gateway_test")
        calls = []

        with tempfile.TemporaryDirectory() as helper_root:
            helper_path = Path(helper_root) / "nocturne-player-answer-qa"
            helper_path.write_text("qa", encoding="utf-8")
            helper_path.chmod(0o755)
            gateway.PLAYER_QA = helper_path

            def capture_exec(path, args):
                calls.append((path, args))
                raise RuntimeError("exec intercepted")

            with (
                patch.dict(os.environ, {"SSH_ORIGINAL_COMMAND": "qa-player-answers"}, clear=False),
                patch.object(sys, "argv", [str(GATEWAY_PATH)]),
                patch.object(gateway.os, "execv", side_effect=capture_exec),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaisesRegex(RuntimeError, "exec intercepted"),
            ):
                gateway.main()

            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][0], "/usr/bin/sudo")
            self.assertEqual(
                calls[0][1],
                ["/usr/bin/sudo", "-n", str(helper_path)],
            )

    def test_gateway_rejects_arguments_shell_fragments_and_other_commands(self):
        gateway = load_module(GATEWAY_PATH, "nocturne_ops_gateway_reject_test")
        for command in (
            "qa-player-answers b48f40f080cc748e7d54c2da77ea0ba4f1430d72",
            "qa-player-answers; id",
            "bash",
            "python -c 'print(1)'",
        ):
            with self.subTest(command=command):
                with (
                    patch.dict(os.environ, {"SSH_ORIGINAL_COMMAND": command}, clear=False),
                    patch.object(sys, "argv", [str(GATEWAY_PATH)]),
                    patch.object(gateway.os, "execv") as execv,
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    self.assertEqual(gateway.main(), 126)
                    execv.assert_not_called()

    def test_helper_is_argument_free_and_has_an_install_self_test(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_test")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(helper.main(["--self-test"]), 0)
        self.assertIn("NOCTURNE_PLAYER_QA_HELPER=ready", output.getvalue())

        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            self.assertEqual(helper.main(["--arbitrary"]), 2)
        self.assertIn("arguments_not_allowed", error.getvalue())

    def test_helper_pins_a_single_immutable_source_commit(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_pin_test")
        self.assertRegex(helper.QA_COMMIT, r"^[0-9a-f]{40}$")
        self.assertEqual(
            helper.QA_COMMIT,
            "b48f40f080cc748e7d54c2da77ea0ba4f1430d72",
        )

    def test_override_environment_file_is_root_compatible_and_newline_delimited(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_override_test")
        with tempfile.TemporaryDirectory() as root:
            target = Path(root) / "overrides.env"
            helper.write_systemd_environment_file(
                target,
                {"NOCTURNE_BOT_TOKEN": helper.DUMMY_TELEGRAM_TOKEN, "NOCTURNE_DATABASE_PATH": str(Path(root) / "qa.sqlite")},
            )
            self.assertEqual(
                target.read_text(encoding="utf-8"),
                f"NOCTURNE_BOT_TOKEN={helper.DUMMY_TELEGRAM_TOKEN}\nNOCTURNE_DATABASE_PATH={Path(root) / 'qa.sqlite'}\n",
            )
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)

    def test_override_environment_file_rejects_whitespace_and_line_injection(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_override_reject_test")
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(helper.QaError, "must not contain whitespace"):
                helper.write_systemd_environment_file(Path(root) / "bad.env", {"NOCTURNE_ROOT": "/tmp/unsafe path"})
            with self.assertRaisesRegex(helper.QaError, "invalid value"):
                helper.write_systemd_environment_file(Path(root) / "bad.env", {"NOCTURNE_ROOT": "/tmp/ok\nDEEPSEEK_API_KEY=leak"})


    def test_transient_systemd_unit_loads_isolated_env_after_production_env(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_env_order_test")
        with tempfile.TemporaryDirectory() as root:
            production_env = Path(root) / "production.env"
            isolated_env = Path(root) / "isolated.env"
            production_env.write_text("NOCTURNE_DATABASE_PATH=/prod/nocturne.sqlite\n", encoding="utf-8")
            isolated_env.write_text("NOCTURNE_DATABASE_PATH=/tmp/qa/nocturne.sqlite\n", encoding="utf-8")
            captured = []

            def fake_run(command, **kwargs):
                captured.append(command)
                return __import__("subprocess").CompletedProcess(command, 0, "", "")

            with patch.object(helper.subprocess, "run", side_effect=fake_run):
                result = helper.systemd_run(
                    python=Path("/usr/bin/python3.12"),
                    workspace=Path(root),
                    environment_files=[production_env, isolated_env],
                    module_args=["-m", "qa"],
                    uid=1001,
                    gid=1001,
                    timeout=30,
                )

            self.assertEqual(result.returncode, 0)
            env_properties = [arg for arg in captured[0] if arg.startswith("--property=EnvironmentFile=")]
            self.assertEqual(len(env_properties), 1)
            self.assertEqual(
                env_properties[0],
                f"--property=EnvironmentFile={production_env} {isolated_env}",
            )
            self.assertFalse(any(arg.startswith("--setenv=") for arg in captured[0]))

    def test_systemd_environment_file_parser_accepts_only_existing_absolute_paths(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_env_ok_test")
        with tempfile.TemporaryDirectory() as root:
            env_file = Path(root) / "service.env"
            env_file.write_text("DEEPSEEK_API_KEY=not-a-real-secret\\n", encoding="utf-8")
            self.assertEqual(helper.parse_environment_files(f"{env_file} (ignore_errors=no)"), [env_file])

    def test_systemd_environment_file_parser_rejects_missing_or_relative_paths(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_env_test")
        with self.assertRaisesRegex(helper.QaError, "No readable systemd EnvironmentFile"):
            helper.parse_environment_files("")

        with self.assertRaisesRegex(helper.QaError, "No readable systemd EnvironmentFile"):
            helper.parse_environment_files("relative/nocturne.env (ignore_errors=no)")


    def test_subprocess_failure_classifier_never_returns_raw_error_text(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_process_failure_test")
        cases = (
            ("ModuleNotFoundError: No module named 'private_package'", "python-module-not-found"),
            ("Failed to connect to bus: Permission denied", "permission-denied"),
            ("Failed to start transient service unit", "systemd-unit-start-failed"),
            (
                "Traceback (most recent call last):\n  File '/private/path.py', line 1\nRuntimeError: secret /etc/nocturne/private.env",
                "python-runtime-error",
            ),
            ("Result=exit-code\nExecMainCode=1", "systemd-process-exit"),
            ("opaque private path /etc/nocturne/secret.env", "process-no-summary"),
        )
        for stderr, expected in cases:
            with self.subTest(expected=expected):
                result = __import__("subprocess").CompletedProcess([], 1, "", stderr)
                actual = helper._safe_process_failure_detail(result)
                self.assertEqual(actual, expected)
                self.assertNotIn("/etc/nocturne", actual)
                self.assertNotIn("private_package", actual)


    def test_helper_failure_reports_only_safe_stage_and_detail(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_safe_diagnostic_test")
        helper._set_stage("generate-real-answers", "provider-mismatch")
        error = io.StringIO()

        with (
            patch.object(helper, "run_qa", side_effect=helper.QaError("secret path /etc/nocturne/private.env")),
            contextlib.redirect_stderr(error),
        ):
            self.assertEqual(helper.main([]), 1)

        output = error.getvalue()
        self.assertIn("STAGE=generate-real-answers", output)
        self.assertIn("DETAIL=provider-mismatch", output)
        self.assertNotIn("private.env", output)
        self.assertNotIn("secret path", output)


    def test_transient_unit_diagnostics_are_scoped_and_never_part_of_the_public_label(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_journal_scope_test")
        completed = __import__("subprocess").CompletedProcess
        journal_text = (
            "Traceback (most recent call last):\n"
            "  File '/var/tmp/private-workspace/nocturne/qa_runtime.py', line 9\n"
            "RuntimeError: private environment value"
        )
        with patch.object(
            helper.subprocess,
            "run",
            side_effect=[
                completed([], 0, "Result=exit-code\nExecMainCode=1", ""),
                completed([], 0, journal_text, ""),
            ],
        ) as run:
            diagnostics = helper._read_transient_unit_diagnostics(
                "nocturne-player-qa-012345abcdef"
            )

        self.assertEqual(run.call_count, 2)
        self.assertIn("RuntimeError", diagnostics)
        detail = helper._safe_process_failure_detail(
            completed([], 1, "", diagnostics)
        )
        self.assertEqual(detail, "python-runtime-error")
        self.assertNotIn("/var/tmp", detail)
        self.assertNotIn("private environment", detail)

        with patch.object(helper.subprocess, "run") as run:
            self.assertEqual(
                helper._read_transient_unit_diagnostics("nocturne-player-qa-invalid"),
                "",
            )
            run.assert_not_called()



if __name__ == "__main__":
    unittest.main()
