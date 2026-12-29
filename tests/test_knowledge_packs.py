import json
from pathlib import Path

import optimist_knowledge


ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / "knowledge"


def test_humor_seed_bank_is_valid_and_has_diverse_tags():
    bank = json.loads((KNOWLEDGE / "humor_seed_bank.json").read_text(encoding="utf-8"))
    items = bank["items"]
    assert bank["language"] == "ru"
    assert len(items) >= 30
    assert len({item["id"] for item in items}) == len(items)
    assert {"optimist", "pessimist", "mafioso", "pyramid_expert", "optimist_noir"}.issubset(
        {item["mode"] for item in items}
    )
    assert {"mafia", "ludo", "durak", "self_irony", "group_chat"}.issubset(
        {item["tag"] for item in items}
    )


def test_game_knowledge_is_conversational_not_an_engine_spec():
    mafia = (KNOWLEDGE / "MAFIA_ONLINE_REFERENCE.md").read_text(encoding="utf-8")
    games = (KNOWLEDGE / "GAME_AWARENESS.md").read_text(encoding="utf-8")

    assert "правила площадок" in mafia.lower()
    assert "универс" in mafia.lower()
    assert "не игровой сервер" in games.lower()
    assert "подкидного и переводного" in games.lower()
    assert "не ведёт игру" in games.lower()


def test_humor_sources_include_license_and_attribution_notes():
    humor = (KNOWLEDGE / "HUMOR_SOURCES.md").read_text(encoding="utf-8")
    assert "CC BY 4.0" in humor
    assert "MIT" in humor
    assert "attribution" in humor.lower() or "атрибуц" in humor.lower()
    assert "не надо вставлять целиком" in humor.lower() or "не вставлять целиком" in humor.lower()


def test_game_router_injects_only_relevant_conversational_knowledge():
    mafia = optimist_knowledge.build_game_knowledge_prompt(
        "Мафия ночью убила игрока, шериф хочет сделать чек."
    )
    ludo = optimist_knowledge.build_game_knowledge_prompt(
        "В Ludo выпала шестёрка, можно вывести фишку?"
    )
    durak = optimist_knowledge.build_game_knowledge_prompt(
        "Играем в подкидного дурака, отбиваюсь козырем."
    )

    assert "онлайн-Мафия" in mafia
    assert "Ludo" in ludo
    assert "карточный Дурак" in durak
    assert "не запускай игру" in mafia.lower()
    assert "не переключает выбранную личность" in mafia


def test_game_router_avoids_false_positive_on_plain_insult():
    assert optimist_knowledge.detect_games("Да ты дурак") == ()
    assert optimist_knowledge.build_game_knowledge_prompt("Да ты дурак") == ""


def test_game_router_keeps_multiple_named_games_separate():
    games = optimist_knowledge.detect_games(
        "После мафии пошли в лудо, а потом сыграем в переводного дурака."
    )
    assert games == ("mafia", "ludo", "durak")


def test_pyramid_knowledge_uses_regulator_checklist_only_for_financial_topics():
    ordinary = optimist_knowledge.build_pyramid_knowledge_prompt("Как прошёл день?")
    investment = optimist_knowledge.build_pyramid_knowledge_prompt(
        "Что думаешь об этом MLM проекте и его реферальных выплатах?"
    )

    assert ordinary == ""
    assert "Ponzi" in investment
    assert "конечным клиентам" in investment
    assert "Investor.gov" in investment
    assert "FTC" in investment


def test_pyramid_knowledge_does_not_activate_on_unrelated_money_word():
    assert not optimist_knowledge.is_pyramid_topic(
        "Я потратил деньги на ужин и пошёл домой."
    )


def test_runtime_humor_router_uses_original_seed_bank_without_canned_replies():
    prompt = optimist_knowledge.build_humor_knowledge_prompt(
        "Подколись надо мной, но по-дружески 😂",
        mood_key="optimist",
        humor_level=1,
    )
    assert "ЛОКАЛЬНАЯ БАЗА ЮМОРА OPTIMIST" in prompt
    assert "не копируй эти строки" in prompt
    assert optimist_knowledge.build_humor_knowledge_prompt(
        "Подколись надо мной 😂", mood_key="optimist", humor_level=0
    ) == ""
    assert optimist_knowledge.build_humor_knowledge_prompt(
        "Умер близкий человек.", mood_key="humor", humor_level=3
    ) == ""


def test_runtime_game_router_loads_detailed_online_mafia_reference():
    prompt = optimist_knowledge.build_game_knowledge_prompt(
        "Мафия: шериф вскрылся и показал чек."
    )
    assert "Mafia online" in prompt or "онлайн-Мафия" in prompt
    assert "телохранитель" in prompt.casefold()
    assert "переголосование" in prompt.casefold()
    assert "не запускай игру" in prompt.casefold()


def test_public_creator_work_is_recognized_only_in_a_music_conversation():
    prompt = optimist_knowledge.build_creator_work_prompt(
        "Омут 😁",
        "Вася: Споём что-нибудь.",
    )
    assert "«Омут» — Optimist Noir" in prompt
    assert "2026-09-12" in prompt
    assert "не текст песни" in prompt
    assert optimist_knowledge.build_creator_work_prompt(
        "Вода затягивает в омут."
    ) == ""


def test_noir_style_profile_is_only_loaded_for_the_noir_persona():
    prompt = optimist_knowledge.build_noir_style_prompt("optimist_noir")
    assert "романтик" in prompt
    assert "акустическая баллада" in prompt
    assert "эмоционального рэпа" in prompt
    assert "не путай любовь с контролем" in prompt
    assert optimist_knowledge.build_noir_style_prompt("optimist") == ""
    assert optimist_knowledge.build_noir_style_prompt("mafioso") == ""


def test_creator_catalog_recognizes_the_newly_supplied_track_titles():
    pustota = optimist_knowledge.build_creator_work_prompt(
        "Пустота", "Обсудим эту песню и её припев."
    )
    plans = optimist_knowledge.build_creator_work_prompt(
        "Особые планы", "Давай поговорим о треке."
    )
    assert "«Пустота» — Optimist Noir" in pustota
    assert "«Особые планы» — Optimist Noir" in plans
    assert "lyrics" in pustota
