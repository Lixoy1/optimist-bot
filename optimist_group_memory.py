#!/usr/bin/env python3
"""Legacy-style conversation brain for Optimist Bot.

The May version felt natural because it gave a capable chat model a broad,
plain transcript and very few meta-rules. This module restores that contract
while keeping the useful production upgrades added later:
- DeepSeek-first inference routing with optional Gemini/OpenRouter fallbacks;
- persistent memory of Optimist Bot's own replies;
- provider diagnostics that never expose secrets;
- startup readiness against a real DeepSeek completion;
- safe fallback behavior when secondary providers are not configured.

There is deliberately no reset/followup/ambient state machine deciding what
history the model may see. The model receives one rolling Telegram transcript
and resolves the topic itself, like the original implementation did.
"""

import asyncio
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional

import aiohttp

import optimist_knowledge


# The old code used CONTEXT_MAX_MESSAGES=25 human messages. This unified window
# is a little larger because it now also includes the bot's own replies.
GROUP_CONTEXT_MAX_MESSAGES = max(25, int(os.getenv("GROUP_CONTEXT_MAX_MESSAGES", "36")))
GROUP_CONTEXT_MAX_CHARS = max(8000, int(os.getenv("GROUP_CONTEXT_MAX_CHARS", "18000")))
ASSISTANT_MEMORY_MAX = max(30, int(os.getenv("ASSISTANT_MEMORY_MAX", "160")))

