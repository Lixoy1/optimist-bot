#!/usr/bin/env python3
"""One-shot New Year 2027 broadcast for the NOCTURNE Telegram bot."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import FSInputFile
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv("/etc/nocturne/nocturne.env", override=False)

IMAGE_PATH = Path(os.getenv(
    "NOCTURNE_NEW_YEAR_IMAGE",
    str(ROOT / "nocturne" / "assets" / "new-year-2027.png"),
))
TEXT_PATH = Path(os.getenv(
    "NOCTURNE_NEW_YEAR_TEXT",
    str(ROOT / "nocturne" / "data" / "broadcasts" / "new-year-2027.html"),
))
STATE_PATH = Path(os.getenv(
    "NOCTURNE_NEW_YEAR_STATE_PATH",
    "/var/lib/nocturne/new-year-2027-state.json",
))


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE_PATH.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(STATE_PATH)


async def main() -> None:
    token = os.getenv("NOCTURNE_BOT_TOKEN", "").strip()
    raw_chat_id = os.getenv("NOCTURNE_NEW_YEAR_CHAT_ID", "").strip()
    if not token:
        raise RuntimeError("NOCTURNE_BOT_TOKEN is missing in /etc/nocturne/nocturne.env")
    if not raw_chat_id:
        raise RuntimeError("NOCTURNE_NEW_YEAR_CHAT_ID is missing in /etc/nocturne/nocturne.env")
    try:
        chat_id = int(raw_chat_id)
    except ValueError as exc:
        raise RuntimeError("NOCTURNE_NEW_YEAR_CHAT_ID must be a numeric Telegram chat ID") from exc

    if not IMAGE_PATH.is_file():
        raise FileNotFoundError(f"New Year image not found: {IMAGE_PATH}")
    if not TEXT_PATH.is_file():
        raise FileNotFoundError(f"New Year text not found: {TEXT_PATH}")

    text = TEXT_PATH.read_text(encoding="utf-8").strip()
    if not text:
        raise RuntimeError("New Year message text is empty")

    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {}
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cannot read broadcast state file {STATE_PATH}: {exc}") from exc

    if state.get("complete"):
        logging.info("NOCTURNE New Year 2027 broadcast already completed; skipping duplicate.")
        return

    thread_id_raw = os.getenv("NOCTURNE_NEW_YEAR_THREAD_ID", "").strip()
    send_options = {}
    if thread_id_raw:
        send_options["message_thread_id"] = int(thread_id_raw)

    bot = Bot(
        token=token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    try:
        if not state.get("photo_sent"):
            await bot.send_photo(
                chat_id=chat_id,
                photo=FSInputFile(IMAGE_PATH),
                caption="🌙 <b>С Новым 2027 годом!</b>\n🦇 <i>NOCTURNE · Архив Алой Луны</i>",
                **send_options,
            )
            state["photo_sent"] = True
            save_state(state)
            logging.info("New Year poster sent to chat %s.", chat_id)

        if not state.get("text_sent"):
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                **send_options,
            )
            state["text_sent"] = True
            save_state(state)
            logging.info("New Year greeting sent to chat %s.", chat_id)

        state["complete"] = True
        save_state(state)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    asyncio.run(main())
