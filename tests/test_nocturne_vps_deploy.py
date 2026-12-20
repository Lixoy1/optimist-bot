from __future__ import annotations

import json
import unittest
from pathlib import Path

from ops.nocturne_core_v2_deploy import parse_last_json, render_service_unit


class NocturneVpsDeployTests(unittest.TestCase):
    def test_parser_uses_last_top_level_json_document(self):
        output = (
            '{"migration":"applied","schema_version":7}\n'
            '{\n  "ok": true,\n  "counts": {"facts": 924}\n}\n'
        )
        self.assertEqual(
            parse_last_json(output, "test"),
            {"ok": True, "counts": {"facts": 924}},
        )

    def test_service_unit_switch_changes_only_runtime_directives(self):
        original = (
            "[Unit]\nDescription=NOCTURNE\n"
            "[Service]\nUser=optimist\nGroup=optimist\n"
            "WorkingDirectory=/opt/optimist/repo\n"
            "EnvironmentFile=/opt/nocturne/.env\n"
            "ExecStart=/opt/nocturne/venv/bin/python /opt/optimist/repo/nocturne_bot.py\n"
            "Restart=always\nRestartSec=5\nProtectSystem=full\n"
            "ReadWritePaths=/opt/nocturne/data /opt/nocturne/assets\n"
            "[Install]\nWantedBy=multi-user.target\n"
        )
        release = Path("/opt/nocturne/releases/abc123")
        runtime_env = Path("/opt/nocturne/runtime-data/abc123/runtime-overrides.env")
        updated = render_service_unit(original, release, runtime_env, "no")
        self.assertIn(f"WorkingDirectory={release}\n", updated)
        self.assertIn(f"ExecStart={release}/.venv/bin/python -u {release}/nocturne_bot.py\n", updated)
        self.assertIn(f"EnvironmentFile={runtime_env}\n", updated)
        self.assertIn("Restart=no\n", updated)
        self.assertIn("RestartSec=5\n", updated)
        self.assertIn(f"ReadWritePaths=/opt/nocturne/data /opt/nocturne/assets {runtime_env.parent}\n", updated)
        self.assertIn("User=optimist\nGroup=optimist\n", updated)
        self.assertIn("[Install]\nWantedBy=multi-user.target\n", updated)

    def test_service_unit_refuses_unrecognized_shape(self):
        with self.assertRaises(RuntimeError):
            render_service_unit("[Unit]\nDescription=x\n", Path("/r"), Path("/e"))

if __name__ == "__main__":
    unittest.main()
