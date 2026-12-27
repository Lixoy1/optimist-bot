"""Deterministic social/flirt policy for private and group conversations."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Literal

_SERIOUS_CONTEXT_PATTERN = re.compile(
    r"(?<!\w)(?:"
    r"умер(?:ла|ли)?|смерт\w*|похорон\w*|утрат\w*|горе|"
    r"мне\s+очень\s+плохо|плохо\s+себя\s+чувств\w*|"
    r"не\s+справляюсь|не\s+могу\s+больше|"
    r"паник\w*|тревог\w*|кризис\w*|в\s+больниц\w*|"
    r"диагноз\w*|операци\w*|травм\w*|"
    r"насили\w*|угрож\w*|суицид\w*|самоповреж\w*|самоубийств\w*|"
    r"покончить\s+с\s+собой|хочу\s+умереть|хочу\s+исчезнуть"
    r")(?!\w)",
    flags=re.IGNORECASE,
)


def detect_serious_context(text: str | None) -> bool:
    """Conservative safety gate for suppressing banter and Easter eggs."""
    return bool(_SERIOUS_CONTEXT_PATTERN.search((text or "").casefold()))

_RECIPROCAL_FLIRT_PATTERN = re.compile(
    r"(?<!\w)(?:"
    r"(?:оптимист(?:ик)?|ботик?|ты|красавчик|красотка|милый|милая|сладкий|малыш\w*|"
    r"очаровашка|сердцеед|обаяшка|симпатичн\w*|прекрасн\w*)"
    r".{0,36}(?:красив\w*|красавчик|красотк\w*|мил\w*|малыш\w*|"
    r"очаров\w*|обнима\w*|целу\w*|скуча\w*|люблю|нравишься|сердцеед|флирт\w*)"
    r"|(?:люблю|обожаю|скучаю|обнимаю|целую)\s+(?:тебя|оптимист(?:ик)?|ботик?)"
    r"|ну\s+что[, ]+(?:красавчик|красотка|сердцеед)"
    r")(?!\w)",
    flags=re.IGNORECASE,
)


def detect_reciprocal_flirt_signal(text: str | None) -> bool:
    """Recognize explicit playful/romantic cues directed at the bot, not plain politeness."""
    return bool(_RECIPROCAL_FLIRT_PATTERN.search((text or "").casefold()))


ChatType = Literal["private", "group", "supergroup"]
PRIVATE_MODES = frozenset({"off", "adaptive", "soft", "playful"})
GROUP_MODES = frozenset({"off", "lore", "playful"})


@dataclass(frozen=True, slots=True)
class FlirtDecision:
    mode: str
    allow_public_lore: bool
    allow_direct_flirt: bool
    reason: str


def resolve_flirt_policy(
    *,
    chat_type: ChatType,
    private_mode: str = "off",
    group_mode: str = "lore",
    group_enabled: bool = True,
    member_opted_out: bool = False,
    reciprocal_signal: bool = False,
    serious_context: bool = False,
) -> FlirtDecision:
    """Resolve flirt behavior before prompt construction; fail closed on invalid input."""
    if serious_context:
        return FlirtDecision("off", False, False, "serious_context")

    if chat_type == "private":
        mode = (private_mode or "off").strip().lower()
        if mode not in PRIVATE_MODES:
            mode = "off"
        if member_opted_out:
            mode = "off"
        return FlirtDecision(
            mode=mode,
            allow_public_lore=True,
            allow_direct_flirt=mode not in {"off", "adaptive"},
            reason="private_setting",
        )

    if chat_type not in {"group", "supergroup"} or not group_enabled:
        return FlirtDecision("off", False, False, "group_flirt_disabled")

    mode = (group_mode or "lore").strip().lower()
    if mode not in GROUP_MODES:
        mode = "lore"

    # Group lore is character-facing and non-targeted. It remains available even
    # when one member opts out of direct flirtation.
    if mode == "off":
        return FlirtDecision("off", False, False, "group_mode_off")
    if mode == "lore":
        return FlirtDecision("lore", True, False, "public_character_lore")
    if member_opted_out:
        return FlirtDecision("lore", True, False, "member_opted_out")
    if not reciprocal_signal:
        return FlirtDecision("lore", True, False, "waiting_for_reciprocity")
    return FlirtDecision("playful", True, True, "reciprocal_group_banter")
