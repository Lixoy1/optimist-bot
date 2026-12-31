"""Conservative, non-verbal reactions for NOCTURNE group conversations.

The engine is deterministic apart from an injected probability roll. It has no
Telegram dependency and stores only cooldown metadata, never message text.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any

from .stickers import is_serious_sticker_context


@dataclass(frozen=True)
class ContextReactionSelection:
    emoji: str
    category: str
    next_state: dict[str, Any]


_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "laughter",
        "😂",
        re.compile(r"(?:ахах\w*|хах\w*|ха{2,}|ржу|угар|смешно|🤣|😂)", re.IGNORECASE),
    ),
    (
        "celebration",
        "🎉",
        re.compile(
            r"(?:поздравляю|побед\w*|выиграл\w*|выиграла\w*|"
            r"занял\w* первое место|закрыл событие|получилось!|"
            r"успешно заверш\w*|выполнил\w* цель)",
            re.IGNORECASE,
        ),
    ),
    (
        "gratitude",
        "❤️",
        re.compile(r"(?:спасибо|благодарю|выручил\w*|очень помог\w*)", re.IGNORECASE),
    ),
    (
        "surprise",
        "😮",
        re.compile(
            r"(?:ничего себе|ого[!,. ]|офигеть|не может быть|"
            r"серь[её]зно[!,. ]|вот это поворот)",
            re.IGNORECASE,
        ),
    ),
    (
        "acknowledgement",
        "👍",
        re.compile(
            r"(?:^|\\b)(?:ага|угу|точно|верно|согласен|согласна|понял|поняла|"
            r"договорились|давай|погнали|именно|хорошая идея)(?:[.!?, ]|$)",
            re.IGNORECASE,
        ),
    ),
    (
        "approval",
        "🔥",
        re.compile(r"(?:круто|классно|отлично|супер|огонь|мощно|красиво|🔥)", re.IGNORECASE),
    ),
    (
        "curiosity",
        "🤔",
        re.compile(r"(?:интересно|любопытно|не знал|не знала|неожиданно)", re.IGNORECASE),
    ),
)

_SERIOUS_CONTEXT = re.compile(
    r"(?:развод|смерт\w*|похорон\w*|суицид|самоубийств\w*|"
    r"навредить себе|самоповрежден\w*|насили\w*|болезн\w*|диагноз\w*|"
    r"симптом\w*|лекарств\w*|таблетк\w*|врач\w*|больниц\w*|операци\w*|"
    r"травм\w*|медицин\w*|юридическ\w*|адвокат\w*|судебн\w*|"
    r"долг\w*|кредит\w*|ипотек\w*|увольнен\w*|потерял\w* близк\w*|"
    r"умер\w* близк\w*)",
    re.IGNORECASE,
)


def classify_context_reaction(text: str) -> tuple[str, str] | None:
    """Return one strong, non-negative reaction signal or None."""
    value = str(text or "").strip()
    if not value or "?" in value or is_serious_sticker_context(value) or _SERIOUS_CONTEXT.search(value):
        return None
    for category, emoji, pattern in _RULES:
        if pattern.search(value):
            if category == "celebration" and re.search(
                r"(?:не получилось|не выиграл|не выиграла|не победил|не победила)",
                value,
                re.IGNORECASE,
            ):
                continue
            return category, emoji
    return None


class ContextReactionEngine:
    """Select rare reactions with per-chat, per-user and hourly limits."""

    def __init__(
        self,
        *,
        chance: float = 0.12,
        chat_cooldown_seconds: int = 75,
        user_cooldown_seconds: int = 180,
        hourly_limit: int = 6,
    ) -> None:
        self.chance = max(0.0, min(0.25, float(chance)))
        self.chat_cooldown_seconds = max(10, int(chat_cooldown_seconds))
        self.user_cooldown_seconds = max(30, int(user_cooldown_seconds))
        self.hourly_limit = max(1, min(20, int(hourly_limit)))

    def select(
        self,
        text: str,
        state: dict[str, Any] | None = None,
        *,
        user_id: int | str | None,
        now: float | None = None,
        random_value: float = 0.0,
    ) -> ContextReactionSelection | None:
        if user_id is None:
            return None
        match = classify_context_reaction(text)
        if match is None or float(random_value) >= self.chance:
            return None

        category, emoji = match
        current = time.time() if now is None else float(now)
        root_state = dict(state or {})
        reaction_state = root_state.get("context_reactions")
        if not isinstance(reaction_state, dict):
            reaction_state = {}
        participants = reaction_state.get("participants")
        if not isinstance(participants, dict):
            participants = {}
        uid = str(user_id)
        participant = participants.get(uid)
        if not isinstance(participant, dict):
            participant = {}

        def safe_timestamp(value: Any) -> float:
            try:
                return float(value)
            except (TypeError, ValueError, OverflowError):
                return 0.0

        last_chat = safe_timestamp(reaction_state.get("chat_last_sent_at"))
        last_user = safe_timestamp(participant.get("last_sent_at"))
        recent = []
        raw_sent_at = reaction_state.get("sent_at")
        if isinstance(raw_sent_at, list):
            for value in raw_sent_at:
                timestamp = safe_timestamp(value)
                if timestamp and current - timestamp < 3600 and current >= timestamp:
                    recent.append(timestamp)
        if last_chat and current - last_chat < self.chat_cooldown_seconds:
            return None
        if last_user and current - last_user < self.user_cooldown_seconds:
            return None
        if len(recent) >= self.hourly_limit:
            return None

        updated_participants = dict(participants)
        updated_participants[uid] = {
            "last_sent_at": current,
            "last_category": category,
        }
        next_reaction_state = {
            **reaction_state,
            "chat_last_sent_at": current,
            "sent_at": [*recent, current][-self.hourly_limit:],
            "participants": updated_participants,
        }
        next_state = {
            **root_state,
            "context_reactions": next_reaction_state,
        }
        return ContextReactionSelection(
            emoji=emoji,
            category=category,
            next_state=next_state,
        )
