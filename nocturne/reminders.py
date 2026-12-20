"""Daily and weekly game-event reminders for NOCTURNE.

Default times use the saved player-provided schedule for Underworld and Behemoth.
Fishing shares the Wiki-described +12h opening window with Underworld and is aligned
with the saved 12:00 MSK Underworld observation. Rite of War is configured for
Saturday 10:00–22:00 MSK based on the community stage guide (May 2025); verify the
server clock in the current client. Community schedules are not live calendars.
All configured times use Europe/Moscow.
"""
from __future__ import annotations

import asyncio
import html
import logging
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

MOSCOW_TZ = ZoneInfo("Europe/Moscow")
REMINDER_POLL_SECONDS = 15
LATE_DELIVERY_GRACE_SECONDS = 120


@dataclass(frozen=True)
class GameEvent:
    event_id: str
    title: str
    default_time: str | None
    aliases: tuple[str, ...] = ()
    duration_minutes: int | None = None
    until_daily_reset: bool = False
    weekday: int | None = None  # datetime.weekday(): Monday=0 ... Sunday=6
    notice: str = ""


DEFAULT_EVENTS = (
    GameEvent(
        "fishing",
        "Рыбалка — Храм Тёмного озера",
        "12:00",
        (
            "рыбалка", "рыбалки", "рыболовство", "fishing",
            "dark lake temple", "храм темного озера", "храм тёмного озера",
        ),
        duration_minutes=120,
    ),
    GameEvent(
        "underworld",
        "Нижний мир",
        "12:00",
        ("нижний мир", "underworld"),
        until_daily_reset=True,
    ),
    GameEvent(
        "behemoth",
        "Тёмная пропасть — Бегемот",
        "20:00",
        ("бегемот", "behemoth", "begemot", "темная пропасть", "тёмная пропасть"),
        duration_minutes=60,
    ),
    GameEvent(
        "guild_war",
        "Война гильдий — Rite of War",
        "10:00",
        (
            "война гильдий", "гв", "guild war", "rite of war", "rite of war map", "row",
        ),
        duration_minutes=12 * 60,
        weekday=5,
        notice=(
            "⚔️ Начинается Война гильдий! Твоё участие может привести ГИ к победе.\n"
            "Зарабатывай очки зданий и не забудь забрать все три корзины наград."
        ),
    ),
)
EVENTS_BY_ID = {event.event_id: event for event in DEFAULT_EVENTS}


def normalize_event_id(value: str) -> str | None:
    normalized = (value or "").strip().casefold().replace("ё", "е")
    for event in DEFAULT_EVENTS:
        if normalized == event.event_id or normalized in {
            alias.replace("ё", "е") for alias in event.aliases
        }:
            return event.event_id
    return None


def normalize_event_time(value: str) -> str:
    """Return canonical HH:MM or raise ValueError."""
    value = (value or "").strip()
    try:
        parsed = time.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Время нужно указать в формате ЧЧ:ММ, например 20:00.") from exc
    if parsed.second or parsed.microsecond or parsed.tzinfo:
        raise ValueError("Укажи время в формате ЧЧ:ММ, например 20:00.")
    return parsed.strftime("%H:%M")


def get_event_time(event: GameEvent, overrides: dict[str, str]) -> str | None:
    value = overrides.get(event.event_id, event.default_time)
    if value is None:
        return None
    try:
        return normalize_event_time(value)
    except ValueError:
        return event.default_time


def event_due_at(
    event_time: str,
    now: datetime,
    *,
    weekday: int | None = None,
) -> datetime | None:
    """Return the scheduled Moscow time if due; optionally restrict to one weekday."""
    current = now.replace(tzinfo=MOSCOW_TZ) if now.tzinfo is None else now.astimezone(MOSCOW_TZ)
    if weekday is not None and current.weekday() != weekday:
        return None
    hour, minute = map(int, normalize_event_time(event_time).split(":"))
    scheduled = datetime.combine(current.date(), time(hour, minute), tzinfo=MOSCOW_TZ)
    seconds_late = (current - scheduled).total_seconds()
    if 0 <= seconds_late <= LATE_DELIVERY_GRACE_SECONDS:
        return scheduled
    return None


def event_end_time(event: GameEvent, event_time: str) -> str | None:
    """Return the event's calculated local end time when its duration is known."""
    if event.duration_minutes is None:
        return None
    start = datetime.strptime(normalize_event_time(event_time), "%H:%M")
    return (start + timedelta(minutes=event.duration_minutes)).strftime("%H:%M")


def format_schedule(overrides: dict[str, str] | None = None) -> str:
    overrides = overrides or {}
    lines = []
    for event in DEFAULT_EVENTS:
        event_time = get_event_time(event, overrides)
        if event_time is None:
            lines.append(f"• {event.title} — <i>время пока не подтверждено</i>")
            continue
        end_time = event_end_time(event, event_time)
        if end_time:
            time_label = f"{event_time}–{end_time} МСК"
        elif event.until_daily_reset:
            time_label = f"{event_time} МСК (до следующего сброса)"
        else:
            time_label = f"{event_time} МСК"
        recurrence = "каждую субботу, " if event.weekday == 5 else ""
        lines.append(f"• {event.title} — <b>{recurrence}{time_label}</b>")
    return "\n".join(lines)


