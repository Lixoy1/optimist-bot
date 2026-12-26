"""Authorization helpers for Optimist Mini App and group controls."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .telegram_auth import VerifiedMiniAppIdentity


@dataclass(frozen=True, slots=True)
class ChatAccessResult:
    allowed: bool
    chat_id: int
    chat_scope: str
    reason: str


async def authorize_settings_chat(
    bot: Any,
    identity: VerifiedMiniAppIdentity,
    requested_chat_id: int | None,
) -> ChatAccessResult:
    """Resolve the settings scope and require Telegram admin rights for groups.

    The requested chat ID is untrusted until it matches the caller's private
    chat or Telegram confirms the caller is a group administrator.
    """
    chat_id = identity.user_id if requested_chat_id is None else int(requested_chat_id)

    if chat_id == identity.user_id:
        return ChatAccessResult(
            allowed=True,
            chat_id=chat_id,
            chat_scope="private",
            reason="verified_private_owner",
        )

    if chat_id >= 0:
        return ChatAccessResult(
            allowed=False,
            chat_id=chat_id,
            chat_scope="invalid",
            reason="cannot_manage_another_private_chat",
        )

    if bot is None or not hasattr(bot, "get_chat_member"):
        return ChatAccessResult(
            allowed=False,
            chat_id=chat_id,
            chat_scope="group",
            reason="telegram_permission_checker_unavailable",
        )

    try:
        member = await bot.get_chat_member(chat_id, identity.user_id)
    except Exception:
        return ChatAccessResult(
            allowed=False,
            chat_id=chat_id,
            chat_scope="group",
            reason="telegram_permission_check_failed",
        )

    status = getattr(member, "status", "")
    if status in {"administrator", "creator"}:
        return ChatAccessResult(
            allowed=True,
            chat_id=chat_id,
            chat_scope="group",
            reason="telegram_group_admin",
        )

    return ChatAccessResult(
        allowed=False,
        chat_id=chat_id,
        chat_scope="group",
        reason="group_admin_required",
    )


def can_access_owner_creative(
    identity: VerifiedMiniAppIdentity,
    *,
    owner_user_id: int,
    chat_id: int,
) -> bool:
    """Owner archive is accessible only to the authenticated owner in PM."""
    return (
        int(owner_user_id) > 0
        and identity.user_id == int(owner_user_id)
        and int(chat_id) == int(owner_user_id)
    )
