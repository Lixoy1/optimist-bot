"""Contextual social policy and hard boundaries for private and group conversations."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Literal, Any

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


# Kept for telemetry/compatibility only. It must not gate contextual flirting:
# the model receives the conversation transcript and makes the social judgment.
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
    """Legacy heuristic retained for diagnostics; never used as a permission gate."""
    return bool(_RECIPROCAL_FLIRT_PATTERN.search((text or "").casefold()))


def _coerce_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        normalized = value.strip().casefold()
        if normalized in {"1", "true", "yes", "on", "да", "вкл"}:
            return True
        if normalized in {"0", "false", "no", "off", "нет", "выкл", ""}:
            return False
    return default


def private_flirt_mode_from_settings(settings: Mapping[str, Any] | None) -> str:
    """Return one simple adaptive/off mode, migrating old flirt_mode values safely."""
    values = settings if isinstance(settings, Mapping) else {}
    if "contextual_flirt_enabled" in values:
        enabled = _coerce_bool(values.get("contextual_flirt_enabled"), True)
    elif "flirt_mode" in values:
        legacy_mode = str(values.get("flirt_mode") or "off").strip().casefold()
        enabled = legacy_mode not in {"off", "disabled", "none", "false", "0"}
    else:
        # New private chats default to contextual behavior, never a forced flirt.
        enabled = True
    return "adaptive" if enabled else "off"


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
    private_mode: str = "adaptive",
    group_mode: str = "playful",
    group_enabled: bool = True,
    member_opted_out: bool = False,
    reciprocal_signal: bool = False,
    serious_context: bool = False,
) -> FlirtDecision:
    """Apply permission and boundary guards; conversational judgment belongs to the LLM."""
    if serious_context:
        return FlirtDecision("off", False, False, "serious_context")

    if chat_type == "private":
        mode = (private_mode or "adaptive").strip().lower()
        if mode not in PRIVATE_MODES:
            mode = "off"
        if member_opted_out:
            mode = "off"
        return FlirtDecision(
            mode=mode,
            allow_public_lore=True,
            allow_direct_flirt=mode != "off",
            reason="private_contextual_enabled" if mode != "off" else "private_setting_off",
        )

    if chat_type not in {"group", "supergroup"} or not group_enabled:
        return FlirtDecision("off", False, False, "group_flirt_disabled")

    mode = (group_mode or "playful").strip().lower()
    if mode not in GROUP_MODES:
        mode = "playful"

    if mode == "off":
        return FlirtDecision("off", False, False, "group_mode_off")
    if mode == "lore":
        return FlirtDecision("lore", True, False, "public_character_lore")
    if member_opted_out:
        return FlirtDecision("lore", True, False, "member_opted_out")

    # reciprocal_signal is deliberately not consulted here. The full transcript,
    # addressee, social history and boundaries are supplied to the model.
    return FlirtDecision("playful", True, True, "contextual_group_judgment")