# Legacy model slots retained for source compatibility. The production v3
# runtime replaces the dialogue slot with DeepSeek and leaves the old fallback
# slot empty because Groq is no longer part of this deployment.
LEGACY_DIALOGUE_MODEL = os.getenv("OPTIMIST_DIALOGUE_MODEL", "openai/gpt-oss-20b").strip() or "openai/gpt-oss-20b"
GROUP_GROQ_FALLBACK_MODEL = os.getenv("GROUP_GROQ_FALLBACK_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"
# The alias below exists only for old imports; readiness now means the required
# DeepSeek primary completed a real inference request.
REQUIRE_AI_READY = os.getenv(
    "OPTIMIST_REQUIRE_AI_READY", "1"
).strip().lower() not in {"0", "false", "no", "off"}
# Backward-compatible alias for integrations that still read the old name.
REQUIRE_GROQ_READY = REQUIRE_AI_READY

# Qwen's current non-thinking guidance favors lower temperature for coherence;
# Humor gets a wider creative range while the normal persona stays logical.
MODE_TEMPERATURES = {
    "optimist": float(os.getenv("OPTIMIST_TEMP", "0.72")),
    "pessimist": float(os.getenv("PESSIMIST_TEMP", "0.76")),
    "mafioso": float(os.getenv("MAFIOSO_TEMP", "0.78")),
    "pyramid_expert": float(os.getenv("PYRAMID_EXPERT_TEMP", "0.58")),
    "optimist_noir": float(os.getenv("OPTIMIST_NOIR_TEMP", "0.84")),
}
MODE_TEMPERATURES["humor"] = MODE_TEMPERATURES["optimist_noir"]
MODE_TEMPERATURES["investor_genius"] = MODE_TEMPERATURES["pyramid_expert"]

def _canonical_mood_key(app: Any, value: str) -> str:
    canonicalizer = getattr(app, "canonical_mood_key", None)
    if callable(canonicalizer):
        return canonicalizer(value)
    aliases = {"humor": "optimist_noir", "investor_genius": "pyramid_expert"}
    raw = str(value or "optimist").strip().lower()
    key = aliases.get(raw, raw)
    return key if key in MODE_TEMPERATURES else "optimist"


AI_DIAGNOSTICS: Dict[str, Any] = {
    "last_provider": "none",
    "last_model": "none",
    "last_status": None,
    "last_error": "",
    "last_latency_ms": 0,
    "last_ts": 0.0,
    "startup_ready": False,
    "startup_detail": "not checked",
}

_BASE_GET_LLM = None
_BASE_STARTUP = None

AUTO_ACTION_WINDOW_SECONDS = max(60, min(int(os.getenv("OPTIMIST_AUTO_ACTION_WINDOW_SECONDS", "600")), 3600))
AUTO_ACTION_MAX_PER_WINDOW = max(1, min(int(os.getenv("OPTIMIST_AUTO_ACTION_MAX_PER_WINDOW", "8")), 100))
AUTO_TEXT_REPLY_MAX_PER_WINDOW = max(1, min(int(os.getenv("OPTIMIST_AUTO_TEXT_REPLY_MAX_PER_WINDOW", "3")), 20))
AUTONOMOUS_NO_REPLY_TOKEN = "[[OPTIMIST_NO_REPLY]]"


def automatic_text_reply_chance(activity_level: float) -> float:
    """Give passive conversation a real chance to engage without making it noisy."""
    activity = max(0.0, min(1.0, float(activity_level)))
    if activity <= 0.0:
        return 0.0
    return round(min(0.45, max(0.15, activity * 0.75)), 4)


def choose_automatic_action(
    *,
    activity_level: float,
    sticker_chance: float,
    stickers_available: bool,
    stickers_enabled: bool,
    text_candidate: bool,
    text_enabled: bool,
    reactions_enabled: bool,
    roll: Optional[Callable[[], float]] = None,
) -> Optional[str]:
    """Choose one passive group action, giving useful text a chance before reactions."""
    draw = roll or __import__("random").random
    activity = max(0.0, min(1.0, float(activity_level)))
    sticker_probability = max(0.0, min(0.25, float(sticker_chance)))

    if stickers_enabled and stickers_available and sticker_probability > 0.0:
        if draw() < sticker_probability:
            return "sticker"

    # Text used to sit after reactions. At 100% activity every eligible message
    # was reacted to first, so the bot never joined the discussion with words.
    if text_candidate and text_enabled:
        text_probability = automatic_text_reply_chance(activity)
        if text_probability > 0.0 and draw() < text_probability:
            return "text"

    if reactions_enabled and activity > 0.0 and draw() < activity:
        return "reaction"
    return None


def is_no_reply_response(response: Optional[str]) -> bool:
    """Recognize the private sentinel used only for optional group interjections."""
    return (response or "").strip().casefold() == AUTONOMOUS_NO_REPLY_TOKEN.casefold()


class AutomaticActionGate:
    """Atomic in-process throttle for non-requested group activity."""

    def __init__(
        self,
        *,
        window_seconds: int = AUTO_ACTION_WINDOW_SECONDS,
        max_actions: int = AUTO_ACTION_MAX_PER_WINDOW,
        max_text_replies: int = AUTO_TEXT_REPLY_MAX_PER_WINDOW,
        max_seen_messages: int = 256,
    ) -> None:
        self.window_seconds = max(1, int(window_seconds))
        self.max_actions = max(1, int(max_actions))
        self.max_text_replies = max(1, int(max_text_replies))
        self.max_seen_messages = max(16, int(max_seen_messages))
        self._buckets: Dict[tuple[int, Optional[int]], Dict[str, Any]] = {}

    def reserve(
        self,
        chat_id: int,
        thread_id: Optional[int],
        message_id: Optional[int],
        action_type: str,
        *,
        cooldown_seconds: int = 30,
        now: Optional[float] = None,
    ) -> bool:
        """Reserve one action before awaiting Telegram, preventing parallel duplicates."""
        if action_type not in {"sticker", "reaction", "text"}:
            raise ValueError("Unsupported automatic action type")
        current = time.monotonic() if now is None else float(now)
        key = (int(chat_id), thread_id)
        state = self._buckets.setdefault(
            key,
            {"events": [], "seen_message_ids": [], "last_action_at": None},
        )

        seen = state["seen_message_ids"]
        if message_id is not None:
            normalized_id = str(message_id)
            if normalized_id in seen:
                return False
            seen.append(normalized_id)
            if len(seen) > self.max_seen_messages:
                del seen[:-self.max_seen_messages]

        events = [
            event for event in state["events"]
            if current - float(event["ts"]) < self.window_seconds
        ]
        state["events"] = events

        last_action_at = state.get("last_action_at")
        cooldown = max(0, int(cooldown_seconds))
        if last_action_at is not None and cooldown and current - float(last_action_at) < cooldown:
            return False
        if len(events) >= self.max_actions:
            return False
        if action_type == "text":
            text_count = sum(1 for event in events if event["type"] == "text")
            if text_count >= self.max_text_replies:
                return False

        events.append({
            "ts": current,
            "type": action_type,
            "message_id": None if message_id is None else str(message_id),
        })
        state["last_action_at"] = current
        return True

    def release(
        self,
        chat_id: int,
        thread_id: Optional[int],
        message_id: Optional[int],
        action_type: str,
    ) -> bool:
        """Undo a reservation when the model decides an interjection adds no value."""
        key = (int(chat_id), thread_id)
        state = self._buckets.get(key)
        if not state or message_id is None:
            return False
        normalized_id = str(message_id)
        events = state["events"]
        for index in range(len(events) - 1, -1, -1):
            event = events[index]
            if event.get("message_id") == normalized_id and event.get("type") == action_type:
                del events[index]
                state["last_action_at"] = events[-1]["ts"] if events else None
                return True
        return False


def reserve_automatic_action(
    app: Any,
    chat_id: int,
    thread_id: Optional[int],
    message_id: Optional[int],
    action_type: str,
    *,
    cooldown_seconds: int = 30,
    now: Optional[float] = None,
) -> bool:
    """Use one gate attached to the running bot instance, isolated by chat/topic."""
    gate = getattr(app, "_optimist_auto_action_gate", None)
    if not isinstance(gate, AutomaticActionGate):
        gate = AutomaticActionGate()
        app._optimist_auto_action_gate = gate
    return gate.reserve(
        chat_id,
        thread_id,
        message_id,
        action_type,
        cooldown_seconds=cooldown_seconds,
        now=now,
    )


def release_automatic_action(
    app: Any,
    chat_id: int,
    thread_id: Optional[int],
    message_id: Optional[int],
    action_type: str,
) -> bool:
    """Release a reserved automatic action if the model intentionally stays quiet."""
    gate = getattr(app, "_optimist_auto_action_gate", None)
    if not isinstance(gate, AutomaticActionGate):
        return False
    return gate.release(chat_id, thread_id, message_id, action_type)


def settle_automatic_action(
    app: Any,
    chat_id: int,
    thread_id: Optional[int],
    message_id: Optional[int],
    action_type: str,
    *,
    succeeded: bool,
) -> bool:
    """Keep successful actions charged and refund failed/no-op side effects."""
    if succeeded:
        return False
    return release_automatic_action(app, chat_id, thread_id, message_id, action_type)


def is_reply_to_optimist(from_user: Any, bot_id: Optional[int], bot_username: Optional[str]) -> bool:
    """Identify a reply to the bot by stable Telegram ID, with username fallback."""
    if from_user is None:
        return False
    if (
        getattr(from_user, "is_bot", False)
        and bot_id is not None
        and getattr(from_user, "id", None) == bot_id
    ):
        return True
    username = (getattr(from_user, "username", None) or "").lstrip("@").casefold()
    expected = (bot_username or "").lstrip("@").casefold()
    return bool(expected and username == expected and getattr(from_user, "is_bot", False))


def _assistant_memory(app, chat_id: int) -> List[Dict[str, Any]]:
    raw = app.chat_settings[str(chat_id)].get("assistant_memory", [])
    return raw if isinstance(raw, list) else []


def _rolling_history(
    app,
    chat_id: int,
    *,
    thread_id: Optional[int] = None,
    current_message_id: Optional[int] = None,
    reply_to_message_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Merge turns from one chat/topic only, including Optimist's own replies."""
    try:
        humans = app.get_recent_messages(
            chat_id,
            limit=GROUP_CONTEXT_MAX_MESSAGES * 4,
            thread_id=thread_id,
            exact_thread=True,
        )
    except TypeError:
        # Compatibility with legacy test doubles or older app adapters.
        humans = app.get_recent_messages(
            chat_id,
            limit=GROUP_CONTEXT_MAX_MESSAGES * 4,
        )
        if thread_id is not None:
            humans = [item for item in humans if item.get("thread_id") == thread_id]
    if current_message_id is not None:
        # Prefer exact IDs so concurrent updates cannot remove one another.
        has_exact_id = any(
            str(item.get("message_id")) == str(current_message_id)
            for item in humans
        )
        if has_exact_id:
            humans = [
                item for item in humans
                if str(item.get("message_id")) != str(current_message_id)
            ]
        elif humans:
            # Legacy history predates message IDs; its just-recorded current turn
            # is still the newest item, so retain the old safe fallback.
            humans = humans[:-1]
    elif humans:
        # Backward compatibility for callers that do not identify their turn.
        humans = humans[:-1]

    assistants = [
        item for item in _assistant_memory(app, chat_id)
        if item.get("thread_id") == thread_id
    ]
    combined = [*humans, *assistants]
    combined.sort(key=lambda item: float(item.get("ts", 0.0)))

    # Pin a reply target even when it has fallen outside the final rolling window.
    recent = combined[-GROUP_CONTEXT_MAX_MESSAGES:]
    target = _find_reply_target(app, chat_id, thread_id, reply_to_message_id)
    if target is not None and not any(
        str(item.get("message_id")) == str(reply_to_message_id)
        for item in recent
    ):
        recent = [target, *recent[-(GROUP_CONTEXT_MAX_MESSAGES - 1):]]
        recent.sort(key=lambda item: float(item.get("ts", 0.0)))

    return recent



def _find_reply_target(
    app,
    chat_id: int,
    thread_id: Optional[int],
    reply_to_message_id: Optional[int],
) -> Optional[Dict[str, Any]]:
    """Find the exact replied-to message in this chat topic, including bot turns."""
    if reply_to_message_id is None:
        return None
    stats = getattr(app, "chat_stats", {})
    state = stats.get(str(chat_id), {}) if hasattr(stats, "get") else {}
    stored_messages = state.get("messages", []) if isinstance(state, dict) else []
    candidates = [*stored_messages, *_assistant_memory(app, chat_id)]
    expected_id = str(reply_to_message_id)
    for item in reversed(candidates):
        if str(item.get("message_id")) == expected_id and item.get("thread_id") == thread_id:
            return item
    return None


def build_group_context(messages: List[Dict[str, Any]], max_chars: int = GROUP_CONTEXT_MAX_CHARS) -> str:
    """Format a plain Telegram transcript, preserving participants and replies."""
    lines: List[str] = []
    used = 0
    for item in reversed(messages):
        text = (item.get("text") or "").replace("\n", " ").strip()
        if not text:
            continue
        is_bot = bool(item.get("is_bot"))
        author = "Optimist Bot" if is_bot else (item.get("user") or item.get("username") or "участник")
        reply_to = (item.get("reply_to_user") or "").strip()
        prefix = f"{author} → {reply_to}" if reply_to else str(author)
        reply_to_message_id = item.get("reply_to_message_id")
        message_id = item.get("message_id")
        if reply_to_message_id is not None:
            prefix += f" [ответ на сообщение #{reply_to_message_id}]"
        if message_id is not None:
            prefix = f"[сообщение #{message_id}] {prefix}"
        line = f"{prefix}: {text[:1200]}"
        cost = len(line) + 1
        if lines and used + cost > max_chars:
            break
        lines.append(line)
        used += cost
    lines.reverse()
    return "\n".join(lines) if lines else "Контекста пока нет."


def group_context_mode(text: str, current_item: Optional[Dict[str, Any]] = None) -> str:
    """Compatibility helper: the legacy brain intentionally has one mode."""
    return "legacy"




def is_automatic_text_candidate(
    text: str,
    *,
    replying_to_another_participant: bool = False,
) -> bool:
    """Filter noise but let the model join substantive discussions between people."""
    value = (text or "").strip()
    if not value or value.startswith("/"):
        return False
    meaningful_chars = sum(1 for char in value if char.isalnum())
    if meaningful_chars < 4:
        return False
    if replying_to_another_participant and len(value) < 48:
        opportunity = re.search(
            r"[?]|\b(помоги|помогите|кто знает|что думаете|как считаете|посоветуйте|"
            r"подскажите|есть идея|предлагаю|ищу|нужен совет|интересно|обсудим)\b",
            value,
            flags=re.IGNORECASE,
        )
        if not opportunity:
            return False
    return True


def autonomous_group_participation_instruction() -> str:
    """Encourage useful, context-aware participation without forced chatter."""
    return (
        "\n\nТЫ САМ МОЖЕШЬ ВКЛЮЧАТЬСЯ В ОБЩЕЕ ОБСУЖДЕНИЕ. "
        "Ты не молчаливый наблюдатель и не ждёшь только прямого вызова. "
        "Подхватывай интересные темы по смыслу всей переписки, добавляй точную мысль, "
        "удачную шутку, лёгкий подкол или короткий вопрос, который развивает разговор. "
        "Если участник рассказывает о проблеме, сомнении или задаче, предложи конкретную "
        "помощь или полезный следующий шаг, но не навязывайся. "
        "Можешь подключиться к содержательному разговору даже если участник отвечает "
        "другому человеку, когда твой вклад действительно дополняет тему. "
        "Не перебивай личный конфликт, интимный разговор или короткий обмен репликами, "
        "если тебе нечего добавить. Не повторяй уже сказанное и не пингуй людей через "
        "@username без необходимости. В самовольной реплике пиши естественно, как участник "
        "группы, без обязательного обращения по имени. "
        f"Если сейчас нет полезного, интересного или уместного вклада, верни ровно "
        f"{AUTONOMOUS_NO_REPLY_TOKEN} и больше ничего."
    )


def contextual_playfulness_instruction(enabled: bool = True) -> str:
    """Let the model choose playful tone from context without a dedicated flirt command."""
    if enabled:
        return (
            "Сам оценивай контекст, динамику беседы и ответную реакцию собеседника: "
            "отдельной команды для флирта нет. Лёгкая игривость, небольшой подкол или "
            "ненавязчивый комплимент могут исходить и от тебя, если разговор уже тёплый, "
            "дружеский или явно игровой. Это редкий оттенок общения, а не обязательный режим. "
            "Не считай обычную вежливость, благодарность или один эмодзи приглашением к романтике. "
            "Если собеседник отвечает нейтрально, холодно или меняет тему, сразу возвращайся к "
            "обычному дружескому тону и не предпринимай повторных попыток. "
            "Не флиртуй по шаблону, не делай это в каждом ответе, не переноси симпатию между "
            "участниками и не вмешивайся в романтический диалог двух людей. В группе адресная "
            "игривость допустима только при ясном взаимном тоне. При серьёзной проблеме, "
            "конфликте, тревоге, горе или уязвимом состоянии флирт полностью выключен: "
            "выбирай спокойную поддержку."
        )
    return (
        "Сохраняй дружеский, живой и юмористический характер, но не используй флирт, "
        "кокетство, романтические намёки и двусмысленные комплименты."
    )


def _legacy_system_prompt(
    app,
    mood_key: str,
    user_name: str,
    context: str,
    *,
    autonomous: bool = False,
    scheduled: bool = False,
) -> str:
    """Keep the May prompt contract intentionally short and model-led."""
    mood_key = _canonical_mood_key(app, mood_key)
    mood = app.MOODS.get(mood_key, app.MOODS["optimist"])
    extra = ""
    if mood_key == "optimist_noir":
        extra = (
            "\nДержи ночную, сдержанную и эмоционально точную интонацию. Используй тёмную романтику только когда она действительно подходит беседе; "
            "не превращай каждый ответ в монолог или стихотворение."
        )
    elif mood_key == "pyramid_expert":
        extra = (
            "\nРазбирай денежную механику без рекламного восторга. Отличай факты от заявлений и гипотез; не обещай доходность."
        )
    elif mood_key == "optimist":
        extra = (
            "\nЕсли есть естественная комедийная возможность, строй шутку на конкретной детали и callback к переписке. "
            "Не выдавай случайный анекдот из справочника и не объясняй punchline."
        )
    elif mood_key == "mafioso":
        extra = "\nПодхватывай игровую тему как живой участник чата, а не как справочник по Мафии."

    address_rule = (
        "Ты пишешь сообщение для всей группы. Не начинай с @mention и не обращайся к одному участнику.\n"
        if scheduled
        else (
            "Ты самостоятельно включаешься в общий групповой разговор. Не начинай с @mention "
            "и не обращайся к автору по имени без необходимости.\n"
            if autonomous
            else (
                "Ты отвечаешь на прямое обращение в Telegram. Не начинай каждый ответ с обязательного @mention; "
                "используй упоминание только если оно помогает адресовать ответ в группе.\n"
            )
        )
    )
    return (
        f"{mood['prompt']}{extra}\n"
        f"{address_rule}"
        "НЕ повторяй фразу пользователя. Не пиши 'ты спросил', 'по поводу', 'как я понял'.\n"
        "Отвечай сразу по существу, учитывая контекст, но не пересказывай его дословно.\n"
        "Это реальная переписка нескольких людей, включая твои предыдущие ответы. Сам пойми по смыслу, что относится к текущей реплике.\n\n"
        f"Контекст последних сообщений:\n{context}"
    )


def _clamp_temperature(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _groq_payload(
    model: str,
    system_prompt: str,
    user_text: str,
    max_tokens: int,
    temperature: float,
    *,
    reasoning: bool = False,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ],
        "temperature": _clamp_temperature(temperature),
        "max_completion_tokens": max_tokens,
    }
    if model.startswith("qwen/"):
        payload["reasoning_effort"] = "default" if reasoning else "none"
        payload["reasoning_format"] = "hidden"
        payload["top_p"] = 0.90 if reasoning else 0.80
    elif model.startswith("openai/gpt-oss"):
        payload["reasoning_effort"] = "medium" if reasoning else "low"
        payload["include_reasoning"] = False
    return payload


def _extract_content(data: Dict[str, Any]) -> Optional[str]:
    try:
        choices = data.get("choices") or []
        if not choices:
            return None
        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
    except Exception:
        pass
    return None


def _set_ai_diag(provider: str, model: str, status: Optional[int], latency_ms: int, error: str = "") -> None:
    AI_DIAGNOSTICS.update({
        "last_provider": provider,
        "last_model": model,
        "last_status": status,
        "last_error": (error or "")[:240],
        "last_latency_ms": int(latency_ms),
        "last_ts": time.time(),
    })


def ai_diag_text() -> str:
    provider = AI_DIAGNOSTICS.get("last_provider") or "none"
    model = AI_DIAGNOSTICS.get("last_model") or "none"
    status = AI_DIAGNOSTICS.get("last_status")
    latency = AI_DIAGNOSTICS.get("last_latency_ms") or 0
    error = AI_DIAGNOSTICS.get("last_error") or ""
    ready = "ready" if AI_DIAGNOSTICS.get("startup_ready") else "not-ready"
    base = f"{provider}/{model}"
    if status:
        base += f" HTTP {status}"
    if latency:
        base += f" {latency}ms"
    if error:
        base += f" — {error}"
    return f"{base}; startup={ready}"


async def groq_chat(
    app,
    model: str,
    system_prompt: str,
    user_text: str,
    max_tokens: int,
    temperature: float,
    *,
    reasoning: bool = False,
) -> Optional[str]:
    if not getattr(app, "GROQ_API_KEY", None) or not model:
        return None
    started = time.monotonic()
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {app.GROQ_API_KEY}",
                    "Content-Type": "application/json",
                },
                json=_groq_payload(model, system_prompt, user_text, max_tokens, temperature, reasoning=reasoning),
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                data = await resp.json(content_type=None)
                latency = int((time.monotonic() - started) * 1000)
                if resp.status != 200:
                    detail = str(data)[:220]
                    _set_ai_diag("Groq", model, resp.status, latency, detail)
                    app.logger.warning("Groq legacy brain %s -> %s: %s", model, resp.status, detail)
                    return None
                content = _extract_content(data)
                if content:
                    _set_ai_diag("Groq", model, resp.status, latency)
                    return content
                _set_ai_diag("Groq", model, resp.status, latency, "empty completion")
    except Exception as exc:
        latency = int((time.monotonic() - started) * 1000)
        _set_ai_diag("Groq", model, None, latency, str(exc))
        app.logger.warning("Groq legacy brain %s error: %s", model, exc)
    return None


async def legacy_get_llm_response(
    app,
    hotfixes,
    user_text: str,
    chat_id: int,
    user_name: str,
    *,
    thread_id: Optional[int] = None,
    message_id: Optional[int] = None,
    reply_to_message_id: Optional[int] = None,
    autonomous: bool = False,
) -> str:
    """Restore the original broad-context, low-micromanagement reply contract."""
    cid = str(chat_id)
    settings = app.chat_settings[cid]
    mood_key = _canonical_mood_key(app, settings.get("mood", "optimist"))

    # The pyramid expert keeps its dedicated reasoning route.
    if (
        mood_key == "pyramid_expert"
        and not autonomous
        and _BASE_GET_LLM is not None
        and not getattr(app, "_optimist_v3_runtime", None)
    ):
        return await _BASE_GET_LLM(user_text, chat_id, user_name)

    length = app.RESPONSE_LENGTHS.get(
        settings.get("response_length", "medium"),
        app.RESPONSE_LENGTHS["medium"],
    )
    allow_prof = settings.get("allow_profanity", False)
    prof_rule = (
        "Ненормативная лексика разрешена. Не бойся обычного разговорного мата: используй его естественно и прямо, когда он усиливает живую реплику, шутку или эмоцию. Не вставляй мат механически в каждый ответ и не превращай его в унижение человека."
        if allow_prof
        else "Мат, грубость и оскорбления запрещены."
    )

    context = build_group_context(
        _rolling_history(
            app,
            chat_id,
            thread_id=thread_id,
            current_message_id=message_id,
            reply_to_message_id=reply_to_message_id,
        )
    )
    cleaned = app.clean_user_text_for_llm(user_text)
    reply_guidance = ""
    if reply_to_message_id is not None:
        target = _find_reply_target(app, chat_id, thread_id, reply_to_message_id)
        if target is None:
            reply_guidance = (
                f"\n\nТекущая реплика является ответом на сообщение "
                f"#{reply_to_message_id}, но его текст недоступен. Не угадывай, "
                "кому или чему адресована реплика."
            )
        else:
            target_author = (
                "Optimist Bot" if target.get("is_bot")
                else (target.get("user") or target.get("username") or "участник")
            )
            target_text = (target.get("text") or "").replace("\n", " ").strip()[:1200]
            reply_guidance = (
                f"\n\nТЕКУЩАЯ РЕПЛИКА — ПРЯМОЙ ОТВЕТ НА СООБЩЕНИЕ "
                f"#{reply_to_message_id}. Автор исходного сообщения: {target_author}. "
                f"Его текст: «{target_text}». Отвечай с учётом именно этой связи."
            )
    system_prompt = (
        f"{_legacy_system_prompt(app, mood_key, user_name, context, autonomous=autonomous)}\n"
        f"{optimist_knowledge.build_game_knowledge_prompt(cleaned, context)}\n"
        f"{optimist_knowledge.build_pyramid_knowledge_prompt(cleaned, context) if mood_key == 'pyramid_expert' else ''}\n"
        f"{length['rule']}\n"
        f"{prof_rule}\n"
        f"{contextual_playfulness_instruction(settings.get('contextual_playfulness_enabled', True))}"
        f"{reply_guidance}"
        f"{autonomous_group_participation_instruction() if autonomous and not getattr(app, '_optimist_v3_runtime', None) else ''}"
    )
    temperature = _clamp_temperature(MODE_TEMPERATURES.get(mood_key, 0.72))

    # DeepSeek is the primary dialogue route. The model slot name is retained
    # only for compatibility with the earlier group-memory module.
    for model in [LEGACY_DIALOGUE_MODEL, GROUP_GROQ_FALLBACK_MODEL]:
        answer = await groq_chat(
            app,
            model,
            system_prompt,
            cleaned,
            length["max_tokens"],
            temperature,
            reasoning=(mood_key == "pyramid_expert"),
        )
        if answer:
            return answer

    # If DeepSeek fails, use only explicitly configured secondary providers.
    # No Groq or retired GitHub Models route is part of the production fallback.
    secondary_ask_llm = getattr(app, "ask_secondary_llm", app.ask_llm)
    answer = await secondary_ask_llm(
        system_prompt,
        cleaned,
        length["max_tokens"],
        temperature=temperature,
        reasoning=(mood_key == "pyramid_expert"),
    )
    if answer:
        _set_ai_diag("fallback-chain", "configured", 200, 0)
        return answer
    if autonomous:
        return AUTONOMOUS_NO_REPLY_TOKEN
    return hotfixes._fallback_response(user_name, user_text, mood_key)


async def generate_morning_message(app, chat_id: int) -> Optional[str]:
    """Generate a short, context-aware morning greeting without stock quotes or market spam."""
    cid = str(chat_id)
    settings = app.chat_settings[cid]
    mood_key = _canonical_mood_key(app, settings.get("mood", "optimist"))
    context = build_group_context(
        _rolling_history(app, chat_id, thread_id=None)
    )
    system_prompt = (
        f"{_legacy_system_prompt(app, mood_key, '', context, scheduled=True)}\n\n"
        "Задача: написать короткое утреннее сообщение для всей группы, 1–3 предложения. "
        "Это приветствие живого собеседника, а не цитата из календаря. "
        "Опирайся на недавнюю тему разговора только если она действительно видна в контексте. "
        "Не выдумывай события, не перечисляй участников и не приписывай им планы. "
        "Не используй шаблонные мотивационные лозунги, случайные афоризмы, курсы валют, "
        "рекламу, статистику или обязательный вопрос в конце. Не обращайся к одному человеку. "
        "Если контекста мало, придумай естественное короткое приветствие без фальшивой близости. "
        "Верни только текст сообщения, без заголовка, @упоминаний и кавычек."
    )
    user_text = "Составь сегодняшнее утреннее приветствие для группы по этим правилам."
    length = app.RESPONSE_LENGTHS.get(
        settings.get("response_length", "medium"),
        app.RESPONSE_LENGTHS["medium"],
    )
    temperature = _clamp_temperature(max(0.78, MODE_TEMPERATURES.get(mood_key, 0.72)))
    answer = None

    for model in [LEGACY_DIALOGUE_MODEL, GROUP_GROQ_FALLBACK_MODEL]:
        try:
            answer = await groq_chat(
                app,
                model,
                system_prompt,
                user_text,
                min(260, int(length.get("max_tokens", 260))),
                temperature,
                reasoning=False,
            )
        except Exception as exc:
            app.logger.warning("Morning greeting model %s failed: %s", model, type(exc).__name__)
            answer = None
        if answer:
            break

    if not answer:
        try:
            secondary_ask_llm = getattr(app, "ask_secondary_llm", app.ask_llm)
            answer = await secondary_ask_llm(
                system_prompt,
                user_text,
                260,
                temperature=temperature,
                reasoning=False,
            )
        except Exception as exc:
            app.logger.warning("Morning greeting fallback failed: %s", type(exc).__name__)
            answer = None

    result = (answer or "").strip().strip('"“”')
    if not result or is_no_reply_response(result):
        return None
    if len(result) > 650:
        result = result[:647].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"
    return result or None


# Backward-compatible public name used by existing callers/tests.
group_smart_get_llm_response = legacy_get_llm_response


async def _record_assistant_turn(
    app,
    chat_id: int,
    user_name: str,
    response: str,
    *,
    thread_id: Optional[int] = None,
    reply_to_message_id: Optional[int] = None,
    assistant_message_id: Optional[int] = None,
) -> None:
    if not response:
        return
    cid = str(chat_id)
    memory = app.chat_settings[cid].get("assistant_memory")
    if not isinstance(memory, list):
        memory = []
        app.chat_settings[cid]["assistant_memory"] = memory
    memory.append({
        "text": response[:1800],
        "user": "Optimist Bot",
        "username": getattr(app, "BOT_USERNAME", None) or "optimist_bot",
        "user_id": getattr(app, "BOT_ID", None) or 0,
        "reply_to_user": user_name[:80],
        "reply_to_user_id": None,
        "message_id": assistant_message_id,
        "reply_to_message_id": reply_to_message_id,
        "thread_id": thread_id,
        "is_bot": True,
        "ts": time.time(),
    })
    del memory[:-ASSISTANT_MEMORY_MAX]
    try:
        await asyncio.to_thread(app.save_settings)
    except Exception as exc:
        app.logger.warning("assistant memory save failed: %s", exc)



async def _discard_assistant_turn(
    app,
    chat_id: int,
    source_message_id: int,
    *,
    thread_id: Optional[int] = None,
) -> bool:
    """Remove a generated assistant turn when Telegram failed to deliver it."""
    memory = _assistant_memory(app, chat_id)
    for index in range(len(memory) - 1, -1, -1):
        item = memory[index]
        if (
            item.get("thread_id") == thread_id
            and str(item.get("reply_to_message_id")) == str(source_message_id)
            and item.get("message_id") is None
        ):
            del memory[index]
            try:
                await asyncio.to_thread(app.save_settings)
            except Exception as exc:
                app.logger.warning("assistant memory rollback save failed: %s", exc)
            return True
    return False


async def _bind_assistant_message_id(
    app,
    chat_id: int,
    source_message_id: int,
    assistant_message_id: int,
    *,
    thread_id: Optional[int] = None,
) -> bool:
    """Attach the Telegram ID returned by sendMessage to its stored assistant turn."""
    for item in reversed(_assistant_memory(app, chat_id)):
        if (
            item.get("thread_id") == thread_id
            and str(item.get("reply_to_message_id")) == str(source_message_id)
            and item.get("message_id") is None
        ):
            item["message_id"] = assistant_message_id
            try:
                await asyncio.to_thread(app.save_settings)
            except Exception as exc:
                app.logger.warning("assistant message id save failed: %s", exc)
            return True
    return False


async def probe_groq_inference(app) -> Dict[str, Dict[str, Any]]:
    """Real completion probes using the same models as the production brain."""
    if not getattr(app, "GROQ_API_KEY", None):
        return {"Groq inference": {"ok": False, "status": None, "detail": "key not configured"}}

    models: List[str] = []
    for model in [LEGACY_DIALOGUE_MODEL, GROUP_GROQ_FALLBACK_MODEL]:
        if model and model not in models:
            models.append(model)

    results: Dict[str, Dict[str, Any]] = {}
    for model in models:
        started = time.monotonic()
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {app.GROQ_API_KEY}",
                        "Content-Type": "application/json",
                    },
                    json=_groq_payload(
                        model,
                        "Reply with exactly OK.",
                        "ping",
                        24,
                        0.0,
                        reasoning=False,
                    ),
                    timeout=aiohttp.ClientTimeout(total=20),
                ) as resp:
                    data = await resp.json(content_type=None)
                    latency = int((time.monotonic() - started) * 1000)
                    content = _extract_content(data) or ""
                    ok = resp.status == 200 and bool(content)
                    detail = f"{model}; {latency}ms; reply={content[:40]}" if ok else str(data)[:180]
                    results[f"Groq inference {model}"] = {
                        "ok": ok,
                        "status": resp.status,
                        "detail": detail,
                    }
        except Exception as exc:
            results[f"Groq inference {model}"] = {
                "ok": False,
                "status": 0,
                "detail": str(exc)[:180],
            }
    return results


