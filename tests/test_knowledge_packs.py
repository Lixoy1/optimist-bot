import json
from pathlib import Path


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
