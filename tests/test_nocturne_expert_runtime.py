import json
import unittest

from nocturne.expert.runtime import (
    _numeric_evidence_sets,
    _safe_fallback,
    build_expert_contract,
    build_expert_natural_language_context,
    _strip_unsolicited_source_narration,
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
        fallback = _safe_fallback(result, expects_numeric_answer=False)
        self.assertIn("цепочки механики", fallback)
        self.assertNotIn("точную игровую цифру", fallback)

    def test_numeric_validation_error_on_non_numeric_question_uses_non_numeric_fallback(self):
        result = ValidationResult(
            ok=False,
            errors=[{"layer": "L3", "code": "ungrounded_number_for_claim", "detail": "c1"}],
            parsed={"mode": "lookup"},
        )
        fallback = _safe_fallback(result, expects_numeric_answer=False)
        self.assertNotIn("игровое значение", fallback)
        self.assertNotIn("расчёта", fallback)

    def test_numeric_validation_error_uses_numeric_fallback_only_for_numeric_questions(self):
        result = ValidationResult(
            ok=False,
            errors=[{"layer": "L3", "code": "ungrounded_number_for_claim", "detail": "c1"}],
            parsed={"mode": "lookup"},
        )
        self.assertIn(
            "Точное игровое значение",
            _safe_fallback(result, expects_numeric_answer=True),
        )
        self.assertNotIn(
            "игровое значение",
            _safe_fallback(result, expects_numeric_answer=False),
        )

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
        self.assertIn("никаких «по гайдам»", prompt)
        self.assertIn("происхождение фактов остаются внутренними", prompt)
        self.assertIn("Сила (Strength)", prompt)
        self.assertIn("Смотритель (Warden)", prompt)
        self.assertIn("Партнёр (Lover)", prompt)
        self.assertIn("Наследник (Heir)", prompt)
        self.assertIn("Боевая мощь (Power)", prompt)
        self.assertIn("Господство (Dominance)", prompt)
        self.assertIn("Не требуй подтверждения от разработчика", prompt)
        self.assertIn("Не выводи рост Power автоматически", prompt)

    def test_natural_language_context_uses_russian_localized_terms_first(self):
        prompt = build_expert_natural_language_context(
            offered_facts=[{
                "fact_id": "f_warden",
                "status": "community",
                "predicate": "Warden overview",
                "value": "A Warden has Strength and Power.",
            }],
        )
        self.assertIn("Смотритель (Warden)", prompt)
        self.assertIn("Партнёр (Lover)", prompt)
        self.assertIn("Наследник (Heir)", prompt)
        self.assertIn("Боевая мощь (Power)", prompt)
        self.assertIn("Господство (Dominance)", prompt)
        self.assertIn("Арена (Arena)", prompt)
        self.assertIn("Кровавый прилив (Bloodtide)", prompt)
        self.assertIn("Летучие мыши (Bats)", prompt)
        self.assertIn("Английское название давай в скобках", prompt)


    def test_unknown_fact_status_is_provisional_and_unexecutable_calculation_is_ignored(self):
        facts = [{
            "fact_id": "guide:unknown",
            "status": "new_unmapped_status",
            "predicate": "fishing guide",
            "value": "Fishing opens after 9 days.",
        }]
        grounded, provisional, hypotheses = _numeric_evidence_sets(
            facts,
            [{"calculation_id": "calc:test", "result": "Fishing needs 42 blood."}],
        )
        self.assertNotIn("9", grounded)
        self.assertIn("9", provisional)
        self.assertNotIn("42", grounded)
        self.assertFalse(hypotheses)

    def test_community_guide_numbers_are_working_evidence_not_auto_provisional(self):
        facts = [{
            "fact_id": "guide:ranking",
            "status": "community",
            "predicate": "event guide",
            "value": "The player guide states the event normally opens after 7 days.",
        }]
        grounded, provisional, hypotheses = _numeric_evidence_sets(facts, [])
        self.assertIn("7", grounded)
        self.assertNotIn("7", provisional)
        self.assertNotIn("7", hypotheses)

    def test_contract_exposes_sources_only_after_explicit_request(self):
        default_prompt = build_expert_contract(
            offered_facts=self.facts, offered_relations=[], offered_calculations=[]
        )
        requested_prompt = build_expert_contract(
            offered_facts=self.facts, offered_relations=[], offered_calculations=[],
            show_sources=True,
        )
        self.assertIn("не называй их и не показывай ссылки без прямого запроса", default_prompt)
        self.assertIn("Пользователь прямо запросил происхождение сведений", requested_prompt)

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
        self.assertEqual(result.attempts, 3)
        self.assertEqual(len(llm.calls), 3)
        self.assertNotIn("999999", result.text)
        self.assertIn("Точное игровое значение", result.text)

    async def test_catalogue_identity_question_uses_exact_entity_record_without_llm(self):
        facts = [{
            "fact_id": "catalogue:wardens:warden_rudra",
            "status": "community",
            "predicate": "catalogue_entry:wardens",
            "value": {
                "display_name": "Рудра",
                "rarity": "5-star",
                "specialty": "strength",
                "collection": "Wild Hunt",
                "associated_lover_display": "Агнейи",
                "talents": None,
            },
        }]
        llm = FakeLLM([])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Рудра из дикой охоты?"}],
            offered_facts=facts,
        )
        self.assertTrue(result.validated)
        self.assertEqual(result.attempts, 0)
        self.assertEqual(llm.calls, [])
        self.assertIn("Рудра — Смотритель", result.text)
        self.assertIn("Дикая охота", result.text)
        self.assertIn("5★", result.text)
        self.assertIn("Сила", result.text)
        self.assertIn("Агнейи", result.text)
        self.assertIn("Специализация", result.text)
        self.assertNotIn("архив", result.text.casefold())
        self.assertNotIn("каталог", result.text.casefold())
        self.assertNotIn("записи", result.text.casefold())

    async def test_fishing_reward_question_does_not_match_short_warden_alias(self):
        facts = [{
            "fact_id": "catalogue:wardens:warden_po",
            "status": "community",
            "predicate": "catalogue_entry:wardens",
            "value": {
                "display_name": "По",
                "rarity": "5-star",
                "specialty": "spirit",
                "collection": "Wild Hunt",
                "talents": None,
            },
        }]
        answer = "За рыбалку можно получить монеты Тёмного озера, очки Aterrimus и случайные награды."
        llm = FakeLLM([answer])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Ну награды какие за рыбалку че не в курсе?"}],
            offered_facts=facts,
            natural_language=True,
        )
        self.assertTrue(result.validated)
        self.assertEqual(len(llm.calls), 1)
        self.assertIn("рыбалку", result.text.casefold())
        self.assertNotIn("По — Смотритель", result.text)
        self.assertNotIn("подтверждение текущего баланса", result.text)

    async def test_personal_portrait_question_bypasses_homonymous_catalogue_lookup(self):
        facts = [{
            "fact_id": "catalogue:wardens:warden_po",
            "status": "community",
            "predicate": "catalogue_entry:wardens",
            "value": {
                "display_name": "По",
                "rarity": "5-star",
                "specialty": "spirit",
                "collection": "Wild Hunt",
                "talents": None,
            },
        }]
        answer = (
            "Банши связана с Полиной в моей истории. Я когда-то знал и любил её; "
            "Луна и «Омут» остались её образами в моей летописи."
        )
        llm = FakeLLM([answer])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Какая она, Банши, которую ты любил?"}],
            offered_facts=facts,
            offered_memories=["legend:polina_core"],
            natural_language=True,
        )
        self.assertTrue(result.validated)
        self.assertEqual(len(llm.calls), 1)
        self.assertIn("Банши", result.text)
        self.assertNotIn("По — Смотритель", result.text)

    async def test_semantic_validation_failure_gets_evidence_constrained_prose_recovery(self):
        bad = envelope("Господство требует 999999 единиц крови.", fact_ids=["f_blood"])
        recovery = (
            "Господство объединяет несколько направлений развития лорда. "
            "Силу и остальные показатели следует рассматривать отдельно."
        )
        llm = FakeLLM([bad, bad, recovery])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Объясни господство."}],
            offered_facts=self.facts,
            repair_attempts=1,
        )
        self.assertFalse(result.validated)
        self.assertIn("Господство объединяет", result.text)
        self.assertNotIn("999999", result.text)
        self.assertEqual(len(llm.calls), 3)
        self.assertIn("Доступные факты:", llm.calls[2]["messages"][0]["content"])
        self.assertIn("plain_text_recovery_after", " ".join(result.warnings))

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
        self.assertIn("РЕЖИМ ВОССТАНОВЛЕНИЯ ПОСЛЕ ПРОВЕРКИ", llm.calls[2]["messages"][0]["content"])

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


    async def test_natural_language_mode_accepts_guide_based_strategy_without_json(self):
        guide = {
            "fact_id": "guide:1",
            "status": "community",
            "predicate": "warden development strategy",
            "value": "Do not split rare resources across many wardens. Focus on one main team and match partners to the target attribute.",
        }
        answer = (
            "Сначала определи основной состав и не распыляй редкие ресурсы между всеми "
            "Смотрителями. Партнёров подбирай под профильные атрибуты команды."
        )
        llm = FakeLLM([answer])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Кого развивать новичку?"}],
            offered_facts=[guide],
            natural_language=True,
        )
        self.assertTrue(result.validated)
        self.assertIn("не распыляй редкие ресурсы", result.text)
        self.assertNotIn("по собранным гайдам", result.text.casefold())
        self.assertNotIn("источник", result.text.casefold())
        self.assertEqual(len(llm.calls), 1)
        self.assertIn("сначала используй найденные", llm.calls[0]["messages"][0]["content"])
        self.assertIn("Не произноси названия файлов", llm.calls[0]["messages"][0]["content"])

    async def test_natural_language_mode_strips_unsolicited_source_narration_but_keeps_advice(self):
        answer = (
            "По собранным гайдам сообщества сначала выбери основного Смотрителя. "
            "Не распыляй редкие ресурсы между всеми. "
            "Вот ссылка на гайд: https://example.com/guide"
        )
        llm = FakeLLM([answer])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Кого развивать?"}],
            offered_facts=[{
                "fact_id": "guide:1", "status": "community",
                "predicate": "progression", "value": "Focus on one main Warden.",
            }],
            natural_language=True,
        )
        self.assertTrue(result.validated)
        self.assertIn("основного Смотрителя", result.text)
        self.assertIn("Не распыляй редкие ресурсы", result.text)
        self.assertNotIn("гайдам", result.text.casefold())
        self.assertNotIn("ссылка", result.text.casefold())
        self.assertNotIn("example.com", result.text)
        self.assertIn("unsolicited_source_narration_removed", result.warnings)


    def test_archive_player_narration_is_removed_but_game_knowledge_survives(self):
        draft = (
            "В архивном сообщении кто-то сказал, что фамильяры усиливают команду в Конклаве. "
            "Поэтому подбирай фамильяров под нужную роль."
        )
        answer, warnings = _strip_unsolicited_source_narration(draft)
        self.assertIn("Фамильяры усиливают команду в Конклаве", answer)
        self.assertIn("подбирай фамильяров под нужную роль", answer)
        self.assertNotIn("архив", answer.casefold())
        self.assertNotIn("кто-то", answer.casefold())
        self.assertNotIn("сообщении", answer.casefold())
        self.assertIn("unsolicited_source_narration_removed", warnings)

        second_draft = "В архиве один игрок отметил, что питомцы полезны в Конклаве."
        second_answer, second_warnings = _strip_unsolicited_source_narration(second_draft)
        self.assertIn("Питомцы полезны в Конклаве", second_answer)
        self.assertNotIn("архив", second_answer.casefold())
        self.assertIn("unsolicited_source_narration_removed", second_warnings)

    async def test_structured_expert_reply_hides_archive_narration(self):
        fact = {
            "fact_id": "guide:conclave-familiars",
            "status": "official",
            "predicate": "familiar_conclave_role",
            "value": "Familiars strengthen the team in Conclave.",
        }
        draft = "В архивном сообщении кто-то сказал, что фамильяры усиливают команду в Конклаве."
        llm = FakeLLM([envelope(draft, fact_ids=["guide:conclave-familiars"], status_mode="explain", claim_kind="fact")])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Как фамильяры помогают в Конклаве?"}],
            offered_facts=[fact],
        )
        self.assertTrue(result.validated)
        self.assertIn("Фамильяры усиливают команду в Конклаве", result.text)
        self.assertNotIn("архив", result.text.casefold())
        self.assertNotIn("кто-то", result.text.casefold())
        self.assertIn("unsolicited_source_narration_removed", result.warnings)

    async def test_explicit_source_request_allows_source_details(self):
        answer = "Этот разбор опирается на конкретный материал."
        llm = FakeLLM([answer])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Откуда ты это взял? Покажи ссылку."}],
            offered_facts=[{
                "fact_id": "guide:1", "status": "community",
                "predicate": "progression", "value": "Focus on one main Warden.",
            }],
            natural_language=True,
        )
        self.assertTrue(result.validated)
        self.assertIn("Пользователь запросил происхождение сведений", llm.calls[0]["messages"][0]["content"])
        self.assertIn("разбор опирается", result.text)

    async def test_natural_language_mode_keeps_numbers_present_in_community_guide(self):
        guide = {
            "fact_id": "guide:ranking",
            "status": "community",
            "predicate": "event guide",
            "value": "Players observed that the ranked event usually opens after 7 days.",
        }
        answer = "Рейтинговое событие обычно открывается примерно через 7 дней; точный срок зависит от расписания сервера."
        llm = FakeLLM([answer])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Когда ожидается рейтинговое событие?"}],
            offered_facts=[guide],
            natural_language=True,
        )
        self.assertTrue(result.validated)
        self.assertIn("7 дней", result.text)
        self.assertFalse(result.text.casefold().startswith("ориентировочно"))
        self.assertNotIn("по наблюдениям игроков", result.text.casefold())
        self.assertNotIn("по гайдам", result.text.casefold())
        self.assertNotIn("точное игровое значение", result.text)

    async def test_natural_language_mode_removes_only_unsupported_numeric_sentence(self):
        guide = {
            "fact_id": "guide:1",
            "status": "community",
            "predicate": "development advice",
            "value": "Prioritize one main warden and avoid spreading rare resources.",
        }
        answer = (
            "Сначала выбери основного Смотрителя и не распыляй редкие ресурсы. "
            "За это ты получишь 999999 очков."
        )
        llm = FakeLLM([answer, answer])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Как лучше развиваться?"}],
            offered_facts=[guide],
            natural_language=True,
        )
        self.assertTrue(result.validated)
        self.assertIn("не распыляй редкие ресурсы", result.text)
        self.assertNotIn("999999", result.text)
        self.assertIn("unsupported_numeric_sentences_removed", result.warnings)

    async def test_natural_language_mode_does_not_expose_private_chronicle_without_memory(self):
        answer = (
            "Сначала развивай одного основного Смотрителя. "
            "Полина всегда выбирала бы другой путь."
        )
        llm = FakeLLM([answer, answer])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Кого качать?"}],
            offered_facts=[],
            natural_language=True,
        )
        self.assertTrue(result.validated)
        self.assertIn("основного Смотрителя", result.text)
        self.assertNotIn("Полина", result.text)

    async def test_natural_language_mode_uses_qualitative_recovery_instead_of_refusal(self):
        bad_answer = "Понадобится 999999 единиц ресурса."
        qualitative = (
            "Начни с основного состава и распределяй редкие ресурсы по приоритету. "
            "Сначала усиливай тех Смотрителей, чьи таланты подходят выбранной стратегии."
        )
        llm = FakeLLM([bad_answer, bad_answer, qualitative])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Что делать новичку?"}],
            offered_facts=[{
                "fact_id": "guide:1",
                "status": "community",
                "predicate": "progression guide",
                "value": "Prioritize a main team and do not spread rare resources.",
            }],
            natural_language=True,
        )
        self.assertTrue(result.validated)
        self.assertIn("основного состава", result.text)
        self.assertNotIn("999999", result.text)
        self.assertEqual(len(llm.calls), 3)

    def test_natural_language_context_places_guides_before_catalogue_records(self):
        from nocturne.expert.runtime import build_expert_natural_language_context
        context = build_expert_natural_language_context(
            offered_facts=[
                {"fact_id": "catalogue:wardens:1", "status": "archive_record",
                 "predicate": "catalogue", "value": "warden card"},
                {"fact_id": "user_input:current", "status": "user_provided",
                 "predicate": "question", "value": "What should I develop?"},
                {"fact_id": "wiki:event", "status": "community",
                 "predicate": "event mechanics", "value": "event rewards"},
                {"fact_id": "guide:1", "status": "community",
                 "predicate": "guide progression", "value": "prioritize one main team"},
            ]
        )
        self.assertLess(context.index("[guide:1]"), context.index("[wiki:event]"))
        self.assertLess(context.index("[wiki:event]"), context.index("[catalogue:wardens:1]"))
        self.assertLess(context.index("[catalogue:wardens:1]"), context.index("[user_input:current]"))
        self.assertIn("Если игрок прямо поправляет тебя", context)
        self.assertIn("не рассказывай, сколько материалов использовал", context)
        self.assertIn("Не произноси названия файлов", context)
        self.assertNotIn("например «по собранным гайдам сообщества»", context)

    async def test_exact_numeric_refusal_boilerplate_is_replaced_with_practical_advice(self):
        refusal = (
            "Не хочу выдавать предположение за точную игровую цифру. "
            "По доступным данным число сейчас надёжно не подтверждается. "
            "Могу дать общий ориентир, но точный расчёт без недостающего подтверждения делать не буду."
        )
        practical = (
            "Сначала выбери основной состав и направляй редкие ресурсы в тех Смотрителей, "
            "которые лучше соответствуют выбранной стратегии. Не распыляй развитие между всеми."
        )
        llm = FakeLLM([refusal, refusal, practical])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Как лучше развивать аккаунт?"}],
            offered_facts=[{
                "fact_id": "guide:1",
                "status": "community",
                "predicate": "new-player progression",
                "value": "Focus on one main team and avoid spreading rare resources.",
            }],
            natural_language=True,
        )
        self.assertTrue(result.validated)
        self.assertIn("основной состав", result.text)
        self.assertNotIn("Не хочу выдавать предположение", result.text)
        self.assertEqual(len(llm.calls), 3)
        self.assertIn("generic_numeric_refusal_removed", result.warnings)

    async def test_natural_language_numbers_are_bound_to_matching_game_topic(self):
        guide = {
            "fact_id": "guide:fishing",
            "status": "community",
            "predicate": "fishing event guide",
            "value": "Fishing usually opens after 7 days.",
        }
        answer = (
            "Рыбалка обычно открывается через 7 дней. "
            "На Арене награда составляет 7 очков."
        )
        llm = FakeLLM([answer, answer])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Когда открывается рыбалка?"}],
            offered_facts=[guide],
            natural_language=True,
        )
        self.assertIn("Рыбалка обычно открывается через 7 дней", result.text)
        self.assertNotIn("На Арене", result.text)
        self.assertIn("unsupported_numeric_sentences_removed", result.warnings)

    async def test_natural_language_numbers_reject_unit_mismatch_even_on_same_topic(self):
        guide = {
            "fact_id": "guide:fishing",
            "status": "community",
            "predicate": "fishing event guide",
            "value": "Fishing usually opens after 7 days.",
        }
        answer = "Рыбалка обычно открывается через 7 очков."
        llm = FakeLLM([answer, answer, "Проверь расписание события в игре и ориентируйся на фактическое открытие."])
        result = await complete_expert_reply(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."},
             {"role": "user", "content": "Когда открывается рыбалка?"}],
            offered_facts=[guide],
            natural_language=True,
        )
        self.assertNotIn("7 очков", result.text)
        self.assertIn("расписание события", result.text)


    async def test_natural_language_response_is_not_truncated_at_3500_characters(self):
        from nocturne.expert.runtime import _clean_natural_answer

        answer = ("Полный игровой разбор с последовательным действием. " * 100).strip()
        cleaned, warnings = _clean_natural_answer(
            answer,
            allowed_numbers=set(),
            offered_facts=[],
        )
        self.assertEqual(" ".join(cleaned.split()), answer)
        self.assertGreater(len(cleaned), 3500)
        self.assertEqual(warnings, [])

    async def test_provider_length_finish_triggers_one_continuation_without_repeating_prefix(self):
        class TruncatedFakeLLM:
            def __init__(self):
                self.responses = [
                    "Сначала подготовь ресурсы и проверь доступные попытки.",
                    "попытки. Затем выбери цель и заверши сбор до сброса.",
                ]
                self.reasons = ["length", "stop"]
                self.last_finish_reason = ""
                self.calls = []

            async def complete(self, messages, *, task="chat", max_tokens=1200):
                self.calls.append({"messages": messages, "task": task, "max_tokens": max_tokens})
                self.last_finish_reason = self.reasons.pop(0)
                return self.responses.pop(0)

        from nocturne.expert.runtime import _complete_natural_language_generation

        llm = TruncatedFakeLLM()
        answer, continuation_calls = await _complete_natural_language_generation(
            llm,
            [{"role": "system", "content": "Ты Ноктюрн."}],
            task="reasoning",
            max_tokens=1500,
        )
        self.assertEqual(continuation_calls, 1)
        self.assertEqual(
            " ".join(answer.split()),
            "Сначала подготовь ресурсы и проверь доступные попытки. Затем выбери цель и заверши сбор до сброса.",
        )
        self.assertIn("Продолжи предыдущий ответ", llm.calls[1]["messages"][-1]["content"])

    def test_natural_language_context_requires_complete_actionable_strategy(self):
        context = build_expert_natural_language_context(
            offered_facts=[{
                "fact_id": "guide:1",
                "status": "community",
                "predicate": "guild strategy",
                "value": "Plan the guild budget before opening bosses.",
            }]
        )
        self.assertIn("Для сложного вопроса обязательно раскрой рабочий порядок действий", context)
        self.assertIn("Не ограничивай стратегический разбор одним абзацем", context)


if __name__ == "__main__":
    unittest.main()
