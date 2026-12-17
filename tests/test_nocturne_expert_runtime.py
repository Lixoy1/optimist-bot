import json
import unittest

from nocturne.expert.runtime import (
    build_expert_contract,
    complete_expert_reply,
    should_use_expert_contract,
)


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
        self.assertTrue(should_use_expert_contract("А теперь сравни эти варианты.", has_game_context=True))
        self.assertFalse(should_use_expert_contract("Посмотри этот скриншот", has_game_context=True, is_vision=True))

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

    def test_contract_explains_provenance_without_refusal_style(self):
        fact = {
            "fact_id": "f_archive",
            "status": "archive_record",
            "predicate": "historic_cost",
            "value": {"amount": 120000},
            "evidence": [{
                "stance": "supports",
                "review_status": "unreviewed",
                "source_title": "Archived game catalogue",
            }],
        }
        prompt = build_expert_contract(
            offered_facts=[fact],
            offered_relations=[],
            offered_calculations=[],
            offered_memories=[],
        )
        self.assertIn("unreviewed", prompt)
        self.assertIn("Archived game catalogue", prompt)
        self.assertIn("Не говори", prompt)
        self.assertIn("лучший практический ответ", prompt)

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
        self.assertIn("Практичный ход", result.text)
        self.assertNotIn("я не знаю", result.text.casefold())
        self.assertNotIn("не подтверждено", result.text.casefold())
        self.assertNotIn("данных недостаточно", result.text.casefold())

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
