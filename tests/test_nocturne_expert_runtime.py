import json
import unittest

from nocturne.expert.runtime import (
    _safe_fallback,
    build_expert_contract,
    complete_expert_reply,
    should_use_expert_contract,
)
from nocturne.expert.validation import ValidationResult


def envelope(text, *, fact_ids=None, status_mode="lookup", claim_kind="numeric"):
    fact_ids = fact_ids or []
    claims = []
    if text:
        claims.append({
            "claim_id": "c1",
            "text": text,
            "kind": claim_kind,
            "fact_ids": fact_ids,
            "relation_ids": [],
            "calculation_ids": [],
            "assumptions": [],
        })
    return json.dumps({
        "text": text,
        "mode": status_mode,
        "used_fact_ids": fact_ids,
        "used_relation_ids": [],
        "used_calculation_ids": [],
        "claims": claims,
        "images": [],
        "confidence_note": "evidence checked",
        "chosen_memory_id": None,
    }, ensure_ascii=False)


class FakeLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def complete(self, messages, *, task="chat", max_tokens=1200):
        self.calls.append({"messages": messages, "task": task, "max_tokens": max_tokens})
        return self.responses.pop(0)


class ExpertRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.facts = [{
            "fact_id": "f_blood",
            "status": "official",
            "predicate": "blood_cost",
            "value": {"amount": 120000, "unit": "Blood"},
        }]

    def test_casual_dialogue_stays_on_plain_text_path(self):
        self.assertFalse(should_use_expert_contract("Привет, как дела?"))
        self.assertTrue(should_use_expert_contract("Как лучше прокачивать Смотрителя?"))
        self.assertTrue(should_use_expert_contract("Объясни систему господства: сила, влияние, ресурсы и их применение."))
        self.assertFalse(should_use_expert_contract("Полина"))
        self.assertTrue(should_use_expert_contract("А теперь сравни эти варианты.", has_game_context=True))
        self.assertFalse(should_use_expert_contract("Посмотри этот скриншот", has_game_context=True, is_vision=True))

    def test_non_numeric_evidence_failure_does_not_use_numeric_refusal(self):
        result = ValidationResult(
            ok=False,
            errors=[{"layer": "L3", "code": "evidence_does_not_support_claim", "detail": "c1"}],
            parsed={"mode": "explain"},
        )
        fallback = _safe_fallback(result)
        self.assertIn("цепочки механики", fallback)
        self.assertNotIn("точную игровую цифру", fallback)

    def test_contract_lists_only_offered_evidence_ids(self):
        prompt = build_expert_contract(
            offered_facts=self.facts,
            offered_relations=[{"relation_id": "r_pair", "status": "confirmed", "relation_type": "paired_with"}],
            offered_calculations=[{"calculation_id": "calc:current", "result": "Всего 120000"}],
            offered_memories=[],
        )
        self.assertIn("f_blood", prompt)
        self.assertIn("r_pair", prompt)
        self.assertIn("calc:current", prompt)
        self.assertIn("не используй личную легенду", prompt)

    def test_contract_explains_evidence_review_rules(self):
        prompt = build_expert_contract(
            offered_facts=[{
                "fact_id": "f_1", "status": "official", "predicate": "level",
                "value": 10,
                "evidence": [{
                    "evidence_id": "ev_1", "stance": "supports",
                    "review_status": "unreviewed", "source_title": "Test source",
                    "excerpt": "Unreviewed extract",
                }],
            }],
            offered_relations=[],
            offered_calculations=[{
                "calculation_id": "calc_1", "result": 10, "executable": False,
            }],
        )
        self.assertIn("review=unreviewed", prompt)
        self.assertIn("ev_1", prompt)
        self.assertIn("Отклонённое или ограниченное evidence никогда не подтверждает claim", prompt)
        self.assertIn("executable=false", prompt)

    async def test_valid_answer_is_unwrapped_to_natural_text(self):
        text = "Для перехода понадобится 120000 единиц крови."
        llm = FakeLLM([envelope(text, fact_ids=["f_blood"])])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."}, {"role": "user", "content": "Сколько крови?"}],
            offered_facts=self.facts,
        )
        self.assertTrue(result.validated)
        self.assertEqual(result.text, text)
        self.assertEqual(result.attempts, 1)
        self.assertNotIn('"used_fact_ids"', result.text)

    async def test_invalid_answer_gets_one_repair_attempt(self):
        bad = envelope("Понадобится 999999 крови.", fact_ids=["f_blood"])
        good_text = "В доступной записи указано 120000 единиц крови."
        good = envelope(good_text, fact_ids=["f_blood"])
        llm = FakeLLM([bad, good])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."}, {"role": "user", "content": "Сколько крови?"}],
            offered_facts=self.facts,
            repair_attempts=1,
        )
        self.assertTrue(result.validated)
        self.assertEqual(result.text, good_text)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(len(llm.calls), 2)
        self.assertIn("Ошибки проверки", llm.calls[1]["messages"][-1]["content"])

    async def test_invalid_draft_is_never_returned_after_failed_repair(self):
        bad = envelope("Понадобится 999999 крови.", fact_ids=["f_blood"])
        llm = FakeLLM([bad, bad])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."}, {"role": "user", "content": "Сколько крови?"}],
            offered_facts=self.facts,
            repair_attempts=1,
        )
        self.assertFalse(result.validated)
        self.assertEqual(result.attempts, 2)
        self.assertNotIn("999999", result.text)
        self.assertIn("Не хочу выдавать предположение", result.text)

    async def test_invalid_json_uses_plain_language_recovery(self):
        llm = FakeLLM([
            "I can help with that, but here is the answer:",
            "The answer is about dominance and resources.",
            "Господство объединяет характеристики лорда и развитие его ресурсов. "
            "Сила, влияние и остальные показатели выполняют разные игровые задачи; "
            "точные эффекты нужно сверять с описанием каждого показателя в игре.",
        ])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."}, {"role": "user", "content": "Объясни господство."}],
            offered_facts=self.facts,
            repair_attempts=1,
        )
        self.assertFalse(result.validated)
        self.assertIn("Господство объединяет", result.text)
        self.assertEqual(len(llm.calls), 3)
        self.assertIn("ФОРМАТ РЕЗЕРВНОГО ОТВЕТА", llm.calls[2]["messages"][0]["content"])

    async def test_markdown_fenced_json_is_recovered(self):
        text = "Для перехода понадобится 120000 единиц крови."
        fence = chr(96) * 3
        wrapped = fence + "json\n" + envelope(text, fact_ids=["f_blood"]) + "\n" + fence
        llm = FakeLLM([wrapped])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."}, {"role": "user", "content": "Сколько крови?"}],
            offered_facts=self.facts,
            repair_attempts=0,
        )
        self.assertTrue(result.validated)
        self.assertEqual(result.text, text)


if __name__ == "__main__":
    unittest.main()
