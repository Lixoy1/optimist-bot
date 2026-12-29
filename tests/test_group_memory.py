import asyncio
from collections import defaultdict
from types import SimpleNamespace

import pytest

import optimist_group_memory as gm


class _Logger:
    def info(self, *args, **kwargs):
        pass

    def warning(self, *args, **kwargs):
        pass


def _fake_app(mood="optimist"):
    settings = defaultdict(dict)
    settings["-100"] = {
        "mood": mood,
        "response_length": "medium",
        "allow_profanity": False,
        "assistant_memory": [
            {
                "text": "@Алекс По TikTok-проекту тут много красных флагов.",
                "user": "Optimist Bot",
                "is_bot": True,
                "reply_to_user": "Алекс",
                "ts": 3,
            }
        ],
    }
    humans = [
        {"user": "Лена", "text": "Там обещают 3 процента в день", "ts": 1},
        {"user": "Алекс", "text": "Что думаешь про TikTok проект?", "ts": 2},
        {"user": "Алекс", "text": "Живешь", "ts": 4},
    ]
    moods = {
        "optimist": {"prompt": "Ты — жизнерадостный оптимист. Поддерживаешь, вдохновляешь, отвечаешь живо. Не повторяй вопрос пользователя."},
        "pessimist": {"prompt": "Ты — саркастичный пессимист с чёрным юмором. Предупреждаешь о рисках, но не токсично. Не повторяй вопрос пользователя."},
        "optimist_noir": {"prompt": "Ты — Optimist Noir. Сдержанная тёмная романтика, точная ирония и эмоциональная глубина без пафоса."},
        "pyramid_expert": {"prompt": "Ты — эксперт по финансовым схемам, источникам выплат и рискам."},
        "humor": {"prompt": "Ты — стендап-комик. Отвечаешь шутками и мемами, но по делу. Не повторяй запрос."},
        "investor_genius": {"prompt": "Ты — эксперт по финансовым схемам, источникам выплат и рискам."},
        "mafioso": {"prompt": "Ты — старый дон в стиле классической игры в Мафию."},
    }

    async def generic_fallback(*args, **kwargs):
        return "generic fallback"

    return SimpleNamespace(
        chat_settings=settings,
        MOODS=moods,
        RESPONSE_LENGTHS={"medium": {"rule": "Ответь одним компактным абзацем: 4-7 предложений.", "max_tokens": 550}},
        get_recent_messages=lambda chat_id, limit=100: humans[-limit:],
        clean_user_text_for_llm=lambda text: text.replace("Оптимист", "").strip(),
        ask_llm=generic_fallback,
        save_settings=lambda: None,
        BOT_USERNAME="optimist_bot",
        BOT_ID=999,
        GROQ_API_KEY="test-key",
        logger=_Logger(),
    )




def test_automatic_action_gate_applies_shared_cooldown_across_action_types():
    gate = gm.AutomaticActionGate(window_seconds=600, max_actions=8, max_text_replies=2)
    assert gate.reserve(-100, None, 1, "reaction", cooldown_seconds=30, now=100.0)
    assert not gate.reserve(-100, None, 2, "sticker", cooldown_seconds=30, now=110.0)
    assert not gate.reserve(-100, None, 3, "text", cooldown_seconds=30, now=129.9)
    assert gate.reserve(-100, None, 4, "text", cooldown_seconds=30, now=130.0)


def test_automatic_action_gate_deduplicates_message_ids_and_isolates_threads():
    gate = gm.AutomaticActionGate(window_seconds=600, max_actions=8, max_text_replies=2)
    assert gate.reserve(-100, 7, 42, "sticker", cooldown_seconds=0, now=10.0)
    assert not gate.reserve(-100, 7, 42, "reaction", cooldown_seconds=0, now=11.0)
    assert gate.reserve(-100, 8, 42, "reaction", cooldown_seconds=0, now=11.0)
    assert gate.reserve(-200, 7, 42, "text", cooldown_seconds=0, now=11.0)


