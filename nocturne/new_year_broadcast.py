"""Durable, recipient-aware New Year 2027 broadcast for NOCTURNE."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError, TelegramBadRequest, TelegramForbiddenError,
    TelegramNetworkError, TelegramRetryAfter,
)
from aiogram.types import FSInputFile

CAMPAIGN_KEY = "nocturne-new-year-2027"
SCHEDULED_AT_UTC = datetime(2026,12,31,21,0,tzinfo=timezone.utc).timestamp()
PHOTO_CAPTION = "🌙 <b>С Новым 2027 годом!</b>\n🦇 <i>NOCTURNE · Архив Алой Луны</i>"
MAX_TELEGRAM_PHOTO_BYTES = 10 * 1024 * 1024
PHOTO_TO_TEXT_DELAY_SECONDS = 1.1


def _is_unreachable_chat(error: Exception) -> bool:
    message = str(error).casefold()
    return any(marker in message for marker in (
        "bot was blocked by the user","bot was kicked","chat not found",
        "user is deactivated","group chat was deactivated","bot is not a member",
        "not a member of the supergroup",
    ))


async def _handle_delivery_error(
    store: Any, logger: Any, chat_id: int, error: Exception, *, part: str
) -> None:
    now = datetime.now(timezone.utc).timestamp()
    label = f"{type(error).__name__}: {str(error)[:160]}"
    if isinstance(error,(TelegramForbiddenError,TelegramBadRequest)):
        store.fail_broadcast_delivery(CAMPAIGN_KEY,chat_id,error=label)
        if _is_unreachable_chat(error):
            store.deactivate_broadcast_recipient(chat_id,reason="telegram_chat_unreachable")
        logger.warning("NOCTURNE_BROADCAST recipient=%s part=%s permanent_error=%s",
                       chat_id,part,type(error).__name__)
        return
    if isinstance(error,TelegramRetryAfter):
        delay = max(5,int(error.retry_after)+2)
    elif isinstance(error,(TelegramNetworkError,TimeoutError,OSError)):
        delay = 60
    elif isinstance(error,TelegramAPIError):
        delay = 120
    else:
        delay = 180
    store.retry_broadcast_delivery(CAMPAIGN_KEY,chat_id,retry_after=now+delay,error=label)
    logger.warning("NOCTURNE_BROADCAST recipient=%s part=%s deferred=%ss error=%s",
                   chat_id,part,delay,type(error).__name__)


async def run_new_year_2027_broadcast(bot: Bot, store: Any, logger: Any) -> None:
    """Wait for Moscow midnight, snapshot recipients once, and resume partial sends."""
    root = Path(__file__).resolve().parent
    image_path = root/"assets"/"a_cinematic_highly_detailed_dark_fantasy_new_year.png"
    text_path = root/"broadcasts"/"new-year-2027.html"
    try:
        if not image_path.is_file():
            raise FileNotFoundError(f"New Year poster is missing: {image_path}")
        image_size = image_path.stat().st_size
        if image_size <= 8 or image_size > MAX_TELEGRAM_PHOTO_BYTES:
            raise ValueError(f"New Year poster size is invalid: {image_size}")
        with image_path.open("rb") as image_file:
            if image_file.read(8) != b"\x89PNG\r\n\x1a\n":
                raise ValueError("New Year poster is not a valid PNG file")
        if not text_path.is_file():
            raise FileNotFoundError(f"New Year greeting is missing: {text_path}")
        greeting = text_path.read_text(encoding="utf-8").strip()
        if not greeting or len(greeting) > 4096:
            raise ValueError("New Year greeting must contain 1..4096 characters")
    except (OSError,UnicodeError,ValueError) as exc:
        logger.error("NOCTURNE_BROADCAST preflight failed: %s",exc)
        return

    store.seed_new_year_broadcast_campaign(CAMPAIGN_KEY,SCHEDULED_AT_UTC)
    campaign = store.get_broadcast_campaign(CAMPAIGN_KEY)
    if campaign and campaign.get("status") == "completed":
        logger.info("NOCTURNE_BROADCAST campaign already completed; duplicate run suppressed")
        return

    while True:
        campaign = store.get_broadcast_campaign(CAMPAIGN_KEY)
        if campaign and campaign.get("status") == "completed":
            return
        now = datetime.now(timezone.utc).timestamp()
        wait_seconds = SCHEDULED_AT_UTC-now
        if wait_seconds > 0:
            await asyncio.sleep(min(60,max(1,wait_seconds)))
            continue

        total = store.prepare_broadcast_campaign_targets(CAMPAIGN_KEY)
        summary = store.get_broadcast_delivery_summary(CAMPAIGN_KEY)
        if total == 0 and summary["total"] == 0:
            logger.error("NOCTURNE_BROADCAST no eligible private chats or groups were registered at send time")
            store.complete_broadcast_campaign(CAMPAIGN_KEY)
            return

        due = store.list_due_broadcast_deliveries(CAMPAIGN_KEY)
        for recipient in due:
            chat_id = int(recipient["chat_id"])
            status = str(recipient["status"])
            photo_sent_in_this_pass = False
            if status == "pending":
                try:
                    await bot.send_photo(chat_id=chat_id,photo=FSInputFile(image_path),caption=PHOTO_CAPTION)
                except Exception as exc:
                    await _handle_delivery_error(store,logger,chat_id,exc,part="photo")
                    continue
                store.mark_broadcast_photo_sent(
                    CAMPAIGN_KEY,chat_id,next_part_delay=PHOTO_TO_TEXT_DELAY_SECONDS
                )
                status = "photo_sent"
                photo_sent_in_this_pass = True
            if status == "photo_sent":
                if photo_sent_in_this_pass:
                    await asyncio.sleep(PHOTO_TO_TEXT_DELAY_SECONDS)
                try:
                    await bot.send_message(
                        chat_id=chat_id,text=greeting,disable_web_page_preview=True
                    )
                except Exception as exc:
                    await _handle_delivery_error(store,logger,chat_id,exc,part="text")
                    continue
                store.mark_broadcast_delivery_complete(CAMPAIGN_KEY,chat_id)
                logger.info("NOCTURNE_BROADCAST delivered poster+greeting to chat=%s",chat_id)
            await asyncio.sleep(0.06)

        summary = store.get_broadcast_delivery_summary(CAMPAIGN_KEY)
        outstanding = summary["pending"]+summary["photo_sent"]
        if outstanding == 0:
            store.complete_broadcast_campaign(CAMPAIGN_KEY)
            logger.info("NOCTURNE_BROADCAST finished total=%d sent=%d failed=%d",
                        summary["total"],summary["complete"],summary["failed"])
            return
        logger.warning("NOCTURNE_BROADCAST pending=%d complete=%d failed=%d; retrying deferred targets",
                       outstanding,summary["complete"],summary["failed"])
        await asyncio.sleep(60)