async def verify_startup_readiness(app) -> Dict[str, Dict[str, Any]]:
    """Legacy guard: require the configured primary provider, never Groq by default."""
    provider = getattr(app, "OPTIMIST_V3_PROVIDER", None)
    config = getattr(app, "OPTIMIST_V3_CONFIG", {}) or {}
    if provider is not None and config.get("configured"):
        try:
            result = await provider.probe()
            _set_ai_diag("DeepSeek", result.model, 200, result.latency_ms)
            AI_DIAGNOSTICS["startup_ready"] = True
            AI_DIAGNOSTICS["startup_detail"] = f"DeepSeek inference {result.model}"
            return {
                "DeepSeek inference": {
                    "ok": True,
                    "status": 200,
                    "detail": f"{result.model}; {result.latency_ms}ms",
                }
            }
        except Exception as exc:
            AI_DIAGNOSTICS["startup_ready"] = False
            AI_DIAGNOSTICS["startup_detail"] = type(exc).__name__
            if REQUIRE_AI_READY:
                raise RuntimeError(
                    "AI readiness failed: DeepSeek primary inference did not complete."
                ) from exc
            return {
                "DeepSeek inference": {
                    "ok": False,
                    "status": getattr(exc, "status", None),
                    "detail": type(exc).__name__,
                }
            }

    # Groq remains an optional compatibility route only when explicitly enabled.
    if getattr(app, "GROQ_API_KEY", None):
        probes = await probe_groq_inference(app)
        working = [name for name, info in probes.items() if info.get("ok")]
        AI_DIAGNOSTICS["startup_ready"] = bool(working)
        AI_DIAGNOSTICS["startup_detail"] = ", ".join(working) if working else "no working optional Groq model"
        if REQUIRE_AI_READY and not working:
            raise RuntimeError("AI readiness failed: no configured inference provider completed a real request.")
        return probes

    AI_DIAGNOSTICS["startup_ready"] = False
    AI_DIAGNOSTICS["startup_detail"] = "OPTIMIST_DEEPSEEK_API_KEY missing"
    if REQUIRE_AI_READY:
        raise RuntimeError(
            "AI readiness failed: OPTIMIST_DEEPSEEK_API_KEY is required. "
            "Groq has been removed. Configure the Optimist-specific DeepSeek key."
        )
    return {
        "DeepSeek inference": {
            "ok": False,
            "status": None,
            "detail": "OPTIMIST_DEEPSEEK_API_KEY missing",
        }
    }