def test_automatic_action_gate_limits_total_and_text_actions_per_window():
    gate = gm.AutomaticActionGate(window_seconds=100, max_actions=4, max_text_replies=2)
    assert gate.reserve(-100, None, 1, "text", cooldown_seconds=0, now=1.0)
    assert gate.reserve(-100, None, 2, "reaction", cooldown_seconds=0, now=2.0)
    assert gate.reserve(-100, None, 3, "text", cooldown_seconds=0, now=3.0)
    assert not gate.reserve(-100, None, 4, "text", cooldown_seconds=0, now=4.0)
    assert gate.reserve(-100, None, 5, "sticker", cooldown_seconds=0, now=5.0)
    assert not gate.reserve(-100, None, 6, "reaction", cooldown_seconds=0, now=6.0)


def test_automatic_action_gate_releases_capacity_after_window_expires():
    gate = gm.AutomaticActionGate(window_seconds=60, max_actions=1, max_text_replies=1)
    assert gate.reserve(-100, None, 1, "reaction", cooldown_seconds=0, now=1.0)
    assert not gate.reserve(-100, None, 2, "reaction", cooldown_seconds=0, now=30.0)
    assert gate.reserve(-100, None, 3, "reaction", cooldown_seconds=0, now=61.1)


def test_failed_automatic_side_effect_refunds_shared_action_budget_and_cooldown():
    gate = gm.AutomaticActionGate(window_seconds=100, max_actions=1, max_text_replies=1)
    app = SimpleNamespace(_optimist_auto_action_gate=gate)
    assert gm.reserve_automatic_action(app, -100, 3, 10, "sticker", cooldown_seconds=30, now=1.0)
    assert gm.settle_automatic_action(app, -100, 3, 10, "sticker", succeeded=False)
    assert gm.reserve_automatic_action(app, -100, 3, 11, "reaction", cooldown_seconds=30, now=2.0)


def test_successful_automatic_side_effect_keeps_its_reservation():
    gate = gm.AutomaticActionGate(window_seconds=100, max_actions=1, max_text_replies=1)
    app = SimpleNamespace(_optimist_auto_action_gate=gate)
    assert gm.reserve_automatic_action(app, -100, 3, 10, "reaction", cooldown_seconds=30, now=1.0)
    assert not gm.settle_automatic_action(app, -100, 3, 10, "reaction", succeeded=True)
    assert not gm.reserve_automatic_action(app, -100, 3, 11, "sticker", cooldown_seconds=30, now=2.0)


def test_automatic_action_reservation_is_attached_to_bot_instance():
    app = SimpleNamespace()
    assert gm.reserve_automatic_action(app, -100, 3, 10, "reaction", cooldown_seconds=0, now=1.0)
    assert not gm.reserve_automatic_action(app, -100, 3, 10, "sticker", cooldown_seconds=0, now=2.0)


def test_unused_autonomous_reservation_is_released_without_consuming_the_cooldown():
    gate = gm.AutomaticActionGate(window_seconds=100, max_actions=1, max_text_replies=1)
    app = SimpleNamespace(_optimist_auto_action_gate=gate)
    assert gm.reserve_automatic_action(app, -100, 3, 10, "text", cooldown_seconds=30, now=1.0)
    assert gm.release_automatic_action(app, -100, 3, 10, "text")
    assert gm.reserve_automatic_action(app, -100, 3, 11, "text", cooldown_seconds=30, now=2.0)


def test_passive_text_chance_keeps_zero_silent_and_default_usefully_active():
    assert gm.automatic_text_reply_chance(0.0) == 0.0
    assert gm.automatic_text_reply_chance(0.1) == 0.15
    assert gm.automatic_text_reply_chance(0.2) == 0.15
    assert gm.automatic_text_reply_chance(0.5) == 0.375
    assert gm.automatic_text_reply_chance(1.0) == 0.45