def reminder_text(event: GameEvent, event_time: str) -> str:
    details = []
    end_time = event_end_time(event, event_time)
    if end_time:
        details.append(f"Окно события: <b>{event_time}–{end_time} МСК</b>.")
    elif event.until_daily_reset:
        details.append("Событие доступно до следующего суточного сброса.")
    if event.notice:
        details.append(event.notice)
    suffix = f"\n{' '.join(details)}" if details else ""
    return (
        f"⏰ <b>Игровое напоминание</b>\n"
        f"Сейчас начинается: <b>{event.title}</b>.\n"
        f"Время: {event_time} по Москве.{suffix}"
    )




def calendar_notice_due_at(value: str, now: datetime) -> datetime | None:
    """Return a calendar start/end timestamp only during the short delivery grace window."""
    try:
        scheduled = datetime.fromisoformat(str(value)).astimezone(MOSCOW_TZ)
    except (TypeError, ValueError):
        return None
    current = now.replace(tzinfo=MOSCOW_TZ) if now.tzinfo is None else now.astimezone(MOSCOW_TZ)
    seconds_late = (current - scheduled).total_seconds()
    return scheduled if 0 <= seconds_late <= LATE_DELIVERY_GRACE_SECONDS else None


def calendar_reminder_text(item: dict, phase: str) -> str:
    """Format a dated ranking/event alert without exposing internal source-channel labels."""
    title = html.escape(str(item.get("title") or "Игровое событие"))
    kind = "Рейтинг" if item.get("item_type") == "ranking" else "Событие"
    confidence = (
        "наблюдение игрового интерфейса"
        if str(item.get("source_id") or "").startswith("in_game_ui_screenshot")
        else {
            "confirmed": "официальное объявление",
            "forecast": "прогноз игроков",
            "community": "наблюдение сообщества",
        }.get(str(item.get("confidence") or ""), "данные сообщества")
    )
    start = datetime.fromisoformat(str(item["starts_at"])).astimezone(MOSCOW_TZ)
    end = datetime.fromisoformat(str(item["ends_at"])).astimezone(MOSCOW_TZ)
    action = "Начинается" if phase == "start" else "Завершается"
    url = str(item.get("source_url") or "").strip()
    source_line = (
        f'\n<a href="{html.escape(url, quote=True)}">Открыть публикацию</a>'
        if url.startswith("https://") else ""
    )
    return (
        f"🦇 <b>{kind}: {action}</b>\n"
        f"<b>{title}</b>\n"
        f"Период: {start:%d.%m.%Y %H:%M} – {end:%d.%m.%Y %H:%M} МСК.\n"
        f"Статус данных: {confidence}.{source_line}"
    )


async def run_reminder_loop(bot, store, logger: logging.Logger) -> None:
    """Send opted-in chats one reminder per event/day; persisted claims prevent duplicates."""
    while True:
        now = datetime.now(MOSCOW_TZ)
        calendar_items = store.list_game_calendar_items(limit=120)
        for chat_id in store.list_reminder_subscribers():
            overrides = store.get_reminder_overrides(chat_id)
            for event in DEFAULT_EVENTS:
                event_time = get_event_time(event, overrides)
                if event_time is None:
                    continue
                scheduled = event_due_at(event_time, now, weekday=event.weekday)
                if scheduled is None:
                    continue
                date_key = scheduled.date().isoformat()
                if not store.claim_reminder_delivery(chat_id, event.event_id, date_key):
                    continue
                try:
                    await bot.send_message(
                        chat_id,
                        reminder_text(event, event_time),
                        parse_mode="HTML",
                    )
                except Exception:
                    logger.exception(
                        "Could not deliver %s reminder to chat %s",
                        event.event_id,
                        chat_id,
                    )

            for item in calendar_items:
                for phase, field in (("start", "starts_at"), ("end", "ends_at")):
                    scheduled = calendar_notice_due_at(str(item.get(field) or ""), now)
                    if scheduled is None:
                        continue
                    event_id = f"calendar:{item['item_key']}:{phase}"
                    if not store.claim_reminder_delivery(
                        chat_id, event_id, scheduled.date().isoformat()
                    ):
                        continue
                    try:
                        await bot.send_message(
                            chat_id,
                            calendar_reminder_text(item, phase),
                            parse_mode="HTML",
                            disable_web_page_preview=True,
                        )
                    except Exception:
                        logger.exception(
                            "Could not deliver calendar %s reminder to chat %s",
                            phase,
                            chat_id,
                        )
        await asyncio.sleep(REMINDER_POLL_SECONDS)
