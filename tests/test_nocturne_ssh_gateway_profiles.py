from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


GATEWAY_PATH = Path(__file__).resolve().parents[1] / "ops" / "nocturne_ops_gateway.py"
SPEC = importlib.util.spec_from_file_location("nocturne_ops_gateway_test_module", GATEWAY_PATH)
assert SPEC is not None and SPEC.loader is not None
gateway = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gateway)


class NocturneSshGatewayProfileTests(unittest.TestCase):
    def test_selects_the_matching_legacy_helper_for_each_profile(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "legacy_gateway.json"
            first_profile = "1111111111111111"
            second_profile = "2222222222222222"
            first_argv = ["/bin/true", "--legacy-first"]
            second_argv = ["/bin/false", "--legacy-second"]
            config_path.write_text(
                json.dumps(
                    {
                        "legacy_argv_by_profile": {
                            first_profile: first_argv,
                            second_profile: second_argv,
                        }
                    }
                ),
                encoding="utf-8",
            )
            previous_config = gateway.CONFIG
            gateway.CONFIG = config_path
            try:
                for profile, expected_argv in (
                    (first_profile, first_argv),
                    (second_profile, second_argv),
                ):
                    with self.subTest(profile=profile):
                        with mock.patch.dict(os.environ, {"SSH_ORIGINAL_COMMAND": "diagnostics"}):
                            with mock.patch.object(sys, "argv", [str(GATEWAY_PATH), f"--profile={profile}"]):
                                with mock.patch.object(gateway.os, "execvpe") as execvpe:
                                    result = gateway.main()
                        self.assertEqual(result, 126)
                        execvpe.assert_called_once()
                        self.assertEqual(execvpe.call_args.args[0], expected_argv[0])
                        self.assertEqual(execvpe.call_args.args[1], expected_argv)
            finally:
                gateway.CONFIG = previous_config

    def test_rejects_unknown_profile_without_running_any_helper(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "legacy_gateway.json"
            config_path.write_text(
                json.dumps({"legacy_argv_by_profile": {"1111111111111111": ["/bin/true"]}}),
                encoding="utf-8",
            )
            previous_config = gateway.CONFIG
            gateway.CONFIG = config_path
            try:
                with mock.patch.dict(os.environ, {"SSH_ORIGINAL_COMMAND": "diagnostics"}):
                    with mock.patch.object(sys, "argv", [str(GATEWAY_PATH), "--profile=3333333333333333"]):
                        with mock.patch.object(gateway.os, "execvpe") as execvpe:
                            result = gateway.main()
                self.assertEqual(result, 2)
                execvpe.assert_not_called()
            finally:
                gateway.CONFIG = previous_config

    def test_preserves_backward_compatibility_with_single_legacy_config(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            config_path = Path(temporary) / "legacy_gateway.json"
            config_path.write_text(json.dumps({"legacy_argv": ["/bin/true"]}), encoding="utf-8")
            previous_config = gateway.CONFIG
            gateway.CONFIG = config_path
            try:
                with mock.patch.dict(os.environ, {"SSH_ORIGINAL_COMMAND": "diagnostics"}):
                    with mock.patch.object(sys, "argv", [str(GATEWAY_PATH)]):
                        with mock.patch.object(gateway.os, "execvpe") as execvpe:
                            result = gateway.main()
                self.assertEqual(result, 126)
                execvpe.assert_called_once()
                self.assertEqual(execvpe.call_args.args[1], ["/bin/true"])
            finally:
                gateway.CONFIG = previous_config


if __name__ == "__main__":
    unittest.main()