def test_automatic_action_gives_text_a_chance_before_reaction_at_high_activity():
    rolls = iter([0.30])
    action = gm.choose_automatic_action(
        activity_level=1.0,
        sticker_chance=0.0,
        stickers_available=False,
        stickers_enabled=True,
        text_candidate=True,
        text_enabled=True,
        reactions_enabled=True,
        roll=lambda: next(rolls),
    )
    assert action == "text"


def test_automatic_action_falls_back_to_reaction_when_text_roll_misses():
    rolls = iter([0.80, 0.20])
    action = gm.choose_automatic_action(
        activity_level=1.0,
        sticker_chance=0.0,
        stickers_available=False,
        stickers_enabled=True,
        text_candidate=True,
        text_enabled=True,
        reactions_enabled=True,
        roll=lambda: next(rolls),
    )
    assert action == "reaction"


def test_automatic_action_respects_disabled_text_and_zero_activity():
    rolls = iter([0.01])
    action = gm.choose_automatic_action(
        activity_level=0.0,
        sticker_chance=0.0,
        stickers_available=False,
        stickers_enabled=True,
        text_candidate=True,
        text_enabled=True,
        reactions_enabled=True,
        roll=lambda: next(rolls),
    )
    assert action is None

    action = gm.choose_automatic_action(
        activity_level=1.0,
        sticker_chance=0.0,
        stickers_available=False,
        stickers_enabled=True,
        text_candidate=True,
        text_enabled=False,
        reactions_enabled=True,
        roll=lambda: 0.5,
    )
    assert action == "reaction"


def test_automatic_action_keeps_stickers_as_first_independent_option():
    action = gm.choose_automatic_action(
        activity_level=1.0,
        sticker_chance=0.05,
        stickers_available=True,
        stickers_enabled=True,
        text_candidate=True,
        text_enabled=True,
        reactions_enabled=True,
        roll=lambda: 0.01,
    )
    assert action == "sticker"


def test_reply_to_optimist_is_detected_by_id_or_bot_username():
    by_id = SimpleNamespace(id=999, username="old_name", is_bot=True)
    by_username = SimpleNamespace(id=111, username="Optimist_Bot", is_bot=True)
    another_bot = SimpleNamespace(id=222, username="other_bot", is_bot=True)
    human = SimpleNamespace(id=999, username="optimist_bot", is_bot=False)
    assert gm.is_reply_to_optimist(by_id, 999, "optimist_bot")
    assert gm.is_reply_to_optimist(by_username, 999, "@optimist_bot")
    assert not gm.is_reply_to_optimist(another_bot, 999, "optimist_bot")
    assert not gm.is_reply_to_optimist(human, 999, "optimist_bot")


def test_unsolicited_text_requires_a_meaningful_message():
    assert not gm.is_automatic_text_candidate("")
    assert not gm.is_automatic_text_candidate("да")
    assert not gm.is_automatic_text_candidate("ок")
    assert not gm.is_automatic_text_candidate("😂😂😂")
    assert not gm.is_automatic_text_candidate("/help")
    assert gm.is_automatic_text_candidate("хаха, вот это поворот")
    assert gm.is_automatic_text_candidate("Смотрите на эти цифры")


def test_unsolicited_text_can_join_substantive_human_reply_chains_without_interrupting_noise():
    assert not gm.is_automatic_text_candidate(
        "Смотрите на эти цифры",
        replying_to_another_participant=True,
    )
    assert not gm.is_automatic_text_candidate(
        "да, согласен",
        replying_to_another_participant=True,
    )
    assert gm.is_automatic_text_candidate(
        "Вот почему я считаю этот вариант лучше: он решает проблему с хранением и не ломает старые настройки.",
        replying_to_another_participant=True,
    )
    assert gm.is_automatic_text_candidate(
        "Как вы думаете?",
        replying_to_another_participant=True,
    )
    # Direct requests are handled by the explicit-request path, not this passive gate.