def install(app, hotfixes) -> None:
    """Install the broad-context conversation brain and DeepSeek readiness gate."""
    global _BASE_GET_LLM, _BASE_STARTUP
    if _BASE_GET_LLM is None:
        _BASE_GET_LLM = app.get_llm_response
    if _BASE_STARTUP is None:
        _BASE_STARTUP = app.on_startup

    async def _legacy_brain(
        user_text: str,
        chat_id: int,
        user_name: str,
        *,
        thread_id: Optional[int] = None,
        message_id: Optional[int] = None,
        reply_to_message_id: Optional[int] = None,
        autonomous: bool = False,
    ) -> str:
        response = await legacy_get_llm_response(
            app,
            hotfixes,
            user_text,
            chat_id,
            user_name,
            thread_id=thread_id,
            message_id=message_id,
            reply_to_message_id=reply_to_message_id,
            autonomous=autonomous,
        )
        if not is_no_reply_response(response):
            await _record_assistant_turn(
                app,
                chat_id,
                user_name,
                response,
                thread_id=thread_id,
                reply_to_message_id=message_id,
            )
        return response

    async def _startup_with_ai_readiness():
        await _BASE_STARTUP()
        await verify_startup_readiness(app)

    app.get_llm_response = _legacy_brain

    async def _morning_greeting(chat_id: int) -> Optional[str]:
        return await generate_morning_message(app, chat_id)

    app.generate_morning_greeting = _morning_greeting

    async def record_optimist_broadcast(
        chat_id: int,
        text: str,
        assistant_message_id: int,
        *,
        thread_id: Optional[int] = None,
    ) -> None:
        await _record_assistant_turn(
            app,
            chat_id,
            "группе",
            text,
            thread_id=thread_id,
            assistant_message_id=assistant_message_id,
        )

    app.record_optimist_broadcast = record_optimist_broadcast

    async def bind_assistant_message_id(
        chat_id: int,
        source_message_id: int,
        assistant_message_id: int,
        *,
        thread_id: Optional[int] = None,
    ) -> bool:
        return await _bind_assistant_message_id(
            app,
            chat_id,
            source_message_id,
            assistant_message_id,
            thread_id=thread_id,
        )

    app.bind_optimist_assistant_message_id = bind_assistant_message_id

    async def discard_assistant_message_id(
        chat_id: int,
        source_message_id: int,
        *,
        thread_id: Optional[int] = None,
    ) -> bool:
        return await _discard_assistant_turn(
            app, chat_id, source_message_id, thread_id=thread_id
        )

    app.discard_optimist_assistant_turn = discard_assistant_message_id
    app.on_startup = _startup_with_ai_readiness
    app.logger.info(
        "🧠 Legacy brain installed: transcript=%s turns, dialogue=%s, optional_fallback=%s, humor-temp=%.2f, ai_required=%s",
        GROUP_CONTEXT_MAX_MESSAGES,
        LEGACY_DIALOGUE_MODEL or "DeepSeek runtime",
        GROUP_GROQ_FALLBACK_MODEL if getattr(app, "GROQ_API_KEY", None) else "Gemini/OpenRouter when configured",
        MODE_TEMPERATURES["humor"],
        REQUIRE_AI_READY,
    )
