"""Allowlisted Telegram community feeds and copyright-aware candidate metadata."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class CommunityChannel:
    username: str
    source_id: str
    title: str
    source_type: str
    trust: str


COMMUNITY_CHANNELS = {
    "academyvam": CommunityChannel(
        username="academyvam",
        source_id="academy_vampires",
        title="Академия Вампиров",
        source_type="community_channel",
        trust="medium_for_guides_low_for_forecasts",
    ),
    "dampirology": CommunityChannel(
        username="dampirology",
        source_id="dampirology",
        title="Дампирология",
        source_type="ranking_forecast_channel",
        trust="medium_for_player_guides_low_for_future_predictions",
    ),
    "gov_announcements": CommunityChannel(
        username="gov_announcements",
        source_id="gov_announcements",
        title="Официальный канал объявлений Наследия Вампиров",
        source_type="official_community",
        trust="high_for_official_announcements",
    ),
}

GAME_RELEVANCE_RE = re.compile(
    r"(?:наследи\w* вампир|game of vampires|смотрител\w*|партн[её]р\w*|"
    r"талант\w*|вдохновен\w*|господств\w*|рейтин\w*|ранг\w*|"
    r"ивент\w*|событи\w*|межсервер\w*|гильди\w*|синистри\w*|"
    r"фамильяр\w*|питом\w*|наследник\w*|арен\w*|конклав\w*|"
    r"нижн\w* мир|кровав\w* прилив|сокровищниц\w*|обновлени\w* игры|"
    r"маскарад\w*|близост\w*|влечени\w*|нектар\w*|летуч\w* мыш|"
    r"бегемот\w*|банк\w*ет\w*|кров\w*|артефакт\w*)",
    re.IGNORECASE,
)
FORECAST_RE = re.compile(
    r"(?:прогноз|на завтра|завтрашн\w* рейтинг|рейтинги на завтра|возможн\w* изменени)",
    re.IGNORECASE,
)
GUIDE_RE = re.compile(r"(?:гайд|совет\w*|стратег\w*|как лучше|рекомендац\w*|разбор|обзор)", re.IGNORECASE)
UPDATE_RE = re.compile(r"(?:обновлени\w*|патч|верси\w* игры|техническ\w* работ|изменени\w* в игре)", re.IGNORECASE)


def normalize_channel_username(username: str | None) -> str:
    return str(username or "").strip().lstrip("@").casefold()


def resolve_community_channel(username: str | None) -> CommunityChannel | None:
    return COMMUNITY_CHANNELS.get(normalize_channel_username(username))


def is_game_relevant_post(text: str) -> bool:
    return bool(GAME_RELEVANCE_RE.search(str(text or "")))


def classify_community_post(text: str, source_type: str) -> str:
    value = str(text or "")
    if source_type == "official_community":
        return "official_announcement"
    if FORECAST_RE.search(value):
        return "community_forecast"
    if UPDATE_RE.search(value):
        return "community_game_update"
    if GUIDE_RE.search(value):
        return "community_player_guide"
    return "community_observation"


def _safe_excerpt(value: str, max_words: int = 22) -> str:
    words = re.sub(r"\s+", " ", str(value or "")).strip().split(" ")
    return " ".join(words[:max_words]).strip()


def build_channel_post_candidate(
    *,
    username: str | None,
    chat_id: int,
    message_id: int,
    text: str,
    published_at: datetime | str | None,
    edited_at: datetime | str | None = None,
    edited: bool = False,
) -> dict[str, Any] | None:
    """Build provenance for one allowlisted Telegram post without retaining its full text."""
    source = resolve_community_channel(username)
    content = str(text or "").strip()
    if source is None or not content or not is_game_relevant_post(content):
        return None

    content = re.sub(
        r"(?i)\b(?:cid|uid|account\s*id|character\s*id)\s*[:=#]?\s*\d+\b",
        "[идентификатор скрыт]",
        content,
    )
    content = re.sub(r"\b\d{7,}\b", "[длинный номер скрыт]", content)
    content = content[:80_000]
    if isinstance(published_at, datetime):
        published_text = published_at.isoformat()
    else:
        published_text = str(published_at or "").strip() or None
    if isinstance(edited_at, datetime):
        edited_text = edited_at.isoformat()
    else:
        edited_text = str(edited_at or "").strip() or None

    link = f"https://t.me/{source.username}/{int(message_id)}"
    category = classify_community_post(content, source.source_type)
    first_line = next((line.strip() for line in content.splitlines() if line.strip()), "")
    title = re.sub(r"\s+", " ", first_line).strip("🩸🔥⚙️📖🦇✨⭐️❄️🎁 ")[:180]
    if not title:
        title = f"Публикация {published_text or message_id}"
    digest = hashlib.sha256(
        f"{source.source_id}\n{message_id}\n{published_text}\n{content}".encode("utf-8")
    ).hexdigest()
    return {
        "source_id": source.source_id,
        "source_name": source.title,
        "source_url": link,
        "title": title,
        "source_type": source.source_type,
        "trust": source.trust,
        "published_at": published_text,
        "edited_at": edited_text,
        "content_hash": digest,
        "category": category,
        "is_edited": bool(edited),
        "text": content,
        "excerpt": _safe_excerpt(content),
    }


def format_channel_candidate_body(candidate: dict[str, Any], summary: str) -> str:
    """Store a short paraphrase and its provenance, not a full copyrighted channel post."""
    kind_labels = {
        "official_announcement": "Официальное объявление",
        "community_forecast": "Прогноз сообщества",
        "community_game_update": "Новость/обновление сообщества",
        "community_player_guide": "Совет или гайд игрока",
        "community_observation": "Наблюдение сообщества",
    }
    summary_text = re.sub(r"\s+", " ", str(summary or "")).strip()
    if not summary_text:
        summary_text = (
            "Автоматический конспект не получен. Открой оригинал, изучи материал и "
            f"составь краткое резюме вручную. Короткий фрагмент: «{candidate.get('excerpt', '')}»."
        )
    return (
        f"Тип материала: {kind_labels.get(candidate.get('category'), 'Материал сообщества')}.\n"
        f"Источник: {candidate.get('source_name')} ({candidate.get('source_type')}; "
        f"доверие: {candidate.get('trust')}).\n"
        f"Дата публикации: {candidate.get('published_at') or 'не определена'}.\n"
        + (f"Последнее редактирование: {candidate.get('edited_at')}.\n" if candidate.get("edited_at") else "")
        + f"Оригинал: {candidate.get('source_url')}.\n"
        f"Редактирование поста: {'да' if candidate.get('is_edited') else 'нет'}.\n\n"
        f"Краткий пересказ своими словами:\n{summary_text[:8_000]}\n\n"
        "Правило использования: community-прогноз не является подтверждением старта события; "
        "советы игроков и наблюдения не являются официальной механикой. Сверяй дату, версию "
        "игры, сервер и текущий экран. Не выводи факты шире содержания оригинала."
    )