def test_contextual_playfulness_can_be_initiated_but_stays_contextual():
    rule = gm.contextual_playfulness_instruction(True)
    assert "отдельной команды для флирта нет" in rule
    assert "могут исходить и от тебя" in rule
    assert "не считай обычную вежливость" in rule.lower()
    assert "не делай это в каждом ответе" in rule
    assert "не вмешивайся в романтический диалог" in rule
    assert "флирт полностью выключен" in rule


def test_contextual_playfulness_can_be_disabled_without_changing_personality():
    rule = gm.contextual_playfulness_instruction(False)
    assert "дружеский, живой и юмористический характер" in rule
    assert "не используй флирт" in rule
    assert "романтические намёки" in rule


def test_legacy_brain_uses_one_broad_context_mode():
    for text in ["Как дела", "Живешь", "Что там?", "Ну чего", "Стендап любишь", "Привет", "Почему?"]:
        assert gm.group_context_mode(text) == "legacy"


def test_may_prompt_contract_is_preserved_without_classifier_bureaucracy():
    app = _fake_app("optimist")
    prompt = gm._legacy_system_prompt(app, "optimist", "Алекс", "Лена: привет")
    assert app.MOODS["optimist"]["prompt"] in prompt
    assert "Начинай ответ строго с @Алекс" not in prompt
    assert "Ты отвечаешь на прямое обращение в Telegram" in prompt
    assert "НЕ повторяй фразу пользователя" in prompt
    assert "Отвечай сразу по существу, учитывая контекст" in prompt
    assert "Контекст последних сообщений" in prompt
    assert "Режим контекста" not in prompt
    assert "reset" not in prompt
    assert "ambient" not in prompt
    assert "followup" not in prompt


def test_autonomous_group_prompt_encourages_useful_participation_without_forcing_a_reply(monkeypatch):
    app = _fake_app("optimist")
    captured = {}

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        captured["system"] = system_prompt
        return gm.AUTONOMOUS_NO_REPLY_TOKEN

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(
        app, hotfixes, "Обсудим новую идею", -100, "Алекс", autonomous=True
    ))

    assert gm.is_no_reply_response(result)
    assert "не молчаливый наблюдатель" in captured["system"]
    assert "Подхватывай интересные темы" in captured["system"]
    assert "предложи конкретную" in captured["system"]
    assert gm.AUTONOMOUS_NO_REPLY_TOKEN in captured["system"]
    assert "Начинай ответ строго с @Алекс" not in captured["system"]

 
 
def test_morning_message_uses_real_context_without_stock_quotes_or_market_rates(monkeypatch):
    app = _fake_app("optimist")
    captured = {}

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        captured["system"] = system_prompt
        captured["user"] = user_text
        return "Доброе утро! Вчера у нас был занятный разговор про проект, продолжим без спешки."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    result = asyncio.run(gm.generate_morning_message(app, -100))

    assert result.startswith("Доброе утро!")
    assert "Там обещают 3 процента в день" in captured["system"]
    assert "не используй шаблонные мотивационные лозунги" in captured["system"].lower()
    assert "курсы валют" in captured["system"]
    assert "Начинай ответ строго с @" not in captured["system"]
    assert "Составь сегодняшнее утреннее" in captured["user"]


def test_scheduled_legacy_prompt_does_not_force_a_person_mention():
    app = _fake_app("optimist")
    prompt = gm._legacy_system_prompt(
        app, "optimist", "", "Лена: всем доброе утро", scheduled=True
    )
    assert "для всей группы" in prompt
    assert "Начинай ответ строго с @" not in prompt


