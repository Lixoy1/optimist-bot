"""Privacy-aware memory selection for Optimist v3 prompt construction."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Sequence


MemoryScope = Literal[
    "conversation_local",
    "group_shared",
    "user_private",
    "owner_creative",
]


@dataclass(frozen=True, slots=True)
class MemoryFragment:
    scope: MemoryScope
    text: str
    user_id: int | None = None
    chat_id: int | None = None
    source: str = "unspecified"


@dataclass(frozen=True, slots=True)
class MemoryAccessContext:
    chat_id: int
    chat_type: Literal["private", "group", "supergroup"]
    user_id: int
    owner_user_id: int
    allow_owner_creative: bool = False


def is_fragment_authorized(
    fragment: MemoryFragment,
    context: MemoryAccessContext,
) -> bool:
    """Fail closed: only memory whose scope and identity match is selected."""
    if not fragment.text.strip():
        return False

    if fragment.scope == "conversation_local":
        return fragment.chat_id == context.chat_id

    if fragment.scope == "group_shared":
        return (
            context.chat_type in {"group", "supergroup"}
            and fragment.chat_id == context.chat_id
        )

    if fragment.scope == "user_private":
        return (
            context.chat_type == "private"
            and fragment.user_id == context.user_id
        )

    if fragment.scope == "owner_creative":
        return (
            context.chat_type == "private"
            and context.user_id == context.owner_user_id
            and fragment.user_id == context.owner_user_id
            and context.allow_owner_creative
        )

    return False


def select_authorized_memory(
    fragments: Sequence[MemoryFragment],
    context: MemoryAccessContext,
    max_chars: int = 6000,
) -> tuple[MemoryFragment, ...]:
    """Select authorized fragments under a deterministic character budget.

    Fragments are considered in the order supplied by the retrieval layer.
    A single oversized fragment is truncated; unauthorized fragments never
    consume the budget.
    """
    budget = max(0, int(max_chars))
    selected: list[MemoryFragment] = []
    used = 0

    for fragment in fragments:
        if not is_fragment_authorized(fragment, context):
            continue
        remaining = budget - used
        if remaining <= 0:
            break
        text = fragment.text.strip()
        if len(text) > remaining:
            text = text[:remaining]
        if not text:
            continue
        selected.append(
            MemoryFragment(
                scope=fragment.scope,
                text=text,
                user_id=fragment.user_id,
                chat_id=fragment.chat_id,
                source=fragment.source,
            )
        )
        used += len(text)
        if used >= budget:
            break

    return tuple(selected)
