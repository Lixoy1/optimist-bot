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
            "qa-player-answers 7efa6d889a6419c74b3bc241b7205ad4341c4909",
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
            "7efa6d889a6419c74b3bc241b7205ad4341c4909",
        )

    def test_systemd_environment_file_parser_rejects_missing_or_relative_paths(self):
        helper = load_module(QA_HELPER_PATH, "nocturne_player_answer_qa_env_test")
        with self.assertRaisesRegex(helper.QaError, "No readable systemd EnvironmentFile"):
            helper.parse_environment_files("")

        with self.assertRaisesRegex(helper.QaError, "No readable systemd EnvironmentFile"):
            helper.parse_environment_files("relative/nocturne.env (ignore_errors=no)")


if __name__ == "__main__":
    unittest.main()