def test_all_personality_temperatures_keep_logic_and_humor_headroom():
    assert 0.65 <= gm.MODE_TEMPERATURES["optimist"] <= 0.80
    assert gm.MODE_TEMPERATURES["pessimist"] >= gm.MODE_TEMPERATURES["optimist"]
    assert gm.MODE_TEMPERATURES["mafioso"] >= gm.MODE_TEMPERATURES["optimist"]
    assert gm.MODE_TEMPERATURES["optimist_noir"] > gm.MODE_TEMPERATURES["optimist"]
    assert gm.MODE_TEMPERATURES["optimist_noir"] <= 0.90
    assert gm.MODE_TEMPERATURES["pyramid_expert"] < gm.MODE_TEMPERATURES["optimist"]
    assert gm.MODE_TEMPERATURES["humor"] == gm.MODE_TEMPERATURES["optimist_noir"]
    assert gm.MODE_TEMPERATURES["investor_genius"] == gm.MODE_TEMPERATURES["pyramid_expert"]



def test_transcript_preserves_exact_message_reply_edges():
    context = gm.build_group_context([
        {"user": "Лена", "text": "Я про второй вариант", "message_id": 100, "ts": 1},
        {
            "user": "Алекс",
            "text": "Согласен, второй лучше",
            "message_id": 101,
            "reply_to_user": "Лена",
            "reply_to_message_id": 100,
            "ts": 2,
        },
        {
            "user": "Optimist Bot",
            "text": "Тогда фиксируем второй",
            "is_bot": True,
            "message_id": 102,
            "reply_to_user": "Алекс",
            "reply_to_message_id": 101,
            "ts": 3,
        },
    ])
    assert "[сообщение #101] Алекс → Лена [ответ на сообщение #100]" in context
    assert "[сообщение #102] Optimist Bot → Алекс [ответ на сообщение #101]" in context


def test_rolling_history_excludes_the_exact_triggering_message_only():
    settings = defaultdict(dict)
    settings["-100"]["assistant_memory"] = []
    messages = [
        {"user": "Лена", "text": "первое", "message_id": 10, "thread_id": 7, "ts": 1},
        {"user": "Алекс", "text": "текущее", "message_id": 11, "thread_id": 7, "ts": 2},
        {"user": "Ира", "text": "следующее", "message_id": 12, "thread_id": 7, "ts": 3},
    ]
    app = SimpleNamespace(
        chat_settings=settings,
        get_recent_messages=lambda chat_id, limit=100, **kwargs: messages,
    )
    history = gm._rolling_history(
        app,
        -100,
        thread_id=7,
        current_message_id=11,
    )
    assert [item["message_id"] for item in history] == [10, 12]



def test_rolling_history_falls_back_for_pre_id_history():
    settings = defaultdict(dict)
    settings["-100"]["assistant_memory"] = []
    messages = [
        {"user": "Лена", "text": "предыдущая реплика", "ts": 1},
        {"user": "Алекс", "text": "текущая реплика", "ts": 2},
    ]
    app = SimpleNamespace(
        chat_settings=settings,
        get_recent_messages=lambda chat_id, limit=100, **kwargs: messages,
    )
    history = gm._rolling_history(app, -100, current_message_id=999)
    assert [item["text"] for item in history] == ["предыдущая реплика"]


def test_rolling_history_pins_old_replied_to_message():
    settings = defaultdict(dict)
    settings["-100"]["assistant_memory"] = []
    messages = [
        {"user": "Лена", "text": f"сообщение {i}", "message_id": i, "thread_id": 7, "ts": i}
        for i in range(1, 41)
    ]
    app = SimpleNamespace(
        chat_settings=settings,
        chat_stats={"-100": {"messages": messages}},
        get_recent_messages=lambda chat_id, limit=100, **kwargs: messages[-limit:],
    )
    history = gm._rolling_history(
        app, -100, thread_id=7, current_message_id=40, reply_to_message_id=2
    )
    ids = [item["message_id"] for item in history]
    assert 2 in ids
    assert 40 not in ids
    assert len(history) <= gm.GROUP_CONTEXT_MAX_MESSAGES


