from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from ops import nocturne_core_v2_deploy as deploy
from ops.nocturne_core_v2_deploy import parse_last_json, render_service_unit


class NocturneVpsDeployTests(unittest.TestCase):
    def test_release_checkout_accepts_root_owned_matching_repository_release(self):
        from types import SimpleNamespace
        import tempfile

        sha = "972cbde20c9e1e2291684c33610bf94b5d4d17ee"
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary)
            (release / ".git").mkdir()
            with patch.object(
                Path, "stat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40755)
            ), patch.object(
                deploy, "run", side_effect=[deploy.REPO_URL, sha]
            ) as mocked_run:
                deploy.validate_release_checkout(release, sha)

        self.assertEqual(mocked_run.call_count, 2)

    def test_release_checkout_rejects_non_root_owned_release(self):
        from types import SimpleNamespace
        import tempfile

        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary)
            (release / ".git").mkdir()
            with patch.object(
                Path, "stat", return_value=SimpleNamespace(st_uid=1000, st_mode=0o40755)
            ), self.assertRaises(RuntimeError):
                deploy.validate_release_checkout(release, "a" * 40)

    def test_release_checkout_rejects_group_writable_release(self):
        from types import SimpleNamespace
        import tempfile

        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary)
            (release / ".git").mkdir()
            with patch.object(
                Path, "stat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40775)
            ), self.assertRaises(RuntimeError):
                deploy.validate_release_checkout(release, "a" * 40)

    def test_release_checkout_rejects_unexpected_git_origin(self):
        from types import SimpleNamespace
        import tempfile

        sha = "a" * 40
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary)
            (release / ".git").mkdir()
            with patch.object(
                Path, "stat", return_value=SimpleNamespace(st_uid=0, st_mode=0o40755)
            ), patch.object(deploy, "run", return_value="https://example.com/other.git"), self.assertRaises(RuntimeError):
                deploy.validate_release_checkout(release, sha)


    def test_existing_vps_update_script_is_fast_forward_only_and_rollback_safe(self):
        script = (Path(__file__).resolve().parents[1] / "deploy" / "update-nocturne-vps.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('REPO_BRANCH="integration/nocturne-unified-20261220"', script)
        self.assertIn('git -C "${APP_DIR}" merge --ff-only "${NEW_SHA}"', script)
        self.assertIn("PRAGMA integrity_check", script)
        self.assertIn("rollback_on_error", script)
        self.assertIn('git -C "${APP_DIR}" reset --hard "${PREVIOUS_SHA}"', script)
        self.assertIn('systemctl stop "${SERVICE_NAME}"', script)
        self.assertIn('systemctl start "${SERVICE_NAME}"', script)
        self.assertIn('unittest discover -s tests -p "test_nocturne_*.py"', script)
        self.assertIn('NOCTURNE_DATABASE_PATH=', script)
        self.assertNotIn("install-nocturne-vps.sh | sudo bash", script)
        self.assertNotIn("git reset --hard origin/", script)


    def test_player_qa_helper_is_atomically_installed_from_validated_release(self):
        import hashlib
        import os
        import stat
        import tempfile

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / "release"
            source = release / "ops" / "nocturne_player_answer_qa.py"
            source.parent.mkdir(parents=True)
            payload = (
                "if __name__ == '__main__':\n"
                "    print('NOCTURNE_PLAYER_QA_HELPER=ready')\n"
            ).encode("utf-8")
            source.write_bytes(payload)
            destination = root / "sbin" / "nocturne-player-answer-qa"
            destination.parent.mkdir()

            with patch.object(deploy, "PLAYER_QA_HELPER", destination), patch.object(
                deploy.os, "fchown"
            ), patch.object(deploy.os, "chown"), patch.object(
                deploy, "run", return_value="NOCTURNE_PLAYER_QA_HELPER=ready"
            ) as mocked_run:
                digest = deploy.install_player_qa_helper(release)

            self.assertEqual(digest, hashlib.sha256(payload).hexdigest())
            self.assertEqual(destination.read_bytes(), payload)
            self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o755)
            mocked_run.assert_called_once()
            self.assertEqual(mocked_run.call_args.args[0][-1], "--self-test")

    def test_player_qa_helper_rejects_symlink_source(self):
        import tempfile

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / "release"
            (release / "ops").mkdir(parents=True)
            source = release / "ops" / "nocturne_player_answer_qa.py"
            target = root / "elsewhere.py"
            target.write_text("print('x')", encoding="utf-8")
            source.symlink_to(target)
            destination = root / "sbin" / "nocturne-player-answer-qa"
            destination.parent.mkdir()

            with patch.object(deploy, "PLAYER_QA_HELPER", destination), self.assertRaises(
                deploy.DeployError
            ):
                deploy.install_player_qa_helper(release)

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

    def test_service_unit_normalizes_accumulated_readwritepaths_from_all_sections(self):
        original = (
            "[Unit]\nDescription=NOCTURNE\n"
            "[Service]\nUser=optimist\nGroup=optimist\n"
            "WorkingDirectory=/opt/nocturne/releases/old\n"
            "EnvironmentFile=/opt/nocturne/.env\n"
            "ExecStart=/old/python /old/nocturne_bot.py\n"
            "ReadWritePaths=/opt/nocturne/data /opt/nocturne/assets /opt/nocturne/runtime-data/old\n"
            "[Install]\nWantedBy=multi-user.target\n"
            "ReadWritePaths=/opt/nocturne/data /opt/nocturne/assets /opt/nocturne/runtime-data/older\n"
            "ReadWritePaths=/opt/nocturne/data /opt/nocturne/assets /opt/nocturne/runtime-data/oldest\n"
        )
        release = Path("/opt/nocturne/releases/new")
        runtime_env = Path("/opt/nocturne/runtime-data/new/runtime-overrides.env")
        updated = render_service_unit(original, release, runtime_env, "no")
        directives = [
            (section, line)
            for section, line in self._unit_directives(updated)
            if line.startswith("ReadWritePaths=")
        ]
        self.assertEqual(len(directives), 1)
        self.assertEqual(directives[0][0], "[Service]")
        self.assertEqual(
            directives[0][1],
            f"ReadWritePaths=/opt/nocturne/data /opt/nocturne/assets {runtime_env.parent}",
        )
        self.assertNotIn("[Install]\nWantedBy=multi-user.target\nReadWritePaths=", updated)

    @staticmethod
    def _unit_directives(unit):
        section = None
        for line in unit.splitlines():
            if line.startswith("[") and line.endswith("]"):
                section = line
            elif line.strip():
                yield section, line.strip()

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

    def test_service_unit_replaces_previous_runtime_override(self):
        original = (
            "[Unit]\nDescription=NOCTURNE\n"
            "[Service]\nUser=optimist\nGroup=optimist\n"
            "WorkingDirectory=/opt/nocturne/releases/old\n"
            "EnvironmentFile=/opt/nocturne/runtime-data/old/runtime-overrides.env\n"
            "ExecStart=/opt/nocturne/releases/old/.venv/bin/python -u /opt/nocturne/releases/old/nocturne_bot.py\n"
            "Restart=always\n"
            "[Install]\nWantedBy=multi-user.target\n"
        )
        release = Path("/opt/nocturne/releases/new")
        runtime_env = Path("/opt/nocturne/runtime-data/new/runtime-overrides.env")
        updated = render_service_unit(original, release, runtime_env, "no")
        self.assertNotIn("/opt/nocturne/runtime-data/old/runtime-overrides.env", updated)
        self.assertIn(f"EnvironmentFile={runtime_env}\n", updated)
        self.assertEqual(updated.count("EnvironmentFile="), 1)
        self.assertIn(f"WorkingDirectory={release}\n", updated)

    def test_runtime_data_upgrade_carries_guides_and_private_data_forward(self):
        import tempfile

        previous_commit = "a" * 40
        target_commit = "b" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / "release"
            release_data = release / "nocturne" / "data"
            release_data.mkdir(parents=True)
            (release_data / "items.json").write_text('{"items": []}', encoding="utf-8")

            previous = root / "runtime-data" / previous_commit
            previous.mkdir(parents=True)
            (previous / ".nocturne-release.json").write_text(
                json.dumps({"commit": previous_commit}), encoding="utf-8"
            )
            (previous / "items.json").write_text('{"items": []}', encoding="utf-8")
            (previous / "guides").mkdir()
            (previous / "guides" / "player.md").write_text("player guide", encoding="utf-8")
            (previous / "private_data").mkdir()
            (previous / "private_data" / "chronicle.json").write_text(
                '{"private": true}', encoding="utf-8"
            )

            target = root / "runtime-data" / target_commit
            with patch.object(deploy, "RELEASE_COMMIT", target_commit), patch.object(
                deploy.os, "chown"
            ):
                copied = deploy.prepare_runtime_data_from_previous(
                    release,
                    previous,
                    target,
                    previous_commit,
                    service_uid=1000,
                    service_gid=1234,
                )

            marker = json.loads((target / ".nocturne-release.json").read_text(encoding="utf-8"))
            self.assertEqual(marker["commit"], target_commit)
            self.assertEqual(marker["previous_commit"], previous_commit)
            self.assertTrue(marker["runtime_data_carried_forward"])
            self.assertEqual((target / "guides" / "player.md").read_text(), "player guide")
            self.assertEqual(
                (target / "private_data" / "chronicle.json").read_text(),
                '{"private": true}',
            )
            self.assertGreaterEqual(copied, 3)

    def test_runtime_data_upgrade_syncs_only_packaged_guides_and_preserves_private_data(self):
        import tempfile

        previous_commit = "a" * 40
        target_commit = "b" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / "release"
            release_data = release / "nocturne" / "data"
            (release_data / "guides" / "community").mkdir(parents=True)
            (release_data / "items.json").write_text('{"items": []}', encoding="utf-8")
            (release_data / "guides" / "community" / "new.md").write_text(
                "# New curated guide", encoding="utf-8"
            )

            previous = root / "runtime-data" / previous_commit
            (previous / "guides" / "community").mkdir(parents=True)
            (previous / "private_data").mkdir()
            (previous / ".nocturne-release.json").write_text(
                json.dumps({"commit": previous_commit}), encoding="utf-8"
            )
            (previous / "items.json").write_text('{"items": []}', encoding="utf-8")
            (previous / "guides" / "community" / "old.md").write_text(
                "# Old packaged guide", encoding="utf-8"
            )
            (previous / "private_data" / "chronicle.json").write_text(
                '{"private": true}', encoding="utf-8"
            )

            target = root / "runtime-data" / target_commit
            with patch.object(deploy, "RELEASE_COMMIT", target_commit), patch.object(
                deploy.os, "chown"
            ):
                deploy.prepare_runtime_data_from_previous(
                    release, previous, target, previous_commit,
                    service_uid=1000, service_gid=1234,
                )

            marker = json.loads((target / ".nocturne-release.json").read_text(encoding="utf-8"))
            self.assertEqual(marker["packaged_guides_synced"], 1)
            self.assertTrue((target / "guides" / "community" / "new.md").is_file())
            self.assertTrue((target / "guides" / "community" / "old.md").is_file())
            self.assertEqual(
                (target / "private_data" / "chronicle.json").read_text(),
                '{"private": true}',
            )
            self.assertEqual((target / "items.json").read_text(), '{"items": []}')

    def test_runtime_data_upgrade_rejects_symlinked_release_guide_tree(self):
        import tempfile

        previous_commit = "a" * 40
        target_commit = "b" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release_data = root / "release" / "nocturne" / "data"
            release_data.mkdir(parents=True)
            outside = root / "outside"
            outside.mkdir()
            (outside / "guide.md").write_text("unsafe", encoding="utf-8")
            (release_data / "guides").symlink_to(outside, target_is_directory=True)

            previous = root / "runtime-data" / previous_commit
            previous.mkdir(parents=True)
            (previous / ".nocturne-release.json").write_text(
                json.dumps({"commit": previous_commit}), encoding="utf-8"
            )
            target = root / "runtime-data" / target_commit
            with patch.object(deploy, "RELEASE_COMMIT", target_commit), patch.object(
                deploy.os, "chown"
            ), self.assertRaises(RuntimeError):
                deploy.prepare_runtime_data_from_previous(
                    root / "release", previous, target, previous_commit,
                    service_uid=1000, service_gid=1234,
                )

    def test_runtime_data_upgrade_refuses_changed_game_catalogue(self):
        import tempfile

        previous_commit = "a" * 40
        target_commit = "b" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release_data = root / "release" / "nocturne" / "data"
            release_data.mkdir(parents=True)
            (release_data / "items.json").write_text('{"new": true}', encoding="utf-8")
            previous = root / "runtime-data" / previous_commit
            previous.mkdir(parents=True)
            (previous / ".nocturne-release.json").write_text(
                json.dumps({"commit": previous_commit}), encoding="utf-8"
            )
            (previous / "items.json").write_text('{"old": true}', encoding="utf-8")
            target = root / "runtime-data" / target_commit

            with patch.object(deploy, "RELEASE_COMMIT", target_commit), patch.object(
                deploy.os, "chown"
            ), self.assertRaises(RuntimeError):
                deploy.prepare_runtime_data_from_previous(
                    root / "release",
                    previous,
                    target,
                    previous_commit,
                    service_uid=1000,
                    service_gid=1234,
                )

    def test_failed_runtime_data_is_quarantined_and_never_reused(self):
        import stat
        import tempfile

        release_commit = "c" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            runtime_data = root / release_commit
            runtime_data.mkdir()
            (runtime_data / ".nocturne-release.json").write_text(
                json.dumps({"commit": release_commit}), encoding="utf-8"
            )
            private_data = runtime_data / "private_data"
            private_data.mkdir()
            secret_note = private_data / "chronicle.json"
            secret_note.write_text('{"memory": "preserve"}', encoding="utf-8")

            with patch.object(deploy, "RELEASE_COMMIT", release_commit), patch.object(
                deploy.os, "chown"
            ):
                archived = deploy.quarantine_failed_runtime_data(
                    runtime_data, "20261220T164500Z"
                )

            self.assertIsNotNone(archived)
            self.assertFalse(runtime_data.exists())
            self.assertEqual(
                (archived / "private_data" / "chronicle.json").read_text(),
                '{"memory": "preserve"}',
            )
            self.assertEqual(stat.S_IMODE(archived.stat().st_mode), 0o700)

            with patch.object(deploy, "RELEASE_COMMIT", release_commit), patch.object(
                deploy.os, "chown"
            ), self.assertRaises(RuntimeError):
                deploy.prepare_runtime_data_from_previous(
                    root / "release",
                    root / "previous",
                    archived,
                    "a" * 40,
                    service_uid=1000,
                    service_gid=1234,
                )

    def test_runtime_smoke_uses_isolated_copy_of_predeploy_backup(self):
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            live_db = root / "data" / "nocturne.sqlite3"
            live_db.parent.mkdir()
            live_db.write_bytes(b"live-database-must-not-be-opened")
            backup_dir = root / "backups"
            backup_dir.mkdir()
            snapshot = backup_dir / "predeploy.sqlite3"
            snapshot.write_bytes(b"predeploy-snapshot")
            release = root / "release"
            release.mkdir()
            runtime_data = root / "runtime-data"
            runtime_data.mkdir()
            assets = root / "assets"
            observed = {}

            def fake_run(command, **kwargs):
                smoke_db = Path(command[-4])
                observed["path"] = smoke_db
                observed["exists_during_run"] = smoke_db.is_file()
                observed["bytes"] = smoke_db.read_bytes()
                observed["live_path_used"] = str(live_db) in command
                return json.dumps({
                    "schema_version": 7,
                    "core_v2_query_ok": True,
                    "conclave_title_guide_found": True,
                    "academy_archive_guide_found": True,
                    "academy_archive_deep_dive_found": True,
                    "archive_arena_guide_found": True,
                    "archive_guild_guide_found": True,
                    "archive_pets_guide_found": True,
                    "archive_conclave_guide_found": True,
                    "guide_files_indexed": {"bundled_guides": 7},
                })

            with patch.object(deploy, "LIVE_DB", live_db), patch.object(
                deploy, "ASSETS_DIR", assets
            ), patch.object(deploy, "run", side_effect=fake_run), patch.object(
                deploy.os, "chown"
            ):
                report = deploy.smoke_test_runtime(
                    release, runtime_data, service_uid=1000, service_gid=1000,
                    database_snapshot=snapshot,
                )

            self.assertTrue(report["core_v2_query_ok"])
            self.assertTrue(report["conclave_title_guide_found"])
            self.assertTrue(report["academy_archive_guide_found"])
            self.assertTrue(report["academy_archive_deep_dive_found"])
            self.assertTrue(report["archive_arena_guide_found"])
            self.assertTrue(report["archive_guild_guide_found"])
            self.assertTrue(report["archive_pets_guide_found"])
            self.assertTrue(report["archive_conclave_guide_found"])
            self.assertTrue(observed["exists_during_run"])
            self.assertEqual(observed["bytes"], b"predeploy-snapshot")
            self.assertFalse(observed["live_path_used"])
            self.assertNotEqual(observed["path"], live_db)
            self.assertFalse(observed["path"].exists())
            self.assertEqual(live_db.read_bytes(), b"live-database-must-not-be-opened")

    def test_readiness_accepts_systemd_execstart_when_mainpid_is_a_wrapper(self):
        from types import SimpleNamespace

        expected = "/opt/nocturne/releases/new/nocturne_bot.py"
        props = {
            "ActiveState": "active",
            "SubState": "running",
            "MainPID": "123",
            "NRestarts": "0",
            "ExecStart": f"{{ path=/opt/nocturne/releases/new/.venv/bin/python ; argv[]=/opt/nocturne/releases/new/.venv/bin/python -u {expected} ; }}",
        }
        with patch.object(deploy, "systemd_properties", return_value=props), patch.object(
            Path, "read_bytes", return_value=b"/usr/bin/python3\0"
        ), patch.object(
            deploy.subprocess, "run", return_value=SimpleNamespace(stdout="NOCTURNE_STICKERS catalog=/opt/nocturne/data/stickers/nocturne_stickers.json available=True loaded=18\\nNOCTURNE ready.")
        ), patch("builtins.print") as mocked_print:
            healthy, detail = deploy.wait_for_service(
                expected, "2026-12-20 16:40:00 UTC", timeout=1
            )

        self.assertTrue(healthy)
        self.assertEqual(detail, "0")
        mocked_print.assert_any_call(
            "NOCTURNE_STARTUP_DIAGNOSTIC=NOCTURNE_STICKERS catalog=/opt/nocturne/data/stickers/nocturne_stickers.json available=True loaded=18"
        )

    def test_incomplete_release_is_quarantined_without_deleting_it(self):
        import stat
        import tempfile
        from types import SimpleNamespace

        commit = "d" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / commit
            release.mkdir()
            marker = release / "partial-download.txt"
            marker.write_text("preserve for diagnosis", encoding="utf-8")
            original_stat = Path.stat

            def fake_stat(path, *args, **kwargs):
                if path == release:
                    return SimpleNamespace(st_uid=0, st_mode=stat.S_IFDIR | 0o755)
                return original_stat(path, *args, **kwargs)

            with patch.object(deploy, "RELEASES_ROOT", root), patch.object(
                deploy, "RELEASE_COMMIT", commit
            ), patch.object(
                deploy, "systemd_properties", return_value={"WorkingDirectory": str(root / "active")}
            ), patch.object(
                deploy.os, "chown"
            ), patch.object(Path, "stat", fake_stat):
                archived = deploy.quarantine_incomplete_release(release)

            self.assertFalse(release.exists())
            self.assertTrue(archived.is_dir())
            self.assertEqual(
                (archived / "partial-download.txt").read_text(encoding="utf-8"),
                "preserve for diagnosis",
            )
            self.assertTrue(archived.name.startswith(".incomplete-" + commit))

    def test_incomplete_release_quarantine_refuses_active_release(self):
        import stat
        import tempfile
        from types import SimpleNamespace

        commit = "e" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / commit
            release.mkdir()
            original_stat = Path.stat

            def fake_stat(path, *args, **kwargs):
                if path == release:
                    return SimpleNamespace(st_uid=0, st_mode=stat.S_IFDIR | 0o755)
                return original_stat(path, *args, **kwargs)

            with patch.object(deploy, "RELEASES_ROOT", root), patch.object(
                deploy, "RELEASE_COMMIT", commit
            ), patch.object(
                deploy, "systemd_properties", return_value={"WorkingDirectory": str(release)}
            ), patch.object(Path, "stat", fake_stat), self.assertRaises(RuntimeError):
                deploy.quarantine_incomplete_release(release)
            self.assertTrue(release.is_dir())


    def test_runtime_data_upgrade_keeps_broadcast_template_in_release_code(self):
        import tempfile

        previous_commit = "a" * 40
        target_commit = "b" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            release = root / "release"
            release_data = release / "nocturne" / "data"
            release_data.mkdir(parents=True)
            (release_data / "items.json").write_text('{"items": []}', encoding="utf-8")

            # Static campaign copy ships with the immutable release, not with
            # mutable runtime-data that must be migrated between deployments.
            code_template = release / "nocturne" / "broadcasts" / "new-year-2027.html"
            code_template.parent.mkdir(parents=True)
            code_template.write_text("<b>New Year</b>", encoding="utf-8")

            previous = root / "runtime-data" / previous_commit
            previous.mkdir(parents=True)
            (previous / ".nocturne-release.json").write_text(
                json.dumps({"commit": previous_commit}), encoding="utf-8"
            )
            (previous / "items.json").write_text('{"items": []}', encoding="utf-8")

            target = root / "runtime-data" / target_commit
            with patch.object(deploy, "RELEASE_COMMIT", target_commit), patch.object(
                deploy.os, "chown"
            ):
                deploy.prepare_runtime_data_from_previous(
                    release, previous, target, previous_commit,
                    service_uid=1000, service_gid=1234,
                )

            self.assertTrue(code_template.is_file())
            self.assertTrue((target / "items.json").is_file())
            self.assertFalse((release_data / "broadcasts").exists())
            self.assertFalse((target / "broadcasts").exists())


if __name__ == "__main__":
    unittest.main()
