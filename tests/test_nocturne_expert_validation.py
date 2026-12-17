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
        text = "По данным сообщества, в профиле указано 120000 Blood."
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

    def test_rejected_evidence_cannot_support_a_claim(self):
        facts = [{
            "fact_id": "f_rejected",
            "value": "A game rule",
            "status": "official",
            "evidence": [{
                "stance": "supports",
                "review_status": "rejected",
                "source_title": "Rejected source",
            }],
        }]
        text = "Это правило действует."
        result = validate_reply(
            self.reply(text, [self.claim(text, kind="fact", fact_ids=["f_rejected"])]),
            offered_facts=facts,
        )
        self.assertFalse(result.ok)
        self.assertTrue(any(
            error["code"] == "fact_without_usable_evidence"
            for error in result.errors
        ))

    def test_unreviewed_evidence_remains_usable_without_refusal(self):
        facts = [{
            "fact_id": "f_unreviewed",
            "value": "A game rule",
            "status": "official",
            "evidence": [{
                "stance": "supports",
                "review_status": "unreviewed",
                "source_title": "Search extract",
            }],
        }]
        text = "Это правило используется в игровом процессе."
        result = validate_reply(
            self.reply(text, [self.claim(text, kind="fact", fact_ids=["f_unreviewed"])]),
            offered_facts=facts,
        )
        self.assertTrue(result.ok, result.errors)
        self.assertTrue(any(
            warning.startswith("L4:evidence_not_independently_reviewed")
            for warning in result.warnings
        ))

    def test_contradictory_evidence_is_retained_as_warning(self):
        facts = [{
            "fact_id": "f_conflict",
            "value": "A game rule",
            "status": "official",
            "evidence": [
                {"stance": "supports", "review_status": "reviewed"},
                {"stance": "contradicts", "review_status": "reviewed"},
            ],
        }]
        text = "Это правило действует."
        result = validate_reply(
            self.reply(text, [self.claim(text, kind="fact", fact_ids=["f_conflict"])]),
            offered_facts=facts,
        )
        self.assertTrue(result.ok, result.errors)
        self.assertTrue(any(
            warning.startswith("L4:contradictory_evidence_present")
            for warning in result.warnings
        ))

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

    def test_refusal_phrases_are_rejected(self):
        for phrase in (
            "Я не знаю.",
            "Это не подтверждено.",
            "Данных недостаточно.",
        ):
            result = validate_reply(
                self.reply(phrase, [self.claim(phrase, kind="opinion")]),
                offered_facts=self.facts,
            )
            self.assertFalse(result.ok, phrase)
            self.assertTrue(any(
                error["code"] == "banned_phrase"
                for error in result.errors
            ), phrase)

    def test_banned_meta_phrase_fails(self):
        text = "Согласно базе знаний, ответ такой."
        result = validate_reply(self.reply(text, [self.claim(text, kind="opinion")]), offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["layer"] == "L6" for error in result.errors))

    def test_null_memory_is_valid(self):
        text = "Просто отвечаю по делу."
        result = validate_reply(self.reply(text, [], mode="explain"), offered_facts=self.facts, offered_memories=[])
        self.assertTrue(result.ok, result.errors)

    def test_archive_numeric_claim_requires_archive_qualification(self):
        facts = [{"fact_id": "f_archive", "value": {"amount": 120000}, "status": "archive_record"}]
        text = "В архивной записи указано 120000 единиц."
        claim = self.claim(text, fact_ids=["f_archive"])
        result = validate_reply(self.reply(text, [claim]), offered_facts=facts)
        self.assertTrue(result.ok, result.errors)

        unqualified = "Требуется 120000 единиц."
        claim = self.claim(unqualified, fact_ids=["f_archive"])
        result = validate_reply(self.reply(unqualified, [claim]), offered_facts=facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["code"] == "weak_evidence_without_hedge" for error in result.errors))

    def test_personal_legend_requires_an_offered_private_memory_reference(self):
        text = "Полина оставила во мне светлое воспоминание."
        claim = self.claim(text, kind="opinion")
        result = validate_reply(
            self.reply(text, [claim], mode="polina_echo"),
            offered_facts=self.facts,
            offered_memories=[],
        )
        self.assertFalse(result.ok)
        self.assertTrue(any(error["code"] == "private_memory_not_authorized" for error in result.errors))

        reply = self.reply(text, [claim], mode="polina_echo")
        reply["chosen_memory_id"] = "owner:polina_lore"
        result = validate_reply(
            reply,
            offered_facts=self.facts,
            offered_memories=["owner:polina_lore"],
        )
        self.assertTrue(result.ok, result.errors)

    def test_player_input_number_must_be_attributed_to_the_player(self):
        facts = [{"fact_id": "player_level", "value": {"level": 350}, "status": "user_provided"}]
        unqualified = "Твой уровень — 350."
        result = validate_reply(
            self.reply(unqualified, [self.claim(unqualified, fact_ids=["player_level"])]),
            offered_facts=facts,
        )
        self.assertFalse(result.ok)
        self.assertTrue(any(error["code"] == "weak_evidence_without_hedge" for error in result.errors))

        attributed = "По твоим словам, твой уровень — 350."
        result = validate_reply(
            self.reply(attributed, [self.claim(attributed, fact_ids=["player_level"])]),
            offered_facts=facts,
        )
        self.assertTrue(result.ok, result.errors)

    def test_invalid_json_fails(self):
        result = validate_reply("{broken", offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertEqual(result.errors[0]["code"], "invalid_json")


if __name__ == "__main__":
    unittest.main()