def test_reply_target_is_injected_into_prompt_even_for_old_messages(monkeypatch):
    app = _fake_app("optimist")
    app.chat_stats = {
        "-100": {"messages": [{
            "user": "Лена",
            "text": "Я говорила про старую идею с домиком у моря",
            "message_id": 77,
            "thread_id": None,
            "ts": 1,
        }]}
    }
    captured = {}

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        captured["system"] = system_prompt
        return "Да, помню, ты про домик у моря."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")
    result = asyncio.run(gm.legacy_get_llm_response(
        app, hotfixes, "Вот именно!", -100, "Алекс",
        message_id=99, reply_to_message_id=77,
    ))
    assert "домик у моря" in result
    assert "ТЕКУЩАЯ РЕПЛИКА — ПРЯМОЙ ОТВЕТ НА СООБЩЕНИЕ #77" in captured["system"]
    assert "Лена" in captured["system"]
    assert "[сообщение #77]" in captured["system"]


def test_assistant_message_id_is_bound_for_future_replies():
    settings = defaultdict(dict)
    settings["-100"]["assistant_memory"] = [{
        "text": "Ответ Optimist",
        "is_bot": True,
        "thread_id": 7,
        "message_id": None,
        "reply_to_message_id": 55,
    }]
    calls = []
    app = SimpleNamespace(
        chat_settings=settings,
        save_settings=lambda: calls.append("saved"),
        logger=_Logger(),
    )
    bound = asyncio.run(gm._bind_assistant_message_id(app, -100, 55, 56, thread_id=7))
    assert bound is True
    assert settings["-100"]["assistant_memory"][0]["message_id"] == 56
    assert calls == ["saved"]


def test_reply_target_can_resolve_an_optimist_message():
    settings = defaultdict(dict)
    settings["-100"]["assistant_memory"] = [{
        "text": "Предыдущий ответ Optimist",
        "is_bot": True,
        "thread_id": 7,
        "message_id": 56,
        "reply_to_message_id": 55,
        "ts": 2,
    }]
    app = SimpleNamespace(chat_settings=settings, chat_stats={})
    target = gm._find_reply_target(app, -100, 7, 56)
    assert target is not None
    assert target["text"] == "Предыдущий ответ Optimist"


def test_context_contains_people_reply_edges_and_bot_turns():
    text = gm.build_group_context([
        {"user": "Лена", "text": "Этот проект обещает 3 процента в день", "ts": 1},
        {"user": "Алекс", "text": "Похоже на хайп", "reply_to_user": "Лена", "ts": 2},
        {"user": "Optimist Bot", "text": "Да, тут есть красные флаги", "is_bot": True, "reply_to_user": "Алекс", "ts": 3},
    ])
    assert "Лена: Этот проект" in text
    assert "Алекс → Лена" in text
    assert "Optimist Bot → Алекс" in text
    assert "красные флаги" in text


def test_qwen_dialogue_payload_is_non_thinking_and_hidden():
    payload = gm._groq_payload("qwen/qwen3.6-27b", "system", "user", 550, 0.72)
    assert payload["reasoning_effort"] == "none"
    assert payload["reasoning_format"] == "hidden"
    assert payload["top_p"] == 0.80
    assert payload["max_completion_tokens"] == 550


def test_gpt_oss_fallback_uses_supported_low_reasoning_contract():
    payload = gm._groq_payload("openai/gpt-oss-120b", "system", "user", 550, 0.72)
    assert payload["reasoning_effort"] == "low"
    assert payload["include_reasoning"] is False
    assert "reasoning_format" not in payload


def test_reasoning_payload_can_be_raised_for_analytical_work():
    payload = gm._groq_payload("openai/gpt-oss-120b", "system", "user", 550, 0.55, reasoning=True)
    assert payload["reasoning_effort"] == "medium"
    assert payload["include_reasoning"] is False


