"""Fail-closed access gate for owner-private NOCTURNE memory."""
from __future__ import annotations

from collections.abc import Iterable


def may_access_private_memory(
    *, enabled: bool, chat_type: str, user_id: int | None, owner_user_ids: Iterable[int]
) -> bool:
    """Only allow explicitly enabled private DMs from configured numeric owner IDs."""
    if enabled is not True or chat_type != "private":
        return False
    if user_id is None or isinstance(user_id, bool):
        return False
    try:
        uid = int(user_id)
    except (TypeError, ValueError):
        return False
    allowed: set[int] = set()
    for value in owner_user_ids:
        if isinstance(value, bool):
            continue
        try:
            allowed.add(int(value))
        except (TypeError, ValueError):
            continue
    return bool(allowed) and uid in allowed
