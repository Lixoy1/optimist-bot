from __future__ import annotations

import json
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RELEASE_BRANCH = "integration/nocturne-unified-20261220"


class NocturneReleaseContractTests(unittest.TestCase):
    def test_installer_targets_unified_release_and_fails_closed_on_missing_package(self):
        installer = (ROOT / "deploy" / "install-nocturne-vps.sh").read_text(encoding="utf-8")
        self.assertIn(f'REPO_BRANCH="{RELEASE_BRANCH}"', installer)
        self.assertIn('[[ ! -e "\${APP_DIR}" ]] || die', installer)
        self.assertIn('[[ -f "\${APP_DIR}/nocturne_bot.py" ]] || die', installer)
        self.assertIn(
            '[[ -f "\${APP_DIR}/nocturne/data/knowledge_base/manifest.json" ]] || die',
            installer,
        )
        self.assertIn(
            '[[ -f "\${APP_DIR}/nocturne/core_v2/__main__.py" ]] || die',
            installer,
        )

    def test_systemd_documentation_points_to_the_same_release_branch(self):
        unit = (ROOT / "deploy" / "systemd" / "nocturne.service").read_text(encoding="utf-8")
        self.assertIn(
            f"/blob/{RELEASE_BRANCH}/docs/NOCTURNE_LAUNCH_RUNBOOK.md",
            unit,
        )
        self.assertNotIn("feature/nocturne-master-v2-integration", unit)

    def test_runbook_uses_the_same_release_branch_and_warns_about_existing_data(self):
        runbook = (ROOT / "docs" / "NOCTURNE_LAUNCH_RUNBOOK.md").read_text(encoding="utf-8")
        self.assertIn(f"Проверенная ветка исходников: \`{RELEASE_BRANCH}\`", runbook)
        self.assertIn(
            f"raw.githubusercontent.com/Lixoy1/optimist-bot/{RELEASE_BRANCH}/deploy/install-nocturne-vps.sh",
            runbook,
        )
        self.assertIn("не сценарий миграции существующих SQLite-баз", runbook)

    def test_p0_memo_matches_the_validated_decision_manifest_metadata(self):
        manifest_path = ROOT / "nocturne" / "data" / "reviews" / "2026-12-19_p0_domain_decisions.json"
        memo_path = ROOT / "nocturne" / "docs" / "P0_STAT_MECHANICS_REVIEW.md"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        memo = memo_path.read_text(encoding="utf-8")

        counts: dict[str, int] = {}
        for row in manifest["decisions"]:
            action = row["decision"]
            counts[action] = counts.get(action, 0) + 1

        self.assertEqual(manifest["audit_snapshot_date"], "2026-12-20")
        self.assertEqual(
            manifest["audit_snapshot_fingerprint"],
            "867659f6a9c7c65e40bd1093c633738a4bb61de51152fb766793bab36d6cf9b9",
        )
        self.assertEqual(counts, {
            "approve": 8,
            "change": 2,
            "needs_evidence": 11,
            "reject": 1,
        })
        self.assertIn("Audit snapshot: \`2026-12-20\`", memo)
        self.assertIn(
            f"Queue fingerprint: \`{manifest['audit_snapshot_fingerprint']}\`",
            memo,
        )
        self.assertIn("10 approve/change decisions (8 \`approve\` and 2 \`change\`)", memo)
        self.assertIn("11 \`needs_evidence\` decisions", memo)
        self.assertIn("\`warning_count=11\`", memo)
        self.assertIn("The 11 unresolved records remain explicitly unreviewed.", memo)
        self.assertRegex(memo, re.compile(r"continuity check only", re.I))


if __name__ == "__main__":
    unittest.main()