def test_old_style_short_phrase_gets_full_group_transcript(monkeypatch):
    app = _fake_app("optimist")
    captured = []

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        captured.append((model, system_prompt, user_text, temperature, reasoning))
        return "@Алекс Ага, жив 😄 По TikTok-теме я всё ещё смотрю на эти 3% в день с прищуром."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Живешь", -100, "Алекс"))
    assert "TikTok" in result
    assert captured[0][0] == "openai/gpt-oss-20b"
    system = captured[0][1]
    assert "Контекст последних сообщений" in system
    assert "Лена: Там обещают 3 процента в день" in system
    assert "Optimist Bot → Алекс" in system
    assert "Режим контекста" not in system


def test_clear_new_topic_keeps_history_available_but_current_message_is_separate(monkeypatch):
    app = _fake_app("optimist")
    captured = {}

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        captured["system"] = system_prompt
        captured["user"] = user_text
        return "@Алекс Да, стендап люблю. Особенно когда панч приходит быстрее, чем уведомление о выводе."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Стендап любишь", -100, "Алекс"))
    assert "стендап" in result.lower()
    assert captured["user"] == "Стендап любишь"
    # The model still sees prior chat and decides semantic relevance itself.
    assert "TikTok" in captured["system"]


def test_optimist_noir_mode_has_distinct_temperature_and_voice(monkeypatch):
    app = _fake_app("optimist_noir")
    captured = {}

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        captured["model"] = model
        captured["system"] = system_prompt
        captured["temperature"] = temperature
        return "@Алекс Конечно. Мой стендап уже пережил два API и одну подписку Railway — публика пока держится."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")

    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Анекдот", -100, "Алекс"))
    assert result.startswith("@Алекс")
    assert captured["model"] == gm.LEGACY_DIALOGUE_MODEL
    assert captured["temperature"] == gm.MODE_TEMPERATURES["optimist_noir"]
    assert captured["temperature"] > gm.MODE_TEMPERATURES["optimist"]
    assert "Optimist Noir" in captured["system"]
    assert "тёмная романтика" in captured["system"]


def test_each_non_investor_mode_uses_legacy_dialogue_model_first(monkeypatch):
    for mood in ["optimist", "pessimist", "optimist_noir", "mafioso"]:
        app = _fake_app(mood)
        calls = []

        async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
            calls.append((model, temperature, system_prompt))
            return f"@Алекс {mood} ответ"

        monkeypatch.setattr(gm, "groq_chat", fake_groq)
        hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")
        result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Проверка", -100, "Алекс"))
        assert result.startswith("@Алекс")
        assert calls[0][0] == gm.LEGACY_DIALOGUE_MODEL
        assert calls[0][1] == gm.MODE_TEMPERATURES[mood]
        assert app.MOODS[mood]["prompt"] in calls[0][2]


def test_primary_dialogue_model_falls_back_to_gpt_oss(monkeypatch):
    app = _fake_app("optimist")
    calls = []

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        calls.append(model)
        if model == gm.LEGACY_DIALOGUE_MODEL:
            return None
        return "@Алекс Второй Groq сработал."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    hotfixes = SimpleNamespace(_fallback_response=lambda *args: "fallback")
    result = asyncio.run(gm.legacy_get_llm_response(app, hotfixes, "Что там?", -100, "Алекс"))
    assert result.endswith("сработал.")
    assert calls == [gm.LEGACY_DIALOGUE_MODEL, gm.GROUP_GROQ_FALLBACK_MODEL]


def test_assistant_reply_is_persisted_for_future_context():
    settings = defaultdict(dict)
    calls = []
    app = SimpleNamespace(
        chat_settings=settings,
        BOT_USERNAME="optimist_bot",
        BOT_ID=999,
        save_settings=lambda: calls.append("saved"),
        logger=_Logger(),
    )
    asyncio.run(gm._record_assistant_turn(
        app,
        -100,
        "Алекс",
        "@Алекс Вот мой ответ",
        reply_to_message_id=42,
        assistant_message_id=84,
    ))
    memory = settings["-100"]["assistant_memory"]
    assert len(memory) == 1
    assert memory[0]["is_bot"] is True
    assert memory[0]["reply_to_user"] == "Алекс"
    assert memory[0]["reply_to_message_id"] == 42
    assert memory[0]["message_id"] == 84
    assert calls == ["saved"]


