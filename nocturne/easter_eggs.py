"""Context-aware, low-frequency POLINA / green-eyes / Omут Easter egg."""
from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass
from typing import Any


NAME_RE = re.compile(
    r"(?<!\w)(?:полин\w*|полечк\w*|полюшк\w*|банши|бэнши|banshee|poison)(?!\w)",
    re.IGNORECASE,
)
GREEN_EYES_RE = re.compile(
    r"(?:зел[её]н\w*\s+(?:глаз\w*)|изумрудн\w*\s+(?:глаз\w*)|глаз\w*\s+(?:зел[её]н\w*|изумрудн\w*))",
    re.IGNORECASE,
)
DEPTH_RE = re.compile(r"(?:омут\w*|утон\w*|на\s+дно|глубин\w*|бездна\w*)", re.IGNORECASE)
POLYA_CASED_RE = re.compile(r"(?<!\w)Пол(?:я|е|ю)(?!\w)")
MOON_RE = re.compile(r"(?:лун\w*|ноч\w*|зв[её]зд\w*)", re.IGNORECASE)
SERIOUS_RE = re.compile(
    r"(?:суицид|самоубийств|хочу\s+умереть|насили|потерял\s+близк|умер\w*|"
    r"развод|измена|депресс|паническ\w*\s+атак|болезн\w*|диагноз|похорон)",
    re.IGNORECASE,
)

PHRASES: dict[str, tuple[str, ...]] = {
    "name": (
        "Полина... Красивое имя. Некоторые имена почему-то задерживаются в памяти дольше других.",
        "Ах, Полина. Знал я одну девушку с таким именем. Но это история не на один вечер.",
        "Полина? Хм. Удивительно, как одно имя умеет менять настроение целой ночи.",
        "Поля... Всего несколько букв, а за ними будто целая отдельная глава.",
        "Банши? Это имя мне знакомо. И, кажется, не только по старым хроникам.",
        "Poison... Некоторые вещи опасны не тем, что могут отравить, а тем, что их невозможно забыть.",
    ),
    "green_eyes": (
        "Зелёные глаза... Есть оттенки, которые память почему-то отказывается отпускать.",
        "Изумрудный взгляд — опасная вещь. Особенно когда уже поздно отводить глаза.",
        "Некоторые взгляды помнишь дольше, чем целые столетия.",
        "Я встречал немало красивых глаз. Но одна пара зелёных до сих пор где-то в старых воспоминаниях.",
    ),
    "depth": (
        "Омут... Бывает, сам ныряешь туда, прекрасно понимая, что дна не видно.",
        "А я в тебя как в омут вниз... Странная фраза. И почему-то слишком знакомая.",
        "Однажды я слишком глубоко заглянул в одну историю. Выбираться, честно говоря, не спешил.",
        "Некоторые омуты не в воде. Иногда всё начинается с одного взгляда.",
    ),
    "moon": (
        "Полина, луна сегодня прекрасна, не правда ли? ...Простите, задумался.",
        "Есть ночи, которые почему-то напоминают об одном имени.",
        "Луна сегодня удивительно спокойная. Почти как воспоминание, которое давно не тревожили.",
    ),
    "memory": (
        "Некоторые истории не заканчиваются. Они просто становятся тише.",
        "Я прожил достаточно долго, чтобы многое забыть. Но, видимо, не всё.",
        "Есть воспоминания, которые не стареют. Просто учишься произносить их имя спокойнее.",
        "Иногда целая вечность не помогает забыть один взгляд.",
    ),
}


@dataclass(frozen=True)
class EasterEggReaction:
    category: str
    phrase: str
    next_state: dict[str, Any]


class EasterEggEngine:
    """A small fictional character-lore mechanic, never a source of player facts."""

    def __init__(self, *, rng: random.Random | None = None, cooldown_seconds: int = 900):
        self.rng = rng or random.SystemRandom()
        self.cooldown_seconds = cooldown_seconds

    @staticmethod
    def _has_name(text: str) -> bool:
        return bool(NAME_RE.search(text or "") or POLYA_CASED_RE.search(text or ""))

    @classmethod
    def _active_name_context(cls, history: list[str], now: float, state: dict[str, Any]) -> bool:
        active_until = float(state.get("active_until", 0) or 0)
        if active_until > now:
            return True
        return any(cls._has_name(item or "") for item in history[-8:])

    def maybe_react(
        self,
        text: str,
        history: list[str] | None = None,
        state: dict[str, Any] | None = None,
        *,
        now: float | None = None,
    ) -> EasterEggReaction | None:
        history = history or []
        state = dict(state or {})
        now = time.time() if now is None else float(now)

        if SERIOUS_RE.search(text or ""):
            return None
        last_reaction = float(state.get("last_reaction_at", 0) or 0)
        if now - last_reaction < self.cooldown_seconds:
            return None

        direct_name = self._has_name(text or "")
        active = direct_name or self._active_name_context(history, now, state)
        category = None

        if direct_name:
            category = "name"
            state["active_until"] = now + 3 * 24 * 60 * 60
            state["mentions"] = int(state.get("mentions", 0) or 0) + 1
        elif active and GREEN_EYES_RE.search(text or ""):
            category = "green_eyes"
        elif active and DEPTH_RE.search(text or ""):
            category = "depth"
        elif active and MOON_RE.search(text or ""):
            category = "moon"
        elif active and self.rng.random() < 0.025:
            category = "memory"

        if not category:
            return None

        phrases = PHRASES[category]
        last_phrase = state.get("last_phrase")
        choices = [phrase for phrase in phrases if phrase != last_phrase] or list(phrases)
        phrase = self.rng.choice(choices)

        state["last_reaction_at"] = now
        state["last_phrase"] = phrase
        state["last_category"] = category
        return EasterEggReaction(category=category, phrase=phrase, next_state=state)
