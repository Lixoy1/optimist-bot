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

    def test_qualified_hypothesis_numeric_claim_is_allowed_as_provisional(self):
        text = "Предварительно, вероятно, потребуется 45 предметов."
        result = validate_reply(self.reply(text, [self.claim(text, fact_ids=["f_hyp"])]), offered_facts=self.facts)
        self.assertTrue(result.ok, result.errors)
        self.assertTrue(any("hypothesis_numeric_claim" in warning for warning in result.warnings))

    def test_unqualified_hypothesis_numeric_claim_still_fails(self):
        text = "Потребуется 45 предметов."
        result = validate_reply(self.reply(text, [self.claim(text, fact_ids=["f_hyp"])]), offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["code"] == "hypothesis_cannot_support_number" for error in result.errors))

    def test_unknown_fact_reference_fails(self):
        text = "Факт неизвестен."
        claim = self.claim(text, kind="fact", fact_ids=["missing"])
        result = validate_reply(self.reply(text, [claim]), offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(error["layer"] == "L2" for error in result.errors))

    def test_weak_community_claim_without_inline_hedge_is_allowed_with_warning(self):
        text = "Это полезная стратегия развития."
        claim = self.claim(text, kind="recommendation", fact_ids=["f_other"])
        result = validate_reply(self.reply(text, [claim], mode="recommend"), offered_facts=self.facts)
        self.assertTrue(result.ok, result.errors)
        self.assertTrue(any("weak_evidence_without_response_qualification" in warning for warning in result.warnings))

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
        result = validate_reply(self.reply(text, [], mode="explain"), offered_facts=self.facts, offered_memories=[])
        self.assertTrue(result.ok, result.errors)

    def test_wiki_cyrillic_qualification_is_accepted_for_community_fact(self):
        facts = [{"fact_id": "wiki:banquet", "value": 20, "status": "community"}]
        text = "По данным Вики, банкет открывается на 20-й главе исследования."
        claim = self.claim(text, fact_ids=["wiki:banquet"])
        result = validate_reply(self.reply(text, [claim]), offered_facts=facts)
        self.assertTrue(result.ok, result.errors)

    def test_archive_numeric_claim_is_not_blocked_by_missing_inline_hedge(self):
        facts = [{"fact_id": "f_archive", "value": {"amount": 120000}, "status": "archive_record"}]
        text = "В архивной записи указано 120000 единиц."
        claim = self.claim(text, fact_ids=["f_archive"])
        result = validate_reply(self.reply(text, [claim]), offered_facts=facts)
        self.assertTrue(result.ok, result.errors)

        unqualified = "Требуется 120000 единиц."
        claim = self.claim(unqualified, fact_ids=["f_archive"])
        result = validate_reply(self.reply(unqualified, [claim]), offered_facts=facts)
        self.assertTrue(result.ok, result.errors)
        self.assertTrue(any("weak_evidence_without_response_qualification" in warning for warning in result.warnings))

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


    def test_rejected_evidence_cannot_support_a_claim(self):
        facts = [{
            "fact_id": "f_rejected", "value": {"amount": 120000}, "status": "official",
            "evidence": [{
                "evidence_id": "ev_rejected", "stance": "supports",
                "review_status": "rejected",
            }],
        }]
        text = "В источнике указано 120000 единиц."
        claim = self.claim(text, fact_ids=["f_rejected"])
        result = validate_reply(self.reply(text, [claim]), offered_facts=facts)
        self.assertFalse(result.ok)
        self.assertTrue(any(
            error["code"] == "rejected_evidence_cannot_support_claim"
            for error in result.errors
        ))

    def test_rejected_link_does_not_cancel_a_separate_reviewed_support(self):
        facts = [{
            "fact_id": "f_mixed", "value": {"amount": 120000}, "status": "community",
            "evidence": [
                {"evidence_id": "ev_rejected", "stance": "supports", "review_status": "rejected"},
                {"evidence_id": "ev_reviewed", "stance": "supports", "review_status": "reviewed", "url_status": "verified_opened"},
            ],
        }]
        text = "По данным сообщества, в записи указано 120000 единиц."
        result = validate_reply(
            self.reply(text, [self.claim(text, fact_ids=["f_mixed"])]),
            offered_facts=facts,
        )
        self.assertTrue(result.ok, result.errors)

    def test_unreviewed_evidence_is_uncertain_not_false(self):
        facts = [{
            "fact_id": "f_unreviewed", "value": {"amount": 120000}, "status": "official",
            "evidence": [{
                "evidence_id": "ev_unreviewed", "stance": "supports",
                "review_status": "unreviewed",
            }],
        }]
        qualified = "Предварительно, в записи указано 120000 единиц."
        result = validate_reply(
            self.reply(qualified, [self.claim(qualified, fact_ids=["f_unreviewed"])]),
            offered_facts=facts,
        )
        self.assertTrue(result.ok, result.errors)

        unqualified = "В записи указано 120000 единиц."
        result = validate_reply(
            self.reply(unqualified, [self.claim(unqualified, fact_ids=["f_unreviewed"])]),
            offered_facts=facts,
        )
        self.assertFalse(result.ok)
        self.assertTrue(any(
            error["code"] == "weak_evidence_without_hedge"
            for error in result.errors
        ))

    def test_unverified_source_url_is_qualified_even_when_record_was_reviewed(self):
        facts = [{
            "fact_id": "f_url_unverified", "value": {"amount": 120000}, "status": "official",
            "evidence": [{
                "evidence_id": "ev_url_unverified", "stance": "supports",
                "review_status": "reviewed", "url_status": "search_snippet_only",
            }],
        }]
        text = "Предварительно, в сниппете указано 120000 единиц."
        result = validate_reply(
            self.reply(text, [self.claim(text, fact_ids=["f_url_unverified"])]),
            offered_facts=facts,
        )
        self.assertTrue(result.ok, result.errors)

    def test_contradictory_evidence_does_not_support_a_claim(self):
        facts = [{
            "fact_id": "f_contradiction", "value": {"amount": 120000}, "status": "confirmed",
            "evidence": [{
                "evidence_id": "ev_against", "stance": "contradicts",
                "review_status": "reviewed",
            }],
        }]
        text = "Указано 120000 единиц."
        result = validate_reply(
            self.reply(text, [self.claim(text, fact_ids=["f_contradiction"])]),
            offered_facts=facts,
        )
        self.assertFalse(result.ok)
        self.assertTrue(any(
            error["code"] == "evidence_does_not_support_claim"
            for error in result.errors
        ))

    def test_non_executable_calculation_cannot_be_cited(self):
        text = "Расчёт даёт 120000 единиц."
        reply = self.reply(text, [self.claim(text, kind="numeric")])
        reply["used_calculation_ids"] = ["calc_formula"]
        reply["claims"][0]["calculation_ids"] = ["calc_formula"]
        result = validate_reply(
            reply,
            offered_facts=[],
            offered_calculations=[{
                "calculation_id": "calc_formula", "result": 120000,
                "executable": False,
            }],
        )
        self.assertFalse(result.ok)
        self.assertTrue(any(
            error["code"] == "non_executable_calculation"
            for error in result.errors
        ))

    def test_invalid_json_fails(self):
        result = validate_reply("{broken", offered_facts=self.facts)
        self.assertFalse(result.ok)
        self.assertEqual(result.errors[0]["code"], "invalid_json")


if __name__ == "__main__":
    unittest.main()
