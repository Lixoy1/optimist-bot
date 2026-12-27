"""Deterministic, rate-limited policy for proactive group actions."""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Literal


ActionType = Literal["reaction", "sticker", "text"]


def _safe_float(value, default: float) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_bool(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on", "да", "вкл"}:
            return True
        if normalized in {"0", "false", "no", "off", "нет", "выкл", ""}:
            return False
    return default


@dataclass(frozen=True, slots=True)
class ActivitySettings:
    reply_policy: Literal["mention_and_reply", "ambient"] = "mention_and_reply"
    reaction_rate: float = 0.0
    sticker_rate: float = 0.0
    ambient_text_rate: float = 0.0
    reactions_enabled: bool = False
    stickers_enabled: bool = False
    sleep_mode: bool = False
    silence_until: float = 0.0
    quiet_until: float = 0.0
    cooldown_seconds: int = 60
    max_actions_per_hour: int = 3
    max_actions_per_user_hour: int = 1

    def normalized(self) -> "ActivitySettings":
        clamp_rate = lambda value: max(0.0, min(_safe_float(value, 0.0), 1.0))
        reactions_enabled = _safe_bool(self.reactions_enabled)
        stickers_enabled = _safe_bool(self.stickers_enabled)
        reaction_rate = clamp_rate(self.reaction_rate) if reactions_enabled else 0.0
        sticker_rate = clamp_rate(self.sticker_rate) if stickers_enabled else 0.0
        ambient_text_rate = clamp_rate(self.ambient_text_rate)
        total_rate = reaction_rate + sticker_rate + ambient_text_rate
        if total_rate > 1.0:
            reaction_rate /= total_rate
            sticker_rate /= total_rate
            ambient_text_rate /= total_rate

        reply_policy = (
            self.reply_policy
            if self.reply_policy in {"mention_and_reply", "ambient"}
            else "mention_and_reply"
        )
        return ActivitySettings(
            reply_policy=reply_policy,
            reaction_rate=reaction_rate,
            sticker_rate=sticker_rate,
            ambient_text_rate=ambient_text_rate,
            reactions_enabled=reactions_enabled,
            stickers_enabled=stickers_enabled,
            sleep_mode=_safe_bool(self.sleep_mode),
            silence_until=max(0.0, _safe_float(self.silence_until, 0.0)),
            quiet_until=max(0.0, _safe_float(self.quiet_until, 0.0)),
            cooldown_seconds=max(0, min(_safe_int(self.cooldown_seconds, 3600), 3600)),
            max_actions_per_hour=max(0, min(_safe_int(self.max_actions_per_hour, 0), 100)),
            max_actions_per_user_hour=max(0, min(_safe_int(self.max_actions_per_user_hour, 0), 20)),
        )

    @classmethod
    def for_new_chat(cls) -> "ActivitySettings":
        """Safe defaults: explicit replies only, no ambient activity."""
        return cls()

    @classmethod
    def from_legacy(cls, old: dict) -> "ActivitySettings":
        """Translate old chat settings without changing their saved values."""
        level = max(0.0, min(_safe_float(old.get("activity_level", 0.10), 0.0), 1.0))
        sticker_rate = max(
            0.0,
            min(_safe_float(old.get("sticker_chance", 0.05), 0.0), 1.0),
        )

        request_only = _safe_bool(old.get("request_only", False))
        reactions_enabled = _safe_bool(old.get("context_reactions", True), True)
        stickers_enabled = _safe_bool(old.get("stickers_enabled", True), True)
        return cls(
            reply_policy="mention_and_reply" if request_only else "ambient",
            reaction_rate=level if reactions_enabled else 0.0,
            sticker_rate=sticker_rate if stickers_enabled else 0.0,
            ambient_text_rate=min(level * 0.25, 0.12) if not request_only else 0.0,
            reactions_enabled=reactions_enabled,
            stickers_enabled=stickers_enabled,
            sleep_mode=_safe_bool(old.get("sleep_mode", False)),
            silence_until=_safe_float(old.get("silence_until", 0.0), 0.0),
            cooldown_seconds=60,
            max_actions_per_hour=3,
            max_actions_per_user_hour=1,
        ).normalized()


@dataclass(frozen=True, slots=True)
class ActivityEvent:
    update_id: int
    chat_id: int
    user_id: int
    timestamp: float
    chat_type: Literal["private", "group", "supergroup"]
    is_bot: bool = False
    is_command: bool = False
    is_addressed: bool = False
    is_reply_to_bot: bool = False


@dataclass(frozen=True, slots=True)
class ActivityDecision:
    action: ActionType | None
    reason: str


@dataclass(frozen=True, slots=True)
class _RecordedAction:
    chat_id: int
    user_id: int
    timestamp: float
    action: ActionType


class ActivityLedger:
    """In-memory guard for duplicate updates and per-chat/per-user hourly caps.

    Production integration should persist the event ledger in SQLite so limits
    survive restarts. This class provides the deterministic policy surface.
    """

    def __init__(self, *, retention_seconds: int = 3600, max_seen_updates: int = 10000):
        self.retention_seconds = max(60, int(retention_seconds))
        self.max_seen_updates = max(100, int(max_seen_updates))
        self._seen: set[int] = set()
        self._seen_order: deque[int] = deque()
        self._actions: deque[_RecordedAction] = deque()

    def claim_update(self, update_id: int) -> bool:
        if update_id in self._seen:
            return False
        self._seen.add(update_id)
        self._seen_order.append(update_id)
        while len(self._seen_order) > self.max_seen_updates:
            old = self._seen_order.popleft()
            self._seen.discard(old)
        return True

    def prune(self, now: float) -> None:
        cutoff = _safe_float(now, 0.0) - self.retention_seconds
        # Do not assume events arrive in timestamp order.
        self._actions = deque(
            item for item in self._actions if item.timestamp >= cutoff
        )

    def can_act(self, event: ActivityEvent, settings: ActivitySettings) -> tuple[bool, str]:
        cfg = settings.normalized()
        self.prune(event.timestamp)
        if cfg.max_actions_per_hour == 0:
            return False, "hourly_limit_disabled"
        chat_actions = [item for item in self._actions if item.chat_id == event.chat_id]
        if len(chat_actions) >= cfg.max_actions_per_hour:
            return False, "chat_hourly_limit"
        user_actions = [
            item for item in chat_actions if item.user_id == event.user_id
        ]
        if len(user_actions) >= cfg.max_actions_per_user_hour:
            return False, "user_hourly_limit"
        if chat_actions:
            last_chat_action = max(item.timestamp for item in chat_actions)
            if event.timestamp - last_chat_action < cfg.cooldown_seconds:
                return False, "chat_cooldown"
        return True, "allowed"

    def record(self, event: ActivityEvent, action: ActionType) -> None:
        self.prune(event.timestamp)
        self._actions.append(
            _RecordedAction(
                chat_id=event.chat_id,
                user_id=event.user_id,
                timestamp=event.timestamp,
                action=action,
            )
        )


def choose_proactive_action(
    event: ActivityEvent,
    settings: ActivitySettings,
    ledger: ActivityLedger,
    *,
    random_value: float,
) -> ActivityDecision:
    """Choose zero or one proactive action. Direct replies use the normal reply path."""
    if not ledger.claim_update(event.update_id):
        return ActivityDecision(None, "duplicate_update")

    cfg = settings.normalized()
    if event.chat_type not in {"group", "supergroup"}:
        return ActivityDecision(None, "not_a_group")
    if event.is_bot:
        return ActivityDecision(None, "bot_message")
    if event.is_command:
        return ActivityDecision(None, "command_message")
    if event.is_addressed or event.is_reply_to_bot:
        return ActivityDecision(None, "explicit_request_uses_reply_path")
    if cfg.sleep_mode:
        return ActivityDecision(None, "sleep_mode")
    if event.timestamp < max(cfg.silence_until, cfg.quiet_until):
        return ActivityDecision(None, "quiet_or_silence")
    if cfg.reply_policy != "ambient":
        return ActivityDecision(None, "mention_and_reply_only")

    allowed, reason = ledger.can_act(event, cfg)
    if not allowed:
        return ActivityDecision(None, reason)

    rates = [
        ("reaction", cfg.reaction_rate if cfg.reactions_enabled else 0.0),
        ("sticker", cfg.sticker_rate if cfg.stickers_enabled else 0.0),
        ("text", cfg.ambient_text_rate),
    ]
    total_rate = sum(rate for _, rate in rates)
    if total_rate <= 0.0:
        return ActivityDecision(None, "all_proactive_actions_disabled")

    if not math.isfinite(_safe_float(random_value, float("nan"))):
        return ActivityDecision(None, "random_gate_not_triggered")
    value = max(0.0, min(float(random_value), 0.999999999))
    if value >= min(total_rate, 1.0):
        return ActivityDecision(None, "random_gate_not_triggered")

    threshold = 0.0
    for action, rate in rates:
        threshold += rate
        if value < threshold:
            selected = action  # type: ignore[assignment]
            ledger.record(event, selected)
            return ActivityDecision(selected, "selected")

    return ActivityDecision(None, "no_action_selected")
