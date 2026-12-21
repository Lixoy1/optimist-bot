from __future__ import annotations

import re
import unittest
from pathlib import Path


INSTALLER = Path(__file__).resolve().parents[1] / "ops" / "install_nocturne_existing_ssh_gateway.sh"


class NocturneSshGatewayInstallerTests(unittest.TestCase):
    def test_embedded_authorized_keys_editor_compiles(self) -> None:
        source = INSTALLER.read_text(encoding="utf-8")
        match = re.search(r"<<'PY'\n(.*?)\nPY\n", source, flags=re.DOTALL)
        self.assertIsNotNone(match, "Installer must contain its authorized_keys editor heredoc.")
        assert match is not None
        compile(match.group(1), str(INSTALLER) + ":authorized_keys_editor", "exec")

    def test_installer_uses_effective_sshd_authorized_keys_paths(self) -> None:
        source = INSTALLER.read_text(encoding="utf-8")
        self.assertIn('"-T", "-C", context', source)
        self.assertIn('.replace("%h", str(ops_home))', source)
        self.assertIn('.replace("%u", ops_user)', source)
        self.assertIn('.replace("%U", str(account.pw_uid))', source)

    def test_installer_has_local_dynamic_gateway_self_test(self) -> None:
        source = INSTALLER.read_text(encoding="utf-8")
        self.assertIn("DYNAMIC_RELEASE_SHA=enabled", source)
        self.assertIn("GATEWAY_SELFTEST=", source)

    def test_installer_supports_multiple_distinct_legacy_commands(self) -> None:
        source = INSTALLER.read_text(encoding="utf-8")
        self.assertIn("legacy_argv_by_profile", source)
        self.assertIn("Legacy NOCTURNE command profiles retained", source)
        self.assertIn("command=\"{gateway_path} --profile={profile}\"", source)
        self.assertNotIn("Multiple different NOCTURNE forced commands", source)


if __name__ == "__main__":
    unittest.main()
