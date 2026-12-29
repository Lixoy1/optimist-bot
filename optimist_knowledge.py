"""Conversation-level game knowledge routing.

This module only helps the assistant understand what people are discussing.
It does not run, host, mutate, or track any game.
"""
from __future__ import annotations

import re
from typing import Iterable


MAFIA_RE = re.compile(
    r"\b(?:мафи(?:я|и|ю|ей|иный|озный)|мафка|мафчат|шериф|комиссар|"
    r"дон(?:а|у|ом)?|мирн(?:ый|ого|ому)|алиби|вскрыти\w*|номинаци\w*|"
    r"посадк\w*|переголосован\w*|маф\w*[- ]?онлайн)\b",
    re.IGNORECASE,
)
LUDO_RE = re.compile(
    r"\b(?:лудо|ludo|луду|лудо-\w*)\b",
    re.IGNORECASE,
)
DURAK_EXPLICIT_RE = re.compile(
    r"\b(?:подкидн\w* дурак\w*|переводн\w* дурак\w*|игра\w* в дурак\w*|"
    r"дурак\w* (?:онлайн|игра|карты)|карточн\w* дурак\w*)\b",
    re.IGNORECASE,
)
DURAK_TERMS_RE = re.compile(
    r"\b(?:козыр\w*|подкинут\w*|подкид\w*|отбил\w*|отбива\w*|перевод\w*|"
    r"отбой|прикуп|колод\w*)\b",
    re.IGNORECASE,
)
CARD_CONTEXT_RE = re.compile(
    r"\b(?:карты|карта|раздач\w*|ход|играем|партия|стол|добор)\b",
    re.IGNORECASE,
)
LUDO_SUPPORT_RE = re.compile(
    r"\b(?:фишк\w*|кубик\w*|брос\w*|домик|домашн\w* зон\w*|"
    r"выбил\w*|безопасн\w* клет\w*)\b",
    re.IGNORECASE,
)


GAME_NOTES = {
    "mafia": """Релевантный контекст: онлайн-Мафия / Werewolf.
Базовая схема: скрытые роли и стороны; ночь для скрытых действий; утром объявляется результат; днём идут речи, обсуждение, номинации и голосование. Часто встречаются мирный житель, мафия, дон, шериф/комиссар, доктор, телохранитель и специальные роли.
Термины: сетап, чек, алиби, вскрытие, красный/чёрный, посадка, переголосование, тихая ночь, мафчат.
Правила таймингов, числа ролей, ночного порядка, ничьих и условия победы различаются по площадкам. Если площадка не названа, говори о типичном варианте и уточняй сетап. Не выдумывай скрытые роли, результаты проверок или текущее состояние партии.""",
    "ludo": """Релевантный контекст: Ludo.
Общая цель — провести свои фишки по маршруту в домашнюю зону; движение определяется броском кубика. Во многих вариантах шестёрка выводит фишку из базы и даёт дополнительный бросок; попадание на занятую клетку может выбить чужую фишку; бывают безопасные клетки и точный бросок для финиша.
Цифровые версии различаются безопасными клетками, блокировками, бонусами, тройной шестёркой и правилами выбивания. Не утверждай, что конкретная фишка сейчас на клетке, если состояние не передано.""",
    "durak": """Релевантный контекст: карточный Дурак.
Сначала различай подкидной и переводной варианты. В общем случае атакующий кладёт карту, защитник бьёт её старшей картой той же масти или козырем; козырь бьётся старшим козырем. Если не отбился или решил забрать, берёт карты со стола. Подкидывать обычно можно достоинства, уже присутствующие на столе. В переводном варианте атаку иногда передают следующему игроку картой того же достоинства.
Колода, число карт, лимит подкидывания, первый ход, добор и перевод козырём зависят от правил комнаты. Не выдумывай карты на руках или чей ход."""
}


def detect_games(text: str, context: str = "") -> tuple[str, ...]:
    """Return recognized games in stable priority order."""
    current = text or ""
    combined = f"{current}\n{context or ''}"
    found: list[str] = []
    if MAFIA_RE.search(combined):
        found.append("mafia")
    if LUDO_RE.search(combined) or (
        len(current) < 120 and LUDO_SUPPORT_RE.search(combined) and
        re.search(r"\b(?:лудо|ludo)\b", combined, re.IGNORECASE)
    ):
        found.append("ludo")
    if DURAK_EXPLICIT_RE.search(combined) or (
        DURAK_TERMS_RE.search(combined)
        and CARD_CONTEXT_RE.search(combined)
        and re.search(r"\b(?:дурак|подкидн\w*|переводн\w*)\b", combined, re.IGNORECASE)
    ):
        found.append("durak")
    return tuple(found)


def build_game_knowledge_prompt(text: str, context: str = "") -> str:
    """Return only the compact knowledge notes for games actually mentioned."""
    games = detect_games(text, context)
    if not games:
        return ""
    sections = [
        "КОНТЕКСТ ИГРЫ (справка для понимания разговора, не игровое состояние):",
        *[GAME_NOTES[name] for name in games],
        "Ты только собеседник и объясняешь общие правила. Не запускай игру, не раздавай роли/карты/фишки, не бросай кубик и не объявляй результат. Уточняй конкретную площадку, если от варианта зависит ответ. Игровая тема не переключает выбранную личность.",
    ]
    return "\n\n".join(sections)
