"""Daily game-event reminders for NOCTURNE.

Default times use the saved player-provided schedule for Underworld and Behemoth.
Fishing shares the Wiki-described +12h opening window with Underworld and is aligned
with the saved 12:00 MSK Underworld observation. The Wiki schedule is community
reference, not a live server calendar. All configured times use Europe/Moscow.
"""
from __future__ import annotations

import asyncio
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


def event_due_at(event_time: str, now: datetime) -> datetime | None:
    """Return today's Moscow event time if it is due within the short grace window."""
    current = now.replace(tzinfo=MOSCOW_TZ) if now.tzinfo is None else now.astimezone(MOSCOW_TZ)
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
        lines.append(f"• {event.title} — <b>{time_label}</b>")
    return "\n".join(lines)


def reminder_text(event: GameEvent, event_time: str) -> str:
    details = []
    end_time = event_end_time(event, event_time)
    if end_time:
        details.append(f"Окно события: <b>{event_time}–{end_time} МСК</b>.")
    elif event.until_daily_reset:
        details.append("Событие доступно до следующего суточного сброса.")
    suffix = f"\n{' '.join(details)}" if details else ""
    return (
        f"⏰ <b>Игровое напоминание</b>\n"
        f"Сейчас начинается: <b>{event.title}</b>.\n"
        f"Время: {event_time} по Москве.{suffix}"
    )


async def run_reminder_loop(bot, store, logger: logging.Logger) -> None:
    """Send opted-in chats one reminder per event/day; persisted claims prevent duplicates."""
    while True:
        now = datetime.now(MOSCOW_TZ)
        for chat_id in store.list_reminder_subscribers():
            overrides = store.get_reminder_overrides(chat_id)
            for event in DEFAULT_EVENTS:
                event_time = get_event_time(event, overrides)
                if event_time is None:
                    continue
                scheduled = event_due_at(event_time, now)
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
                    # Keep the delivery claim: a blocked bot or transient Telegram
                    # error must not create a burst of repeated attempts.
                    logger.exception(
                        "Could not deliver %s reminder to chat %s",
                        event.event_id,
                        chat_id,
                    )
        await asyncio.sleep(REMINDER_POLL_SECONDS)
