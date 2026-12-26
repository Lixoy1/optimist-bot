"""Server-side verification of Telegram Mini App initData for Optimist.

Never accept initDataUnsafe, client-supplied user IDs or client-supplied role flags.
The caller must validate group membership/administrator status separately via Bot API.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl


class TelegramInitDataError(ValueError):
    """Raised when Telegram Mini App authentication data is invalid or expired."""


@dataclass(frozen=True, slots=True)
class VerifiedMiniAppIdentity:
    user_id: int
    auth_date: int
    first_name: str
    last_name: str = ""
    username: str = ""
    language_code: str = ""
    query_id: str = ""
    chat_instance: str = ""
    chat_id: int | None = None
    chat_type: str = ""
    allows_write_to_pm: bool = False


def _parse_raw_init_data(raw_init_data: str) -> dict[str, str]:
    if not isinstance(raw_init_data, str) or not raw_init_data:
        raise TelegramInitDataError("Missing Telegram initData")
    if len(raw_init_data) > 16_384:
        raise TelegramInitDataError("Telegram initData is too large")

    try:
        pairs = parse_qsl(
            raw_init_data,
            keep_blank_values=True,
            strict_parsing=True,
            encoding="utf-8",
            errors="strict",
            max_num_fields=100,
        )
    except (ValueError, UnicodeError) as exc:
        raise TelegramInitDataError("Malformed Telegram initData") from exc

    result: dict[str, str] = {}
    for key, value in pairs:
        if not key or key in result:
            raise TelegramInitDataError("Duplicate or empty initData field")
        result[key] = value

    if "hash" not in result:
        raise TelegramInitDataError("Telegram initData has no hash")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", result["hash"]):
        raise TelegramInitDataError("Telegram initData hash has an invalid format")
    return result


def _telegram_data_check_string(fields: dict[str, str]) -> str:
    return "\n".join(
        f"{key}={value}"
        for key, value in sorted(fields.items())
        if key != "hash"
    )


def _decode_json_object(value: str, field_name: str) -> dict:
    try:
        decoded = json.loads(value)
    except (TypeError, ValueError) as exc:
        raise TelegramInitDataError(f"Invalid {field_name} JSON") from exc
    if not isinstance(decoded, dict):
        raise TelegramInitDataError(f"{field_name} must be a JSON object")
    return decoded


def verify_init_data(
    raw_init_data: str,
    bot_token: str,
    *,
    now: int | None = None,
    max_age_seconds: int = 3600,
    future_tolerance_seconds: int = 60,
) -> VerifiedMiniAppIdentity:
    """Verify raw Telegram.WebApp.initData and return the authenticated user.

    HMAC scheme follows Telegram's Mini Apps documentation:
    secret_key = HMAC_SHA256(key="WebAppData", message=bot_token)
    expected_hash = HMAC_SHA256(key=secret_key, message=data_check_string)
    """
    if not isinstance(bot_token, str) or not bot_token.strip():
        raise TelegramInitDataError("Optimist Telegram bot token is not configured")

    fields = _parse_raw_init_data(raw_init_data)
    received_hash = fields.pop("hash").lower()
    data_check_string = _telegram_data_check_string(fields)

    secret_key = hmac.new(
        b"WebAppData",
        bot_token.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    expected_hash = hmac.new(
        secret_key,
        data_check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected_hash, received_hash):
        raise TelegramInitDataError("Telegram initData signature verification failed")

    try:
        auth_date = int(fields["auth_date"])
    except (KeyError, TypeError, ValueError) as exc:
        raise TelegramInitDataError("Telegram initData has an invalid auth_date") from exc

    current_time = int(time.time()) if now is None else int(now)
    if auth_date > current_time + max(0, int(future_tolerance_seconds)):
        raise TelegramInitDataError("Telegram initData auth_date is in the future")
    if current_time - auth_date > max(1, int(max_age_seconds)):
        raise TelegramInitDataError("Telegram initData has expired")

    if "user" not in fields:
        raise TelegramInitDataError("Telegram initData has no authenticated user")
    user = _decode_json_object(fields["user"], "user")

    try:
        user_id = int(user["id"])
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise TelegramInitDataError("Telegram initData user has an invalid ID") from exc
    if user_id <= 0:
        raise TelegramInitDataError("Telegram initData user ID must be positive")

    first_name = user.get("first_name", "")
    last_name = user.get("last_name", "")
    username = user.get("username", "")
    language_code = user.get("language_code", "")
    if not all(isinstance(item, str) for item in (first_name, last_name, username, language_code)):
        raise TelegramInitDataError("Telegram initData user profile fields are invalid")

    chat_id = None
    chat_type = ""
    if "chat" in fields:
        chat = _decode_json_object(fields["chat"], "chat")
        try:
            chat_id = int(chat["id"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise TelegramInitDataError("Telegram initData chat has an invalid ID") from exc
        chat_type = chat.get("type", "")
        if chat_type not in {"group", "supergroup", "channel"}:
            raise TelegramInitDataError("Telegram initData chat type is invalid")

    return VerifiedMiniAppIdentity(
        user_id=user_id,
        auth_date=auth_date,
        first_name=first_name,
        last_name=last_name,
        username=username,
        language_code=language_code,
        query_id=fields.get("query_id", ""),
        chat_instance=fields.get("chat_instance", ""),
        chat_id=chat_id,
        chat_type=chat_type,
        allows_write_to_pm=fields.get("allows_write_to_pm", "").lower() == "true",
    )



def verify_optimist_init_data(
    raw_init_data: str,
    *,
    env: dict[str, str] | None = None,
    now: int | None = None,
    max_age_seconds: int = 3600,
) -> VerifiedMiniAppIdentity:
    """Verify Mini App data using only Optimist's dedicated Telegram token."""
    source = os.environ if env is None else env
    bot_token = source.get("OPTIMIST_TELEGRAM_BOT_TOKEN", "").strip()
    if not bot_token:
        raise TelegramInitDataError(
            "OPTIMIST_TELEGRAM_BOT_TOKEN is not configured"
        )
    return verify_init_data(
        raw_init_data,
        bot_token,
        now=now,
        max_age_seconds=max_age_seconds,
    )
