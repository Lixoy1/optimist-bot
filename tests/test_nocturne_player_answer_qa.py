from __future__ import annotations

import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE_PATH = Path(__file__).resolve().parents[1] / "ops" / "nocturne_player_answer_qa.py"
SPEC = importlib.util.spec_from_file_location("nocturne_player_answer_qa", MODULE_PATH)
assert SPEC and SPEC.loader
qa = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qa)


class NocturneQaPythonResolutionTests(unittest.TestCase):
    def test_systemd_execstart_prefers_virtualenv_python(self) -> None:
        output = (
            "{ path=/opt/nocturne/venv/bin/python ; "
            "argv[]=/opt/nocturne/venv/bin/python -u /opt/nocturne/nocturne_bot.py ; "
            "ignore_errors=no ; }"
        )
        with patch.object(Path, "is_file", return_value=True), patch.object(
            os, "access", return_value=True
        ):
            resolved = qa.python_from_systemd_execstart(output)
        self.assertEqual(resolved, Path("/opt/nocturne/venv/bin/python"))

    def test_systemd_execstart_accepts_python312_when_configured(self) -> None:
        output = "{ path=/usr/bin/python3.12 ; argv[]=/usr/bin/python3.12 -u bot.py ; }"
        with patch.object(Path, "is_file", return_value=True), patch.object(
            os, "access", return_value=True
        ):
            resolved = qa.python_from_systemd_execstart(output)
        self.assertEqual(resolved, Path("/usr/bin/python3.12"))

    def test_systemd_execstart_rejects_non_python_executable(self) -> None:
        output = "{ path=/usr/bin/bash ; argv[]=/usr/bin/bash bot.sh ; }"
        with patch.object(Path, "is_file", return_value=True), patch.object(
            os, "access", return_value=True
        ):
            resolved = qa.python_from_systemd_execstart(output)
        self.assertIsNone(resolved)

    def test_production_python_uses_execstart_before_relative_argv0(self) -> None:
        output = "{ path=/opt/nocturne/venv/bin/python ; argv[]=python -u bot.py ; }"
        with patch.object(qa, "_run_checked", return_value=output), patch.object(
            Path, "is_file", return_value=True
        ), patch.object(os, "access", return_value=True):
            resolved = qa.production_python(211566)
        self.assertEqual(resolved, Path("/opt/nocturne/venv/bin/python"))

    def test_production_python_does_not_silently_use_system_fallback(self) -> None:
        with patch.object(
            qa, "_run_checked", side_effect=qa.QaError("systemd inspection unavailable")
        ), patch.object(Path, "is_file", return_value=False), patch.object(
            os, "access", return_value=False
        ):
            with self.assertRaises(qa.QaError):
                qa.production_python(0)


if __name__ == "__main__":
    unittest.main()
