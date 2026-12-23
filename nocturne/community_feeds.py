"""Allowlisted Telegram community feeds and copyright-aware candidate metadata."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import datetime
from html.parser import HTMLParser
from typing import Any

import aiohttp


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
    "draculachest": CommunityChannel(
        username="draculachest",
        source_id="dracula_chest",
        title="Сундук Дракулы",
        source_type="leak_community",
        trust="low_unconfirmed_future_content",
    ),
    "gameofvampiresfan": CommunityChannel(
        username="gameofvampiresfan",
        source_id="game_vampires_news",
        title="Наследие вампиров: Новости",
        source_type="community_news_channel",
        trust="medium_for_community_news",
    ),
    "fangameofvampires": CommunityChannel(
        username="fangameofvampires",
        source_id="fan_game_chat",
        title="Фан-чат Наследия вампиров",
        source_type="community_chat",
        trust="low_user_generated_observations",
    ),
    "gameofvampirestwilight": CommunityChannel(
        username="gameofvampirestwilight",
        source_id="community_group",
        title="Группа Наследия вампиров",
        source_type="community_chat",
        trust="low_user_generated_observations",
    ),
    "gov_announcements": CommunityChannel(
        username="gov_announcements",
        source_id="gov_announcements",
        title="Официальный канал объявлений Наследия Вампиров",
        source_type="official_community",
        trust="high_for_official_announcements",
    ),
}



PUBLIC_TELEGRAM_FEEDS = (
    "gov_announcements", "academyvam", "dampirology", "draculachest",
    "gameofvampiresfan", "fangameofvampires", "gameofvampirestwilight",
)
PUBLIC_FEED_MAX_BYTES = 2_000_000
PUBLIC_FEED_MAX_POSTS = 30
PUBLIC_FEED_USER_AGENT = (
    "Mozilla/5.0 (compatible; NOCTURNE-GameCalendar/1.0; "
    "+https://t.me/NocturneMoonExpertBot)"
)


class TelegramPublicPreviewParser(HTMLParser):
    """Extract only public text posts and timestamps from Telegram's public preview HTML."""

    VOID_TAGS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.post_depth: int | None = None
        self.text_depth: int | None = None
        self.current: dict[str, Any] | None = None
        self.posts: list[dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.casefold(): (value or "").strip() for key, value in attrs}
        classes = set(values.get("class", "").split())
        if tag not in self.VOID_TAGS:
            self.depth += 1

        if (
            self.current is None
            and tag == "div"
            and "tgme_widget_message" in classes
            and values.get("data-post")
        ):
            self.current = {
                "post_key": values["data-post"],
                "published_at": values.get("data-posted") or "",
                "text_parts": [],
            }
            self.post_depth = self.depth

        if self.current is None:
            return
        if tag == "time" and values.get("datetime"):
            self.current["published_at"] = values["datetime"]
        if tag == "div" and "tgme_widget_message_text" in classes:
            self.text_depth = self.depth
        elif self.text_depth is not None and tag in {"br", "p"}:
            self.current["text_parts"].append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in self.VOID_TAGS:
            self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if self.current is not None and self.text_depth is not None:
            self.current["text_parts"].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.VOID_TAGS:
            return
        if self.current is not None:
            if self.text_depth == self.depth and tag == "div":
                self.text_depth = None
            if self.post_depth == self.depth and tag == "div":
                self._finish_post()
        self.depth = max(0, self.depth - 1)

    def _finish_post(self) -> None:
        if self.current is None:
            return
        post_key = str(self.current.get("post_key") or "")
        try:
            channel, post_id_text = post_key.rsplit("/", 1)
            post_id = int(post_id_text)
        except (ValueError, TypeError):
            self.current = None
            self.post_depth = None
            self.text_depth = None
            return
        text = "".join(self.current.get("text_parts") or [])
        text = "\n".join(
            re.sub(r"[ \t]+", " ", line).strip()
            for line in text.splitlines()
            if re.sub(r"[ \t]+", " ", line).strip()
        )
        published_at = str(self.current.get("published_at") or "").strip()
        if text:
            self.posts.append({
                "channel_username": channel.lstrip("@").casefold(),
                "message_id": post_id,
                "source_url": f"https://t.me/{channel}/{post_id}",
                "published_at": published_at or None,
                "text": text[:80_000],
            })
        self.current = None
        self.post_depth = None
        self.text_depth = None

    def result(self) -> list[dict[str, Any]]:
        if self.current is not None:
            self._finish_post()
        unique: dict[int, dict[str, Any]] = {}
        for post in self.posts:
            unique[int(post["message_id"])] = post
        return sorted(unique.values(), key=lambda item: int(item["message_id"]))[-PUBLIC_FEED_MAX_POSTS:]


