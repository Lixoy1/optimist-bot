"""Curated NOCTURNE sticker reactions.

The catalogue stores Telegram file_ids; this module owns only semantic labels,
conservative text triggers and cooldown state. It has no Telegram dependency.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class StickerSelection:
    index: int
    file_id: str
    category: str
    emoji: str
    next_state: dict[str, Any]


# The index is the verified position on the user's 18-sticker contact sheet.
STICKER_DEFINITIONS: dict[int, tuple[str, str]] = {
    1: ("explain", "объяснение и разбор механики"),
    2: ("thinking", "сравнение и вдумчивый анализ"),
    3: ("correction", "мягкое исправление явной ошибки"),
    4: ("laughter", "явно смешная ситуация или шутка"),
    5: ("told_you", "сбылся ранее обсуждавшийся прогноз"),
    6: ("discovery", "неожиданный или любопытный игровой факт"),
    7: ("victory", "подтверждённый успех или победа игрока"),
    8: ("support", "мягкая поддержка без тяжёлого личного контекста"),
    9: ("absurdity", "явный игровой абсурд или хаос"),
    10: ("secret", "подсказка о неочевидном приёме или секрете"),
    11: ("night_shift", "явное упоминание ночной смены или ночного бодрствования"),
    12: ("farewell", "явное прощание"),
    13: ("playful_tease", "безобидный дружеский подкол"),
    14: ("archives", "поиск по архиву, каталогу или базе знаний"),
    15: ("predictable", "ожидаемый и предсказуемый результат"),
    16: ("affection", "игривое обращение или ласковая реплика"),
    17: ("playful_silence", "шуточное обещание помолчать"),
    18: ("game_love", "прямое признание в любви к Наследию Вампиров"),
}


# Higher priority wins when one message contains several signals.
_RULES: tuple[tuple[int, str, re.Pattern[str], str], ...] = (
    (18, "game_love", re.compile(
        r"(?:люб\w*|обож\w*|обожаю).{0,45}(?:наследи\w* вампир\w*|эту игру|игр\w*)|"
        r"(?:наследи\w* вампир\w*|эту игру).{0,45}(?:люб\w*|обож\w*)", re.I
    ), "combined"),
    (12, "farewell", re.compile(
        r"^\s*(?:(?:ну|ладно)[, ]+)?(?:(?:все|всё)[, ]+)?"
        r"(?:пока|до встречи|спокойной ночи|доброй ночи|бывай|покедова|"
        r"я пошел|я пошла|я ушел|я ушла)[.!?…\s]*$", re.I
    ), "user"),
    (17, "playful_silence", re.compile(
        r"(?:ладно[, ]+молчу|все[, ]+молчу|всё[, ]+молчу|"
        r"замолкаю|не буду спорить|закрываю рот|ухожу в тень)", re.I
    ), "combined"),
    (16, "affection", re.compile(
        r"(?:пусечк\w*|котик\w*|котен\w*|котён\w*|мил(?:ый|ая|еньк\w*)|"
        r"обнимашк\w*|любимк\w*)", re.I
    ), "combined"),
    (11, "night_shift", re.compile(
        r"(?:ночная смена|работаю ночью|сижу ночью|не сплю сегодня|"
        r"опять до утра|в три часа ночи|полночь)", re.I
    ), "combined"),
    (7, "victory", re.compile(
        r"(?:поздравляю|побед\w*|выиграл\w*|выиграла\w*|"
        r"получилось|получилось!|успешно заверш\w*|закрыл событие|"
        r"прошел этап|прошла этап|добился результата|добилась результата)", re.I
    ), "combined"),
    (8, "support", re.compile(
        r"(?:я с тобой|держись|ты справишься|я рядом|поддерживаю|"
        r"не остаешься один|не остаешься одна|обнимаю)", re.I
    ), "answer"),
    (4, "laughter", re.compile(
        r"(?:ха{2,}|хе{2,}|ахах|ржу|смешно|угар|прикол|шутк\w*|😂|🤣)", re.I
    ), "combined"),
    (9, "absurdity", re.compile(
        r"(?:что за безумие|абсурд\w*|полный хаос|какой-то цирк|"
        r"какой то цирк|безумн\w*|бардак)", re.I
    ), "combined"),
    (10, "secret", re.compile(
        r"(?:есть один секрет|маленький секрет|секретн\w* прием|"
        r"неочевидн\w* (?:прием|нюанс)|маленькая хитрость|хитрость)", re.I
    ), "combined"),
    (5, "told_you", re.compile(
        r"(?:я же говорил|я же говорила|как я и говорил|как я и говорила|"
        r"я предупреждал|я предупреждала)", re.I
    ), "answer"),
    (15, "predictable", re.compile(
        r"(?:это было предсказуемо|предсказуем\w*|как и ожидалось|"
        r"ожидаем\w* результат)", re.I
    ), "answer"),
    (3, "correction", re.compile(
        r"(?:не совсем так|на самом деле|здесь ошибка|это неверно|"
        r"тут ошибка|поправлю|важно уточнить|неправильн\w* вывод)", re.I
    ), "answer"),
    (14, "archives", re.compile(
        r"(?:откроем архив|открываем архив|по архиву|в архиве|"
        r"игровой архив|архивн\w* материал|каталог\w*|база знаний)", re.I
    ), "combined"),
    (6, "discovery", re.compile(
        r"(?:интересный факт|любопытн\w*|неожиданн\w*|"
        r"обрати внимание|редкий факт|вот что интересно)", re.I
    ), "answer"),
    (2, "thinking", re.compile(
        r"(?:сравни|сравним|проанализируй|разберем варианты|разберём варианты|"
        r"если сравнить|есть два варианта|взвесим|по результатам анализа)", re.I
    ), "user"),
    (1, "explain", re.compile(
        r"(?:объясни|объясню|как работает|как устроен|по шагам|"
        r"пошагов\w*|разберем механику|разберём механику|"
        r"сейчас просвещу|давай разберемся|давай разберёмся)", re.I
    ), "combined"),
    (13, "playful_tease", re.compile(
        r"(?:смертный, не позорься|не позорься|ну ты даешь|ну ты даёшь|"
        r"вот же хитрец|вот же хитрюга|сам напросился)", re.I
    ), "answer"),
)


# Serious or high-stakes conversations must never receive a comedy sticker.
_SERIOUS_CONTEXT = re.compile(
    r"(?:развод|смерт\w*|похорон\w*|суицид|самоубийств\w*|"
    r"навредить себе|самоповрежден\w*|насили\w*|домашн\w* насили\w*|"
    r"болезн\w*|диагноз\w*|симптом\w*|лекарств\w*|таблетк\w*|"
    r"врач\w*|больниц\w*|операци\w*|травм\w*|медицин\w*|"
    r"юридическ\w*|адвокат\w*|судебн\w*|суд\b|иск\w* заявление|"
    r"долг\w*|кредит\w*|ипотек\w*|увольнен\w*|"
    r"потерял\w* близк\w*|умер\w* близк\w*)",
    re.I,
)


def is_serious_sticker_context(user_text: str) -> bool:
    """Return whether even a fallback sticker would be inappropriate."""
    return bool(_SERIOUS_CONTEXT.search(str(user_text or "")))



def resolve_sticker_catalog_path(
    primary_path: str | Path | None,
    fallback_paths: tuple[str | Path, ...] | list[str | Path] = (),
) -> Path:
    """Choose the first existing sticker catalogue, preferring explicit configuration."""
    candidates: list[Path] = []
    for value in (primary_path, *fallback_paths):
        if value is None:
            continue
        path = Path(value).expanduser()
        if path not in candidates:
            candidates.append(path)
    for path in candidates:
        if path.is_file():
            return path
    if candidates:
        return candidates[0]
    return Path("/opt/nocturne/data/stickers/nocturne_stickers.json")


class CuratedStickerEngine:
    """Load a verified sticker pack and select rare, context-matched reactions."""

    def __init__(
        self,
        catalog_path: str | Path,
        *,
        user_cooldown_seconds: int = 300,
        chat_cooldown_seconds: int = 120,
    ) -> None:
        self.catalog_path = Path(catalog_path)
        self.user_cooldown_seconds = max(60, int(user_cooldown_seconds))
        self.chat_cooldown_seconds = max(10, int(chat_cooldown_seconds))
        self.catalog_entries = 0
        self.catalog_error: str | None = None
        self.rejected_items: dict[str, int] = {}
        self.quarantined_indices: set[int] = set()
        self.stickers = self._load_catalog()

    @property
    def available(self) -> bool:
        return bool(self.stickers)

    @property
    def diagnostics(self) -> dict[str, Any]:
        loaded_indices = sorted(self.stickers)
        expected_indices = set(STICKER_DEFINITIONS)
        return {
            "path": str(self.catalog_path),
            "exists": self.catalog_path.is_file(),
            "catalog_entries": self.catalog_entries,
            "loaded_count": len(loaded_indices),
            "loaded_indices": loaded_indices,
            "missing_indices": sorted(expected_indices.difference(loaded_indices)),
            "rejected": dict(self.rejected_items),
            "catalog_error": self.catalog_error,
            "quarantined_indices": sorted(self.quarantined_indices),
        }

    def quarantine(self, index: int) -> bool:
        """Disable a catalog entry for this process after Telegram rejects its file reference."""
        try:
            normalized_index = int(index)
        except (TypeError, ValueError):
            return False
        if normalized_index not in self.stickers:
            return False
        self.stickers.pop(normalized_index, None)
        self.quarantined_indices.add(normalized_index)
        return True

    def _load_catalog(self) -> dict[int, dict[str, Any]]:
        self.catalog_entries = 0
        self.catalog_error = None
        self.rejected_items = {
            "non_object": 0,
            "invalid_index": 0,
            "unknown_index": 0,
            "duplicate_index": 0,
            "missing_file_id": 0,
            "unsupported_format": 0,
            "duplicate_file_id": 0,
        }
        try:
            payload = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError) as exc:
            self.catalog_error = f"{type(exc).__name__}: {exc}"[:180]
            return {}
        raw_items = payload.get("stickers") if isinstance(payload, dict) else None
        if not isinstance(raw_items, list):
            self.catalog_error = "invalid_catalog_structure: expected an object with a stickers array"
            return {}

        self.catalog_entries = len(raw_items)
        loaded: dict[int, dict[str, Any]] = {}
        seen_indices: set[int] = set()
        seen_file_ids: set[str] = set()
        for item in raw_items:
            if not isinstance(item, dict):
                self.rejected_items["non_object"] += 1
                continue
            try:
                index = int(item.get("index"))
            except (TypeError, ValueError):
                self.rejected_items["invalid_index"] += 1
                continue
            if index in seen_indices:
                self.rejected_items["duplicate_index"] += 1
                continue
            seen_indices.add(index)

            definition = STICKER_DEFINITIONS.get(index)
            if not definition:
                self.rejected_items["unknown_index"] += 1
                continue
            file_id = str(item.get("file_id") or "").strip()
            if not file_id:
                self.rejected_items["missing_file_id"] += 1
                continue
            if item.get("is_animated") or item.get("is_video"):
                self.rejected_items["unsupported_format"] += 1
                continue
            if file_id in seen_file_ids:
                self.rejected_items["duplicate_file_id"] += 1
                continue
            seen_file_ids.add(file_id)
            loaded[index] = {
                **item,
                "index": index,
                "file_id": file_id,
                "category": definition[0],
                "trigger": definition[1],
                "emoji": str(item.get("emoji") or ""),
            }
        return loaded

    def select(
        self,
        user_text: str,
        answer: str,
        state: dict[str, Any] | None = None,
        *,
        user_id: int | str | None,
        now: float | None = None,
    ) -> StickerSelection | None:
        user_text = str(user_text or "").strip()
        answer = str(answer or "").strip()
        if not user_text or not answer or user_id is None or not self.available:
            return None

        # Do not let a keyword in a game answer turn a serious personal question
        # into a joke. The user message is the decisive safety signal.
        if is_serious_sticker_context(user_text):
            return None

        combined = f"{user_text}\n{answer}"
        source_texts = {
            "combined": combined,
            "user": user_text,
            "answer": answer,
        }
        matches = [
            (index, category)
            for index, category, pattern, source in _RULES
            if pattern.search(source_texts[source])
            and index in self.stickers
        ]
        if not matches:
            return None

        # Rules are ordered from most specific to broadest. One sticker at most.
        index, category = matches[0]
        current = time.time() if now is None else float(now)
        root_state = dict(state or {})
        sticker_state = root_state.get("curated_stickers")
        if not isinstance(sticker_state, dict):
            sticker_state = {}
        participants = sticker_state.get("participants")
        if not isinstance(participants, dict):
            participants = {}
        uid = str(user_id)
        participant = participants.get(uid)
        if not isinstance(participant, dict):
            participant = {}

        chat_last = float(sticker_state.get("chat_last_sent_at") or 0)
        user_last = float(participant.get("last_sent_at") or 0)
        if chat_last and current - chat_last < self.chat_cooldown_seconds:
            return None
        if user_last and current - user_last < self.user_cooldown_seconds:
            return None

        updated_participants = dict(participants)
        updated_participants[uid] = {
            "last_sent_at": current,
            "last_index": index,
            "last_category": category,
        }
        next_sticker_state = {
            **sticker_state,
            "chat_last_sent_at": current,
            "participants": updated_participants,
        }
        next_state = {
            **root_state,
            "curated_stickers": next_sticker_state,
        }
        item = self.stickers[index]
        return StickerSelection(
            index=index,
            file_id=item["file_id"],
            category=category,
            emoji=item["emoji"],
            next_state=next_state,
        )
