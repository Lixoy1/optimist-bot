from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from ops import nocturne_core_v2_deploy as deploy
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


    def test_release_parent_is_repaired_for_service_group_after_root_umask(self):
        import stat
        import tempfile

        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary) / "releases"
            parent.mkdir(mode=0o700)
            parent.chmod(0o700)

            with patch.object(deploy.os, "chown") as chown:
                deploy.ensure_service_group_access(parent, 1234)

            self.assertEqual(stat.S_IMODE(parent.stat().st_mode), 0o750)
            chown.assert_called_once_with(parent, 0, 1234)

    def test_existing_runtime_data_parent_is_repaired_on_deploy_retry(self):
        import stat
        import tempfile

        release_commit = "a" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / "release"
            release.mkdir()
            runtime_parent = root / "runtime-data"
            runtime_parent.mkdir(mode=0o700)
            runtime_parent.chmod(0o700)
            runtime_data = runtime_parent / release_commit
            runtime_data.mkdir(mode=0o700)
            runtime_data.chmod(0o700)
            (runtime_data / ".nocturne-release.json").write_text(
                json.dumps({"commit": release_commit}), encoding="utf-8"
            )

            with patch.object(deploy, "RELEASE_COMMIT", release_commit), patch.object(
                deploy.os, "chown"
            ):
                copied = deploy.prepare_runtime_data(
                    release, runtime_data, service_uid=1000, service_gid=1234
                )

            self.assertEqual(copied, 0)
            self.assertEqual(stat.S_IMODE(runtime_parent.stat().st_mode), 0o750)
            self.assertEqual(stat.S_IMODE(runtime_data.stat().st_mode), 0o750)

if __name__ == "__main__":
    unittest.main()
