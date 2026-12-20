from __future__ import annotations

import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_IMPORT_PREFIXES = (
    "nocturne.personality",
    "nocturne.expert.runtime",
    "nocturne.expert.polina_chronicle",
    "nocturne.expert.private_memory_gate",
)

PROTECTED_FILES = (
    "nocturne/docs/POLINA_LEGEND.md",
    "nocturne/expert/polina_chronicle.py",
    "nocturne/expert/private_memory_gate.py",
)


class NocturnePersonalityPreservationTests(unittest.TestCase):
    def test_canonical_personality_keeps_its_voice_and_conversation_invariants(self):
        path = ROOT / "nocturne" / "personality.py"
        self.assertTrue(path.is_file())
        text = path.read_text(encoding="utf-8")
        for required in (
            "75%", "15%", "10%",
            "## Живой собеседник, а не справочник",
            "## Опытный игрок и стратег",
            "Серьёзный личный вопрос получает серьёзный ответ.",
            "Никогда не раскрывай приватную хронику",
            "Не заканчивай каждый ответ вопросом.",
            "зелёными глазами",
            "пусечка",
        ):
            with self.subTest(phrase=required):
                self.assertIn(required, text)

    def test_public_legend_and_private_memory_boundary_files_remain_present(self):
        for relative_path in PROTECTED_FILES:
            with self.subTest(path=relative_path):
                self.assertTrue((ROOT / relative_path).is_file())

    def test_public_polina_legend_keeps_emotional_depth_without_claiming_real_world_facts(self):
        path = ROOT / "nocturne" / "docs" / "POLINA_LEGEND.md"
        text = path.read_text(encoding="utf-8").casefold()
        for required in ("зелёными глазами", "пусечка", "эмоциональный", "не ожидание возвращения"):
            with self.subTest(phrase=required):
                self.assertIn(required, text)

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
            "green eyes",
            "must not replace who is speaking",
        ):
            with self.subTest(phrase=required):
                self.assertIn(required, text)


if __name__ == "__main__":
    unittest.main()
