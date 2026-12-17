import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nocturne.expert.validation import validate_reply


class ExpertValidationTests(unittest.TestCase):
    def setUp(self):
        self.facts = [
            {"fact_id": "f_blood", "value": {"amount": 120000, "unit": "Blood"}, "status": "community"},
            {"fact_id": "f_other", "value": {"amount": 300}, "status": "community"},
            {"fact_id": "f_hyp", "value": {"amount": 45}, "status": "hypothesis"},
        ]

    def reply(self, text, claims, mode="lookup"):
        fact_ids = sorted({fid for claim in claims for fid in claim.get("fact_ids", [])})
        return {
            "text": text, "mode": mode, "used_fact_ids": fact_ids,
            "used_relation_ids": [], "used_calculation_ids": [],
            "claims": claims, "images": [], "confidence_note": "По данным сообщества.",
            "chosen_memory_id": None,
        }

    @staticmethod
    def claim(text, kind="numeric", fact_ids=None):
        return {
            "claim_id": "c1", "text": text, "kind": kind,
            "fact_ids": fact_ids or [], "relation_ids": [],
            "calculation_ids": [], "assumptions": [], "confidence": "medium",
        }

    def test_numeric_claim_supported_by_its_fact(self):
        text = "В профиле указано 120000 Blood."
        result = validate_reply(self.reply(text, [self.claim(text, fact_ids=["f_blood"])]), offered_facts=self.facts)
        self.assertTrue(result.ok, result.errors)

    def test_number_from_unrelated_offered_fact_does_not_pass(self):
        text = "В профиле указано 300 Blood."
        result = validate_reply(self.reply(text, [self.claim(text, fact_ids=["f_blood"])]), offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["code"] == "ungrounded_number_for_claim" for error in result.errors))

    def test_number_outside_claim_span_fails(self):
        text = "У тебя 120000 Blood. Советую копить 300."
        result = validate_reply(self.reply(text, [self.claim("У тебя 120000 Blood.", fact_ids=["f_blood"])]), offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["code"] == "number_outside_claim_span" for error in result.errors))

    def test_repeated_number_outside_claim_span_fails(self):
        text = "У тебя 120000 Blood. Советую копить ещё 120000."
        result = validate_reply(self.reply(text, [self.claim("У тебя 120000 Blood.", fact_ids=["f_blood"])]), offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["code"] == "number_outside_claim_span" for error in result.errors))

    def test_hypothesis_cannot_support_numeric_claim(self):
        text = "Вероятно, потребуется 45 предметов."
        result = validate_reply(self.reply(text, [self.claim(text, fact_ids=["f_hyp"])]), offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["code"] == "hypothesis_cannot_support_number" for error in result.errors))

    def test_unknown_fact_reference_fails(self):
        text = "Факт неизвестен."
        claim = self.claim(text, kind="fact", fact_ids=["missing"])
        result = validate_reply(self.reply(text, [claim]), offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["layer"] == "L2" for error in result.errors))

    def test_weak_claim_without_hedge_fails(self):
        text = "Это правило игры."
        claim = self.claim(text, kind="fact", fact_ids=["f_hyp"])
        result = validate_reply(self.reply(text, [claim]), offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["code"] == "weak_evidence_without_hedge" for error in result.errors))

    def test_claim_reference_mismatch_fails(self):
        text = "Проверенный текст без чисел."
        reply = self.reply(text, [self.claim(text, kind="opinion", fact_ids=["f_other"])])
        reply["used_fact_ids"] = []
        result = validate_reply(reply, offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["code"] == "used_fact_ids_claim_mismatch" for error in result.errors))

    def test_banned_meta_phrase_fails(self):
        text = "Согласно базе знаний, ответ такой."
        result = validate_reply(self.reply(text, [self.claim(text, kind="opinion")]), offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["layer"] == "L6" for error in result.errors))

    def test_null_memory_is_valid(self):
        text = "Просто отвечаю по делу."
        result = validate_reply(self.reply(text, [], mode="polina_echo"), offered_facts=self.facts, offered_memories=[])
        self.assertTrue(result.ok, result.errors)

    def test_invalid_json_fails(self):
        result = validate_reply("{broken", offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertEqual(result.errors[0]["code"], "invalid_json")


if __name__ == "__main__":
    unittest.main()
