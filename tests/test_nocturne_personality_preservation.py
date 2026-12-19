from __future__ import annotations

import ast
import hashlib
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

# Git blob hashes from the protected NOCTURNE character/privacy files on the
# parent domain-routing branch. Changing these requires a separately reviewed
# character/privacy change, not a knowledge-ontology refactor.
PROTECTED_GIT_BLOB_SHA1 = {
    "nocturne/personality.py": "37b6dd78dcd042cc07e913407416c442f5e68853",
    "nocturne/docs/POLINA_LEGEND.md": "bc6c364f26cf942bc3e3ac328db6eb442be809aa",
    "nocturne/expert/polina_chronicle.py": "4a48d16e0e6d67cd2f4dd5251cc2c1a0cefd45fe",
    "nocturne/expert/private_memory_gate.py": "4625eec4df2a614839f4032c41d22e5c68c8d6f0",
}

FORBIDDEN_IMPORT_PREFIXES = (
    "nocturne.personality",
    "nocturne.expert.runtime",
    "nocturne.expert.polina_chronicle",
    "nocturne.expert.private_memory_gate",
)


def git_blob_sha1(content: bytes) -> str:
    header = f"blob {len(content)}\\0".encode("ascii")
    return hashlib.sha1(header + content).hexdigest()


class NocturnePersonalityPreservationTests(unittest.TestCase):
    def test_canonical_character_and_private_memory_files_are_unchanged(self):
        for relative_path, expected_sha in PROTECTED_GIT_BLOB_SHA1.items():
            with self.subTest(path=relative_path):
                path = ROOT / relative_path
                self.assertTrue(path.is_file(), f"Protected file is missing: {relative_path}")
                actual_sha = git_blob_sha1(path.read_bytes())
                self.assertEqual(
                    actual_sha,
                    expected_sha,
                    f"{relative_path} changed. Character/privacy edits require a separate reviewed change.",
                )

    def test_domain_tools_do_not_import_personality_or_private_memory(self):
        protected_modules = (
            ROOT / "nocturne" / "core_v2" / "domain_audit.py",
            ROOT / "nocturne" / "core_v2" / "domain_validator.py",
        )
        for path in protected_modules:
            with self.subTest(path=str(path.relative_to(ROOT))):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                imported_modules = []
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        imported_modules.extend(alias.name for alias in node.names)
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        imported_modules.append(node.module)
                for imported in imported_modules:
                    self.assertFalse(
                        any(
                            imported == prefix or imported.startswith(prefix + ".")
                            for prefix in FORBIDDEN_IMPORT_PREFIXES
                        ),
                        f"{path.relative_to(ROOT)} must remain independent of {imported}",
                    )

    def test_personality_contract_is_present_and_explicit(self):
        path = ROOT / "nocturne" / "docs" / "PERSONALITY_PRESERVATION.md"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        for required in (
            "75%", "15%", "10%",
            "not a help-desk script",
            "private Polina chronicle",
            "must not replace who is speaking",
        ):
            with self.subTest(phrase=required):
                self.assertIn(required, text)


if __name__ == "__main__":
    unittest.main()