def test_groq_probe_is_transparent_without_key():
    app = SimpleNamespace(GROQ_API_KEY=None)
    result = asyncio.run(gm.probe_groq_inference(app))
    assert result["Groq inference"]["ok"] is False
    assert result["Groq inference"]["status"] is None


def test_startup_readiness_accepts_one_real_working_model(monkeypatch):
    app = SimpleNamespace(GROQ_API_KEY="test-key", logger=_Logger())

    async def fake_probe(_app):
        return {
            "Groq inference qwen/qwen3.6-27b": {"ok": True, "status": 200, "detail": "OK"},
            "Groq inference openai/gpt-oss-120b": {"ok": False, "status": 429, "detail": "rate limited"},
        }

    monkeypatch.setattr(gm, "probe_groq_inference", fake_probe)
    result = asyncio.run(gm.verify_startup_readiness(app))
    assert result["Groq inference qwen/qwen3.6-27b"]["ok"] is True
    assert gm.AI_DIAGNOSTICS["startup_ready"] is True


def test_startup_readiness_fails_when_required_and_key_missing(monkeypatch):
    app = SimpleNamespace(GROQ_API_KEY=None, logger=_Logger())
    monkeypatch.setattr(gm, "REQUIRE_AI_READY", True)
    with pytest.raises(RuntimeError, match="OPTIMIST_DEEPSEEK_API_KEY"):
        asyncio.run(gm.verify_startup_readiness(app))


def test_startup_readiness_fails_when_all_models_fail(monkeypatch):
    app = SimpleNamespace(GROQ_API_KEY="test-key", logger=_Logger())

    async def fake_probe(_app):
        return {
            "Groq inference qwen/qwen3.6-27b": {"ok": False, "status": 401, "detail": "bad key"},
            "Groq inference openai/gpt-oss-120b": {"ok": False, "status": 401, "detail": "bad key"},
        }

    monkeypatch.setattr(gm, "probe_groq_inference", fake_probe)
    monkeypatch.setattr(gm, "REQUIRE_AI_READY", True)
    with pytest.raises(RuntimeError, match="AI readiness failed"):
        asyncio.run(gm.verify_startup_readiness(app))



def test_investor_persona_uses_reasoning_route_by_default(monkeypatch):
    app = _fake_app("pyramid_expert")
    app.MOODS["pyramid_expert"] = {
        "prompt": "Разбирай финансовые модели, источники выплат и риски."
    }
    app._optimist_v3_runtime = object()
    captured = []

    async def fake_groq(app_obj, model, system_prompt, user_text, max_tokens, temperature, *, reasoning=False):
        captured.append((model, reasoning))
        return "Проверим денежный поток и условия вывода."

    monkeypatch.setattr(gm, "groq_chat", fake_groq)
    result = asyncio.run(gm.legacy_get_llm_response(
        app,
        SimpleNamespace(_fallback_response=lambda *args: "fallback"),
        "Что думаешь об этом проекте?",
        -100,
        "Алекс",
    ))

    assert "денежный поток" in result
    assert captured and captured[0][1] is True



def test_undelivered_assistant_turn_is_removed_from_memory():
    app = _fake_app()
    asyncio.run(gm._record_assistant_turn(
        app,
        -100,
        "Алекс",
        "Ответ, который Telegram не доставил.",
        thread_id=7,
        reply_to_message_id=12345,
    ))

    memory = app.chat_settings["-100"]["assistant_memory"]
    assert any(item.get("reply_to_message_id") == 12345 for item in memory)

    removed = asyncio.run(gm._discard_assistant_turn(
        app, -100, 12345, thread_id=7
    ))

    assert removed is True
    assert not any(item.get("reply_to_message_id") == 12345 for item in memory)
