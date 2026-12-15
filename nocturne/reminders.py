"""Daily game-event reminders for NOCTURNE.

The two initial times are provisional user-provided defaults, not verified
official game schedule data. All times are interpreted as Europe/Moscow.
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


DEFAULT_EVENTS = (
    GameEvent(
        "behemoth",
        "Тёмная пропасть — Бегемот",
        "20:00",
        ("бегемот", "behemoth", "begemot", "темная пропасть", "тёмная пропасть"),
    ),
    GameEvent("underworld", "Нижний мир", None, ("нижний мир", "underworld")),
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


def format_schedule(overrides: dict[str, str] | None = None) -> str:
    overrides = overrides or {}
    lines = []
    for event in DEFAULT_EVENTS:
        event_time = get_event_time(event, overrides)
        if event_time is None:
            lines.append(f"• {event.title} — <i>время пока не подтверждено</i>")
        elif event.event_id == "behemoth" and event_time == "20:00":
            lines.append(f"• {event.title} — <b>{event_time}–21:00 МСК</b>")
        else:
            lines.append(f"• {event.title} — <b>{event_time} МСК</b> ежедневно")
    return "\n".join(lines)


def reminder_text(event: GameEvent, event_time: str) -> str:
    return (
        f"⏰ <b>Игровое напоминание</b>\n"
        f"Сейчас начинается: <b>{event.title}</b>.\n"
        f"Время: {event_time} по Москве."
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