async def fetch_public_telegram_posts(
    username: str,
    session: aiohttp.ClientSession,
) -> list[dict[str, Any]]:
    """Fetch the newest public posts without Telegram account credentials or channel admin rights."""
    channel = normalize_channel_username(username)
    if channel not in PUBLIC_TELEGRAM_FEEDS:
        raise ValueError(f"Telegram feed is not allowlisted: {channel}")
    url = f"https://t.me/s/{channel}"
    async with session.get(
        url,
        headers={"User-Agent": PUBLIC_FEED_USER_AGENT},
        allow_redirects=False,
    ) as response:
        if response.status != 200:
            raise RuntimeError(f"Telegram public preview returned HTTP {response.status}")
        chunks: list[bytes] = []
        total_bytes = 0
        async for chunk in response.content.iter_chunked(64 * 1024):
            total_bytes += len(chunk)
            if total_bytes > PUBLIC_FEED_MAX_BYTES:
                raise ValueError("Telegram public preview exceeded the response-size limit")
            chunks.append(chunk)
        raw = b"".join(chunks)
        body = raw.decode(response.charset or "utf-8", errors="replace")
    parser = TelegramPublicPreviewParser()
    parser.feed(body)
    parser.close()
    return parser.result()


def extract_ranking_forecasts(candidate: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract ordered ranking names from forecast posts, without inventing their dates."""
    text = str(candidate.get("text") or "")
    if not FORECAST_RE.search(text):
        return []
    marker = re.compile(r"(?<!\w)(?P<number>\d{1,2}(?:\ufe0f)?\u20e3|\d{1,2}[.)])\s*")
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        matches = list(marker.finditer(line))
        for index, match in enumerate(matches):
            end = matches[index + 1].start() if index + 1 < len(matches) else len(line)
            value = line[match.end():end]
            value = re.sub(r"[_]{2,}", " ", value)
            value = re.sub(r"\s+#(?:прогноз\w*|анонс\w*|рейтинги?)\b.*$", "", value, flags=re.IGNORECASE)
            value = re.sub(r"\s+", " ", value).strip(" •—–-:;,.")
            value = value.strip("🔥❄️⭐️✨🩸📖🏆 ")
            if not value or len(value) < 3:
                continue
            number_text = re.match(r"\d+", match.group("number"))
            position = int(number_text.group(0)) if number_text else len(rows) + 1
            rows.append({"position": position, "title": value[:180]})
    # Some channel clients flatten all list items into a single paragraph. The
    # marker matcher above still reads those items in their original order.
    return rows[:20]


def extract_relative_event_forecasts(candidate: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract 'starts tomorrow' style event notices as date-only forecasts."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    text = str(candidate.get("text") or "")
    published = str(candidate.get("published_at") or "").strip()
    if not text or not published:
        return []
    try:
        published_at = datetime.fromisoformat(published)
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=ZoneInfo("Europe/Moscow"))
        else:
            published_at = published_at.astimezone(ZoneInfo("Europe/Moscow"))
    except ValueError:
        return []

    event_match = re.search(
        r"(?:событи[еяю]|ивент)\s*[«\"“]",
        text,
        re.IGNORECASE,
    )
    if not event_match:
        return []
    # The first quoted item follows "event"; additional titles joined by
    # "and"/comma are part of the same forecast list.
    event_tail = text[event_match.end() - 1:].splitlines()[0]
    quote_matches = list(re.finditer(r"[«\"“]([^»\"”]{3,120})[»\"”]", event_tail))
    if not quote_matches:
        return []
    first_quote = quote_matches[0]
    title_values = [first_quote.group(1)]
    tail = event_tail[first_quote.end():]
    while True:
        extra = re.match(
            r"\s*(?:и|,|/)\s*[«\"“]([^»\"”]{3,120})[»\"”]",
            tail,
            re.IGNORECASE,
        )
        if not extra:
            break
        title_values.append(extra.group(1))
        tail = tail[extra.end():]

    start_match = re.search(
        r"(?:"
        r"(?:старт\w*|начал\w*|начн[её]\w*|откроется)\s+"
        r"(?:уже\s+)?(?P<when_after>сегодня|завтра|послезавтра)\b"
        r"|(?P<when_before>сегодня|завтра|послезавтра)\s+"
        r"(?:уже\s+)?(?:старт\w*|начал\w*|начн[её]\w*|откроется)\b"
        r")",
        text,
        re.IGNORECASE,
    )
    if not start_match:
        return []
    relative = str(start_match.group("when_after") or start_match.group("when_before")).casefold()
    offset = {"сегодня": 0, "завтра": 1, "послезавтра": 2}[relative]
    expected_date = (published_at + timedelta(days=offset)).date().isoformat()
    confidence = (
        "confirmed"
        if str(candidate.get("source_type") or "") == "official_community"
        else "community"
    )
    results = []
    seen_titles: set[str] = set()
    for value in title_values:
        title = re.sub(r"\s+", " ", value).strip()
        key = title.casefold()
        if not title or key in seen_titles:
            continue
        seen_titles.add(key)
        results.append({
            "title": title[:180],
            "expected_date": expected_date,
            "confidence": confidence,
        })
    return results[:20]


def extract_absolute_event_forecasts(candidate: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract explicit date-only event announcements without inventing start times."""
    text = str(candidate.get("text") or "")
    if not text or not EVENT_ANNOUNCEMENT_RE.search(text):
        return []
    date_match = re.search(
        r"(?<!\d)(?P<date>\d{1,2}[./]\d{1,2}[./]\d{4})(?!\d)", text
    )
    if not date_match:
        return []
    date_value = date_match.group("date")
    expected = None
    for date_format in ("%d.%m.%Y", "%d/%m/%Y"):
        try:
            expected = datetime.strptime(date_value, date_format).date().isoformat()
            break
        except ValueError:
            continue
    if expected is None:
        return []
    event_match = re.search(r'(?:событи[еяю]|ивент)\s*[«"“]', text, re.IGNORECASE)
    if not event_match:
        return []
    event_tail = text[event_match.end() - 1:].splitlines()[0]
    quote_matches = list(re.finditer(r'[«"“]([^»"”]{3,120})[»"”]', event_tail))
    if not quote_matches:
        return []
    confidence = (
        "confirmed" if str(candidate.get("source_type") or "") == "official_community"
        else "community"
    )
    results = []
    seen: set[str] = set()
    for match in quote_matches[:20]:
        title = re.sub(r"\s+", " ", match.group(1)).strip()
        key = title.casefold()
        if not title or key in seen:
            continue
        seen.add(key)
        results.append({
            "title": title[:180],
            "expected_date": expected,
            "confidence": confidence,
        })
    return results


def initial_in_game_calendar_observations() -> list[dict[str, Any]]:
    """Seed the calendar from the four dated items visible in the user's 20 Dec 2026 game screenshots."""
    observations = (
        ("Рост таланта", "ranking", "2026-12-19T00:00:00+03:00", "2026-12-21T22:00:00+03:00"),
        ("Траты летучих мышей", "ranking", "2026-12-19T00:00:00+03:00", "2026-12-21T22:00:00+03:00"),
        ("Ночной музей", "event", "2026-12-19T07:00:00+03:00", "2026-12-21T22:00:00+03:00"),
        ("Желание бездны", "event", "2026-12-19T07:00:00+03:00", "2026-12-21T22:00:00+03:00"),
    )
    source_id = "in_game_ui_screenshot_2026-12-20"
    source_url = ""
    published_at = "2026-12-20T00:00:00+03:00"
    items: list[dict[str, Any]] = []
    for title, item_type, starts_at, ends_at in observations:
        identity = "|".join((source_id, title.casefold(), starts_at, ends_at, item_type))
        items.append({
            "item_key": hashlib.sha256(identity.encode("utf-8")).hexdigest(),
            "source_id": source_id,
            "source_url": source_url,
            "title": title,
            "item_type": item_type,
            "starts_at": starts_at,
            "ends_at": ends_at,
            "confidence": "community",
            "published_at": published_at,
        })
    return items

GAME_RELEVANCE_RE = re.compile(
    r"(?:наследи\w* вампир|game of vampires|смотрител\w*|партн[её]р\w*|"
    r"талант\w*|вдохновен\w*|господств\w*|рейтин\w*|ранг\w*|"
    r"ивент\w*|событи\w*|межсервер\w*|гильди\w*|синистри\w*|"
    r"фамильяр\w*|питом\w*|наследник\w*|арен\w*|конклав\w*|"
    r"нижн\w* мир|кровав\w* прилив|сокровищниц\w*|обновлени\w* игры|"
    r"маскарад\w*|близост\w*|влечени\w*|нектар\w*|летуч\w* мыш|"
    r"бегемот\w*|банк\w*ет\w*|кров\w*|артефакт\w*|"
    r"нов\w* смотрител\w*|нов\w* питом\w*|нов\w* режим\w*|"
    r"нов\w* механик\w*|нов\w* предмет\w*|нов\w* функция)",
    re.IGNORECASE,
)
FORECAST_RE = re.compile(
    r"(?:прогноз|#прогноз\w*|свежие рейтинги|на завтра|завтрашн\w* рейтинг|"
    r"рейтинги на завтра|возможн\w* изменени)",
    re.IGNORECASE,
)
GUIDE_RE = re.compile(r"(?:гайд|совет\w*|стратег\w*|как лучше|рекомендац\w*|разбор|обзор)", re.IGNORECASE)
UPDATE_RE = re.compile(
    r"(?:обновлени\w*|патч|верси\w* игры|техническ\w* работ|изменени\w* в игре|"
    r"добавлен\w*|появил\w*|нов\w* механик\w*|нов\w* режим\w*|"
    r"нов\w* функци\w*|запуск\w*|встречайте|открыт\w* доступ)",
    re.IGNORECASE,
)



CALENDAR_RANGE_RE = re.compile(
    r"(?P<start_date>\d{1,2}[./]\d{1,2}[./]\d{4})\s+"
    r"(?P<start_time>\d{1,2}:\d{2})(?::\d{2})?\s*"
    r"(?:-|–|—|до)\s*"
    r"(?P<end_date>\d{1,2}[./]\d{1,2}[./]\d{4})\s+"
    r"(?P<end_time>\d{1,2}:\d{2})(?::\d{2})?",
    re.IGNORECASE,
)
CALENDAR_META_RE = re.compile(
    r"(?:мой рейтинг|до завершения|завершени[ея]|осталось|перейти|"
    r"межсервер|быстрые рейтинги|события|горяч)",
    re.IGNORECASE,
)


def extract_calendar_items(candidate: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract only explicit date ranges; never invent dates from relative forecasts."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    text = str(candidate.get("text") or "")
    lines = text.splitlines()
    source_id = str(candidate.get("source_id") or "")
    source_type = str(candidate.get("source_type") or "")
    confidence = (
        "confirmed" if source_type == "official_community"
        else "forecast" if source_type == "ranking_forecast_channel"
        or candidate.get("category") == "community_forecast"
        else "community"
    )
    items: list[dict[str, Any]] = []
    timezone = ZoneInfo("Europe/Moscow")

    for line_index, line in enumerate(lines):
        match = CALENDAR_RANGE_RE.search(line)
        if not match:
            continue
        parsed = None
        for date_format in ("%d/%m/%Y %H:%M", "%d.%m.%Y %H:%M"):
            try:
                start = datetime.strptime(
                    f"{match.group('start_date')} {match.group('start_time')}", date_format
                )
                end = datetime.strptime(
                    f"{match.group('end_date')} {match.group('end_time')}", date_format
                )
                parsed = (start, end)
                break
            except ValueError:
                continue
        if parsed is None:
            continue
        start, end = parsed
        if end <= start:
            continue

        previous = lines[max(0, line_index - 8):line_index]
        last_previous_range = max(
            (index for index, value in enumerate(previous) if CALENDAR_RANGE_RE.search(value)),
            default=-1,
        )
        previous = previous[last_previous_range + 1:]
        title = next(
            (
                re.sub(r"\s+", " ", value).strip(" 🩸🔥⚙️📖🦇✨⭐️❄️🎁")
                for value in reversed(previous)
                if value.strip()
                and not CALENDAR_META_RE.search(value)
                and len(value.strip()) >= 3
                and not re.fullmatch(r"[\d\s:./-]+", value.strip())
            ),
            "",
        )
        if not title:
            continue
        surrounding = " ".join(previous + [line]).casefold()
        item_type = (
            "ranking"
            if re.search(r"рейтин|ranking|рост таланта|траты летучих мыш", surrounding)
            else "event"
        )
        start = start.replace(tzinfo=timezone)
        end = end.replace(tzinfo=timezone)
        identity = "|".join((
            source_id, title.casefold(), start.isoformat(), end.isoformat(), item_type,
        ))
        item_key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        items.append({
            "item_key": item_key,
            "source_id": source_id,
            "source_url": str(candidate.get("source_url") or ""),
            "title": title[:180],
            "item_type": item_type,
            "starts_at": start.isoformat(),
            "ends_at": end.isoformat(),
            "confidence": confidence,
            "published_at": candidate.get("published_at"),
        })
    return items


def normalize_channel_username(username: str | None) -> str:
    return str(username or "").strip().lstrip("@").casefold()


def resolve_community_channel(username: str | None) -> CommunityChannel | None:
    return COMMUNITY_CHANNELS.get(normalize_channel_username(username))


def is_game_relevant_post(text: str) -> bool:
    value = str(text or "")
    return bool(GAME_RELEVANCE_RE.search(value) or CALENDAR_RANGE_RE.search(value))


EVENT_ANNOUNCEMENT_RE = re.compile(
    r"(?:старт\w*|начал\w*|начн[её]\w*|открыва\w*).{0,120}(?:событи|ивент)|"
    r"(?:событи|ивент).{0,120}(?:старт\w*|начал\w*|начн[её]\w*|открыва\w*)|"
    r"предстоящ\w*\s+(?:игров\w*\s+)?событи",
    re.IGNORECASE,
)

def classify_community_post(text: str, source_type: str) -> str:
    value = str(text or "")
    if source_type == "leak_community":
        return "community_leak"
    if source_type == "official_community":
        return "official_announcement"
    if FORECAST_RE.search(value):
        return "community_forecast"
    if EVENT_ANNOUNCEMENT_RE.search(value):
        return "community_event_announcement"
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
    # Telegram Bot API and the public preview may render the same timestamp
    # with different offsets. The post ID plus normalized text is a stable edit key.
    digest = hashlib.sha256(
        f"{source.source_id}\n{message_id}\n{content}".encode("utf-8")
    ).hexdigest()
    return {
        "source_id": source.source_id,
        "source_name": source.title,
        "source_username": source.username,
        "source_url": link,
        "message_id": int(message_id),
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


def is_recent_community_post(
    candidate: dict[str, Any],
    *,
    max_age_hours: int = 48,
    now: datetime | None = None,
) -> bool:
    """Only broadcast fresh posts; historical backfill remains private knowledge ingestion."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    published = str(candidate.get("published_at") or "").strip()
    if not published:
        return False
    try:
        timestamp = datetime.fromisoformat(published)
        timezone = ZoneInfo("Europe/Moscow")
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone)
        else:
            timestamp = timestamp.astimezone(timezone)
        current = now or datetime.now(timezone)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone)
        else:
            current = current.astimezone(timezone)
    except (ValueError, TypeError):
        return False
    age = current - timestamp
    return timedelta(0) <= age <= timedelta(hours=max(1, min(168, int(max_age_hours))))


def build_community_broadcast_key(
    candidate: dict[str, Any],
    calendar_items: list[dict[str, Any]] | None = None,
    event_forecasts: list[dict[str, Any]] | None = None,
    summary: str = "",
) -> str:
    """Build a stable cross-channel identity for a rewritten news/event broadcast."""
    normalized_title = re.sub(
        r"[^a-zа-яё0-9]+", " ",
        str(candidate.get("title") or "").casefold(),
        flags=re.IGNORECASE,
    ).strip()
    calendar_identity = sorted(
        (
            re.sub(r"\s+", " ", str(item.get("title") or "").casefold()).strip(),
            str(item.get("starts_at") or ""),
            str(item.get("ends_at") or ""),
        )
        for item in (calendar_items or [])
    )
    forecast_identity = sorted(
        (
            re.sub(r"\s+", " ", str(item.get("title") or "").casefold()).strip(),
            str(item.get("expected_date") or ""),
        )
        for item in (event_forecasts or [])
    )
    # Event identity deliberately ignores source/category so the same event
    # copied by an official and a community channel is delivered only once.
    if calendar_identity or forecast_identity:
        identity = repr(("event", calendar_identity, forecast_identity))
    else:
        # Use normalized source text rather than AI output: paraphrases can vary
        # between runs, while copied announcements across channels should match.
        original = re.sub(r"\s+", " ", str(candidate.get("text") or "").casefold()).strip()
        original_identity = re.sub(r"[^a-zа-яё0-9 ]+", " ", original)[:900]
        identity = repr((str(candidate.get("category") or ""), normalized_title, original_identity))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()


def format_channel_candidate_body(candidate: dict[str, Any], summary: str) -> str:
    """Store a short paraphrase and its provenance, not a full copyrighted channel post."""
    kind_labels = {
        "official_announcement": "Официальное объявление",
        "community_forecast": "Прогноз сообщества",
        "community_game_update": "Новость/обновление сообщества",
        "community_player_guide": "Совет или гайд игрока",
        "community_observation": "Наблюдение сообщества",
        "community_leak": "Неподтверждённая утечка / слух",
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
