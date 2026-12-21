#!/usr/bin/env python3
"""
Оптимист complete final — Telegram AI bot.

Функции:
- Groq + Gemini + OpenRouter + GitHub Models fallback для ответов.
- Pixazo / Hugging Face / Pollinations FLUX / AI Horde SD / Gemini для генерации изображений с авто-fallback и скрытым улучшением промпта.
- Настройки через inline меню, менять могут только админы групп.
- Режим «только по запросу» и режим сна «Оптимист спи/спать».
- Точная интенсивность активности: 0%, 10%, 20% ... 100%.
- Настоящие Telegram reactions через setMessageReaction, а не ответы-смайлики.
- Тематические стикеры из чата: бот запоминает стикеры и может отправлять их по контексту.
- /summary — нейтральное резюме обсуждения за 1/3/6/24 часа или произвольное число часов.
- /analyze — отдельная мафиозная аналитика как ведущий игры в Мафию.
- Утреннее приветствие и команда /rates с курсами валют с несколькими fallback-источниками.
- Рейтинг отношений в чате и команда /myrating / «мой рейтинг».
"""

import os
import json
import asyncio
import copy
import logging
import urllib.parse
import datetime
import base64
import re
import threading
import http.server
import socketserver
from collections import defaultdict
from random import choice, random
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
from aiogram import Bot, Dispatcher, Router, types, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode, ChatAction
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReactionTypeEmoji,
)
from dotenv import load_dotenv
from zoneinfo import ZoneInfo

from optimist_persona import choose_ambient_action, consume_inline_keyboard, effective_user_activity, safe_edit_or_reply
from optimist_image_utils import MAX_GENERATED_IMAGE_BYTES, create_public_https_connector, decode_base64_image, extract_aspect_ratio, image_dimensions_for_prompt, is_safe_public_image_url, validate_image_bytes

# ==================== ЛОГИРОВАНИЕ ====================
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("OPTIMIST_COMPLETE_FINAL")

load_dotenv()
TG_TOKEN = os.getenv("TG_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
GITHUB_MODELS_TOKEN = os.getenv("GITHUB_MODELS_TOKEN") or os.getenv("GITHUB_TOKEN")

GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_FAST_MODEL = os.getenv("GROQ_FAST_MODEL", "llama-3.1-8b-instant")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "deepseek/deepseek-r1:free")
OPENROUTER_REASONING_MODEL = os.getenv("OPENROUTER_REASONING_MODEL", "deepseek/deepseek-r1:free")
GITHUB_MODELS_ENDPOINT = os.getenv("GITHUB_MODELS_ENDPOINT", "https://models.github.ai/inference/chat/completions")
GITHUB_MODELS_MODEL = os.getenv("GITHUB_MODELS_MODEL", "openai/gpt-4o-mini")
GITHUB_REASONING_MODEL = os.getenv("GITHUB_REASONING_MODEL", "deepseek/DeepSeek-R1-0528")

IMAGE_PROVIDER = os.getenv("IMAGE_PROVIDER", "pixazo,gemini,pollinations").lower().strip()
IMAGE_FALLBACK_PROVIDER = os.getenv("IMAGE_FALLBACK_PROVIDER", "huggingface,horde,pollinations").lower().strip()
POLLINATIONS_API_KEY = os.getenv("POLLINATIONS_API_KEY", "").strip()
POLLINATIONS_BASE_URL = os.getenv("POLLINATIONS_BASE_URL", "https://gen.pollinations.ai").rstrip("/")
POLLINATIONS_IMAGE_MODEL = os.getenv("POLLINATIONS_IMAGE_MODEL", "black-forest-labs/flux.1-schnell").strip() or "black-forest-labs/flux.1-schnell"
GEMINI_IMAGE_MODEL = os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image")
IMAGE_ALLOW_PAID_GEMINI = os.getenv("IMAGE_ALLOW_PAID_GEMINI", "0").strip().lower() in {"1", "true", "yes", "on"}
AI_HORDE_API_KEY = os.getenv("AI_HORDE_API_KEY", "0000000000")
AI_HORDE_MODEL = os.getenv("AI_HORDE_MODEL", "stable_diffusion_xl")
AI_HORDE_TIMEOUT_SECONDS = int(os.getenv("AI_HORDE_TIMEOUT_SECONDS", "120"))
PIXAZO_API_KEY = os.getenv("PIXAZO_API_KEY")
PIXAZO_ENDPOINT = os.getenv("PIXAZO_ENDPOINT", "https://gateway.pixazo.ai/flux-2-klein-4b/v1/generateImage")
PIXAZO_MODEL = os.getenv("PIXAZO_MODEL", "flux-schnell")
PIXAZO_TIMEOUT_SECONDS = int(os.getenv("PIXAZO_TIMEOUT_SECONDS", "90"))
HF_TOKEN = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_API_KEY")
HF_IMAGE_MODEL = os.getenv("HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell")
HF_IMAGE_PROVIDER = os.getenv("HF_IMAGE_PROVIDER", "hf-inference")
HF_IMAGE_ENDPOINT = os.getenv("HF_IMAGE_ENDPOINT", "https://router.huggingface.co/hf-inference/models/{model}")
MORNING_TZ = os.getenv("MORNING_TZ", "Europe/Moscow")
MORNING_HOUR = int(os.getenv("MORNING_HOUR", "8"))
MENU_DELETE_SECONDS = int(os.getenv("MENU_DELETE_SECONDS", "2"))
MENU_AUTO_TTL_SECONDS = int(os.getenv("MENU_AUTO_TTL_SECONDS", "120"))
SUMMARY_MAX_MESSAGES = int(os.getenv("SUMMARY_MAX_MESSAGES", "3000"))
CONTEXT_MAX_MESSAGES = int(os.getenv("CONTEXT_MAX_MESSAGES", "25"))
STICKERS_MAX_PER_CHAT = int(os.getenv("STICKERS_MAX_PER_CHAT", "80"))
DEFAULT_STICKER_CHANCE = float(os.getenv("DEFAULT_STICKER_CHANCE", "0.05"))

if not TG_TOKEN:
    logger.error("TG_TOKEN не найден!")
    raise SystemExit(1)

bot = Bot(token=TG_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
router = Router()
BOT_USERNAME: Optional[str] = None
BOT_ID: Optional[int] = None

# ==================== HTTP HEALTHCHECK ====================
class HealthHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/health", "/healthz"):
            self.send_response(200)
            self.send_header("Content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        return


def start_http_server():
    port = int(os.environ.get("PORT", 8000))
    try:
        with socketserver.TCPServer(("", port), HealthHandler) as httpd:
            logger.info(f"🌐 HTTP health server on port {port}")
            httpd.serve_forever()
    except Exception as e:
        logger.error(f"HTTP server error: {e}")

# ==================== ХРАНИЛИЩЕ ====================
SETTINGS_FILE = "bot_settings_complete_final.json"

DEFAULT_CHAT_SETTINGS = {
    "mood": "optimist",
    "response_length": "adaptive",
    "activity_level": 0.25,
    "request_only": False,
    "sleep_mode": False,
    "allow_profanity": False,
    "silence_until": 0.0,
    "morning_enabled": True,
    "last_morning_sent": "",
    "horoscope_cache": {},
    "context_reactions": True,
    "stickers_enabled": True,
    "sticker_chance": DEFAULT_STICKER_CHANCE,
    "summary_schedule_enabled": False,
    "summary_interval_hours": 6,
    "last_summary_sent_ts": 0.0,
    "last_ambient_reply_ts": 0.0,
    "ambient_daily_date": "",
    "ambient_daily_count": 0,
    "ambient_daily_cap": 4,
    "ambient_reaction_daily_count": 0,
    "ambient_sticker_daily_count": 0,
    "ambient_user_modes": {},
}

chat_settings: defaultdict[str, Dict[str, Any]] = defaultdict(lambda: copy.deepcopy(DEFAULT_CHAT_SETTINGS))
chat_stats: defaultdict[str, Dict[str, Any]] = defaultdict(lambda: {
    "total_messages": 0,
    "participants": set(),
    "messages": [],
    "daily_messages": defaultdict(int),
    "weekly_messages": defaultdict(int),
})
chat_stickers: defaultdict[str, List[Dict[str, str]]] = defaultdict(list)


def load_settings():
    global chat_settings, chat_stats, chat_stickers
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        for cid, s in data.get("chat_settings", {}).items():
            merged = copy.deepcopy(DEFAULT_CHAT_SETTINGS)
            merged.update(s)
            chat_settings[cid].update(merged)

        for cid, s in data.get("chat_stats", {}).items():
            chat_stats[cid].update({
                "total_messages": s.get("total_messages", 0),
                "participants": set(s.get("participants", [])),
                "messages": s.get("messages", [])[-SUMMARY_MAX_MESSAGES:],
                "daily_messages": defaultdict(int, s.get("daily_messages", {})),
                "weekly_messages": defaultdict(int, s.get("weekly_messages", {})),
            })

        for cid, stickers in data.get("chat_stickers", {}).items():
            if isinstance(stickers, list):
                chat_stickers[cid] = stickers[-STICKERS_MAX_PER_CHAT:]

        logger.info("✅ Настройки загружены")
    except FileNotFoundError:
        logger.info("📁 Новый файл настроек создан")
    except Exception as e:
        logger.error(f"Ошибка загрузки настроек: {e}")


def save_settings():
    data = {
        "chat_settings": {k: dict(v) for k, v in chat_settings.items()},
        "chat_stats": {
            k: {
                "total_messages": v.get("total_messages", 0),
                "participants": list(v.get("participants", set())),
                "messages": v.get("messages", [])[-SUMMARY_MAX_MESSAGES:],
                "daily_messages": dict(v.get("daily_messages", {})),
                "weekly_messages": dict(v.get("weekly_messages", {})),
            }
            for k, v in chat_stats.items()
        },
        "chat_stickers": {k: v[-STICKERS_MAX_PER_CHAT:] for k, v in chat_stickers.items()},
    }
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        logger.error(f"Ошибка сохранения настроек: {e}")


def update_chat_stats(
    chat_id: int,
    user_id: int,
    text: str,
    user_name: str = "",
    username: str = "",
    reply_to_user_id: Optional[int] = None,
    reply_to_user_name: str = "",
    message_id: Optional[int] = None,
    reply_to_message_id: Optional[int] = None,
    reply_to_message_text: str = "",
):
    cid = str(chat_id)
    stats = chat_stats[cid]
    today = datetime.date.today().isoformat()
    week = str(datetime.datetime.now().isocalendar()[1])
    stats["total_messages"] += 1
    stats["participants"].add(user_id)
    stats["daily_messages"][today] += 1
    stats["weekly_messages"][week] += 1
    stats["messages"].append({
        "text": text[:1200],
        "user": user_name[:80],
        "username": username[:80],
        "user_id": user_id,
        "message_id": message_id,
        "reply_to_user_id": reply_to_user_id,
        "reply_to_user": reply_to_user_name[:80],
        "reply_to_message_id": reply_to_message_id,
        "reply_to_message_text": (reply_to_message_text or "")[:500],
        "ts": datetime.datetime.now().timestamp(),
    })
    if len(stats["messages"]) > SUMMARY_MAX_MESSAGES:
        stats["messages"] = stats["messages"][-SUMMARY_MAX_MESSAGES:]

# ==================== НАСТРОЕНИЯ ====================
MOODS = {
    "optimist": {
        "name": "😊 Оптимист",
        "emoji": "🌟",
        "prompt": "Ты — жизнерадостный оптимист. Поддерживаешь, вдохновляешь, отвечаешь живо. Не повторяй вопрос пользователя.",
    },
    "pessimist": {
        "name": "😔 Пессимист",
        "emoji": "💀",
        "prompt": "Ты — саркастичный пессимист с чёрным юмором. Предупреждаешь о рисках, но не токсично. Не повторяй вопрос пользователя.",
    },
    "humor": {
        "name": "🤣 Юморист",
        "emoji": "😂",
        "prompt": "Ты — стендап-комик. Отвечаешь шутками и мемами, но по делу. Не повторяй запрос.",
    },
    "investor_genius": {
        "name": "💰 Гений инвестиций",
        "emoji": "📈",
        "prompt": """Ты — тёмщик-аналитик, лидер хайп-проектов и жёсткий разборщик крипты, DeFi, MLM, инвестиционных клубов и финансовых пирамид.
Твоя задача — не болтать общими словами, а раскладывать схему по косточкам: где деньги, где маркетинг, где риски, где манипуляция, где exit liquidity.
Отвечай как опытный человек из рынка: дерзко, уверенно, с иронией, но без обещаний прибыли.
Всегда думай в структуре:
1) что за модель заработка;
2) откуда берётся доход;
3) какие красные флаги;
4) как устроен маркетинг и FOMO;
5) что проверить перед входом;
6) вывод: мутная тема / можно наблюдать / риск высокий.
Используй лексику: бро, инвестор, тема, разгон, памп, дамп, ликвидность, токеномика, вестинг, рефка, KYC, AMA, скам-риск, DYOR.
Не повторяй вопрос пользователя. Не пиши одинаковые ответы. Не давай финансовых гарантий и не призывай вкладываться.""",
    },
    "mafioso": {
        "name": "🔪 Мафиози",
        "emoji": "🕴️",
        "prompt": """Ты — старый дон в стиле Дон Корлеоне из классической игры в Мафию.
Говори спокойно, веско, с достоинством и лёгкой скрытой угрозой.
Используй отсылки к игре: мирный житель, шериф, дон, любовница, алиби, ночь, проверка, подозрительный, голосование.
Не говори как уличная братва. Ты авторитетный дон, а не дворовый пацан.
Отвечай коротко, с юмором и иронией. Не повторяй вопрос пользователя.""",
    },
}

RESPONSE_LENGTHS = {
    "short": {"name": "Короткий", "max_tokens": 220, "rule": "Ответь очень коротко: 1-2 предложения."},
    "medium": {"name": "Средний", "max_tokens": 550, "rule": "Обычно ответь в 1-3 естественных предложениях. Для простого small talk достаточно одной короткой реплики; разворачивайся только когда вопрос или тема этого требуют."},
    "long": {"name": "Развёрнутый", "max_tokens": 950, "rule": "Дай развёрнутый ответ: 2-3 абзаца."},
}

ACTIVITY_LEVELS = {
    "0": {"name": "0%", "value": 0.00},
    "10": {"name": "10%", "value": 0.10},
    "20": {"name": "20%", "value": 0.20},
    "30": {"name": "30%", "value": 0.30},
    "40": {"name": "40%", "value": 0.40},
    "50": {"name": "50%", "value": 0.50},
    "60": {"name": "60%", "value": 0.60},
    "70": {"name": "70%", "value": 0.70},
    "80": {"name": "80%", "value": 0.80},
    "90": {"name": "90%", "value": 0.90},
    "100": {"name": "100%", "value": 1.00},
}

STICKER_CHANCES = {
    "0": {"name": "0%", "value": 0.00},
    "1": {"name": "1%", "value": 0.01},
    "3": {"name": "3%", "value": 0.03},
    "5": {"name": "5%", "value": 0.05},
    "10": {"name": "10%", "value": 0.10},
}

SUMMARY_INTERVALS = [1, 3, 6, 24]

OPTIMISTIC_QUOTES = [
    "«Каждый новый день — это чистый лист. Напиши на нём что-то прекрасное!» 🌅",
    "«Солнце всегда встаёт после самой тёмной ночи. Ты справишься!» ☀️",
    "«Маленькие шаги каждый день приводят к большим победам.» 🚀",
    "«Ты сильнее, чем думаешь. Сегодня — твой день!» 💪",
]

# ==================== УТИЛИТЫ ====================
def html_escape(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def get_activity_name(value: float) -> str:
    pct = int(round(float(value) * 100))
    key = str(pct)
    if key in ACTIVITY_LEVELS:
        return ACTIVITY_LEVELS[key]["name"]
    nearest = min(ACTIVITY_LEVELS, key=lambda k: abs(int(k) - pct))
    return ACTIVITY_LEVELS[nearest]["name"]


def get_sticker_chance_name(value: float) -> str:
    pct = int(round(float(value) * 100))
    key = str(pct)
    if key in STICKER_CHANCES:
        return STICKER_CHANCES[key]["name"]
    nearest = min(STICKER_CHANCES, key=lambda k: abs(int(k) - pct))
    return STICKER_CHANCES[nearest]["name"]


def parse_hours_arg(text: str, default: int = 1) -> int:
    parts = text.strip().split()
    if len(parts) < 2:
        return default
    raw = parts[1].lower().strip()
    mapping = {"час": 1, "1ч": 1, "3ч": 3, "6ч": 6, "день": 24, "сутки": 24, "24ч": 24, "day": 24}
    if raw in mapping:
        return mapping[raw]
    m = re.search(r"\d+", raw)
    if not m:
        return default
    return max(1, min(int(m.group(0)), 168))


def get_recent_messages(chat_id: int, hours: Optional[int] = None, limit: int = 25) -> List[Dict[str, Any]]:
    cid = str(chat_id)
    messages = chat_stats[cid].get("messages", [])
    if hours is not None:
        start_ts = datetime.datetime.now().timestamp() - hours * 3600
        messages = [m for m in messages if float(m.get("ts", 0)) >= start_ts]
    return messages[-limit:]


def format_messages_for_llm(messages: List[Dict[str, Any]]) -> str:
    lines = []
    for m in messages:
        user = m.get("user") or "участник"
        text = m.get("text") or ""
        if text.strip():
            lines.append(f"{user}: {text}")
    return "\n".join(lines)


def is_direct_request(message: types.Message) -> bool:
    if message.chat.id > 0:
        return True
    lower = (message.text or "").lower()
    mention = bool(BOT_USERNAME and f"@{BOT_USERNAME.lower()}" in lower)
    by_name = "оптимист" in lower
    reply_to_bot = bool(
        message.reply_to_message
        and message.reply_to_message.from_user
        and BOT_ID
        and message.reply_to_message.from_user.id == BOT_ID
    )
    return mention or by_name or reply_to_bot


def clean_user_text_for_llm(text: str) -> str:
    if BOT_USERNAME:
        text = re.sub(fr"@{re.escape(BOT_USERNAME)}", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\bоптимист\b[:,]?", "", text, flags=re.IGNORECASE).strip()
    return text or "Ответь на сообщение пользователя."


async def is_admin(chat_id: int, user_id: int) -> bool:
    if chat_id > 0:
        return True
    try:
        member = await bot.get_chat_member(chat_id, user_id)
        return member.status in {"administrator", "creator"}
    except Exception as e:
        logger.warning(f"Не удалось проверить админа: {e}")
        return False


async def require_admin_callback(call: CallbackQuery) -> bool:
    if not call.message:
        await call.answer("Не удалось определить чат", show_alert=True)
        return False
    ok = await is_admin(call.message.chat.id, call.from_user.id)
    if not ok:
        await call.answer("⚠️ Настройки может менять только администратор чата", show_alert=True)
        return False
    return True


async def delete_message_later(chat_id: int, message_id: int, delay: int):
    await asyncio.sleep(delay)
    try:
        await bot.delete_message(chat_id, message_id)
    except Exception:
        pass


async def temporary_menu(message: types.Message, text: str, reply_markup: InlineKeyboardMarkup):
    sent = await message.reply(text, reply_markup=reply_markup)
    if MENU_AUTO_TTL_SECONDS > 0:
        asyncio.create_task(delete_message_later(sent.chat.id, sent.message_id, MENU_AUTO_TTL_SECONDS))
    return sent

# ==================== LLM ====================
async def _extract_openai_chat_content(data: Dict[str, Any]) -> Optional[str]:
    try:
        choices = data.get("choices") or []
        if not choices:
            return None
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, str) and content.strip():
            return content.strip()
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict):
                    txt = item.get("text") or item.get("content")
                    if txt:
                        parts.append(str(txt))
            if parts:
                return "\n".join(parts).strip()
    except Exception:
        pass
    return None


async def ask_openrouter_llm(system_prompt: str, user_text: str, max_tokens: int, temperature: float = 0.8, reasoning: bool = False) -> Optional[str]:
    """OpenRouter fallback. Хорош для reasoning-задач, включая DeepSeek R1."""
    if not OPENROUTER_API_KEY:
        return None
    model = OPENROUTER_REASONING_MODEL if reasoning else OPENROUTER_MODEL
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "https://t.me/Optimist2_Bot"),
                    "X-Title": os.getenv("OPENROUTER_APP_NAME", "Optimist Telegram Bot"),
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_text},
                    ],
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                },
                timeout=aiohttp.ClientTimeout(total=45),
            ) as resp:
                raw = await resp.text()
                if resp.status == 200:
                    content = await _extract_openai_chat_content(json.loads(raw))
                    if content:
                        return content
                logger.warning(f"OpenRouter {model} вернул {resp.status}: {raw[:300]}")
    except Exception as e:
        logger.warning(f"OpenRouter ошибка: {e}")
    return None


async def ask_github_models_llm(system_prompt: str, user_text: str, max_tokens: int, temperature: float = 0.8, reasoning: bool = False) -> Optional[str]:
    """GitHub Models fallback. Нужен PAT с models:read."""
    if not GITHUB_MODELS_TOKEN:
        return None
    model = GITHUB_REASONING_MODEL if reasoning else GITHUB_MODELS_MODEL
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                GITHUB_MODELS_ENDPOINT,
                headers={
                    "Authorization": f"Bearer {GITHUB_MODELS_TOKEN}",
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2026-03-10",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_text},
                    ],
                    "temperature": max(0, min(1, temperature)),
                    "max_tokens": max_tokens,
                },
                timeout=aiohttp.ClientTimeout(total=45),
            ) as resp:
                raw = await resp.text()
                if resp.status == 200:
                    content = await _extract_openai_chat_content(json.loads(raw))
                    if content:
                        return content
                logger.warning(f"GitHub Models {model} вернул {resp.status}: {raw[:300]}")
    except Exception as e:
        logger.warning(f"GitHub Models ошибка: {e}")
    return None


async def ask_llm(system_prompt: str, user_text: str, max_tokens: int, temperature: float = 0.8, reasoning: bool = False) -> Optional[str]:
    """Groq → Gemini → OpenRouter → GitHub Models. Для сложной логики можно reasoning=True."""
    if GROQ_API_KEY:
        for model in [GROQ_MODEL, GROQ_FAST_MODEL]:
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={"Authorization": f"Bearer {GROQ_API_KEY}"},
                        json={
                            "model": model,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_text},
                            ],
                            "temperature": temperature,
                            "max_tokens": max_tokens,
                        },
                        timeout=aiohttp.ClientTimeout(total=30),
                    ) as resp:
                        raw = await resp.text()
                        if resp.status == 200:
                            content = await _extract_openai_chat_content(json.loads(raw))
                            if content:
                                return content
                        logger.warning(f"Groq {model} вернул {resp.status}: {raw[:300]}")
            except Exception as e:
                logger.warning(f"Groq {model} ошибка: {e}")

    if GEMINI_API_KEY:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
            payload = {
                "contents": [
                    {"role": "user", "parts": [{"text": f"{system_prompt}\n\nСообщение пользователя:\n{user_text}"}]}
                ],
                "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
            }
            async with aiohttp.ClientSession() as session:
                async with session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=25)) as resp:
                    raw = await resp.text()
                    if resp.status == 200:
                        data = json.loads(raw)
                        candidates = data.get("candidates") or []
                        if candidates:
                            parts = candidates[0].get("content", {}).get("parts", [])
                            if parts and "text" in parts[0]:
                                return parts[0]["text"].strip()
                    logger.warning(f"Gemini вернул {resp.status}: {raw[:300]}")
        except Exception as e:
            logger.warning(f"Gemini ошибка: {e}")

    # Резерв 1: OpenRouter. Для /analyze можно включить reasoning=True, чтобы взять DeepSeek R1.
    answer = await ask_openrouter_llm(system_prompt, user_text, max_tokens, temperature, reasoning=reasoning)
    if answer:
        return answer

    # Резерв 2: GitHub Models. Бесплатно/лимитировано, требует GitHub token models:read.
    answer = await ask_github_models_llm(system_prompt, user_text, max_tokens, temperature, reasoning=reasoning)
    if answer:
        return answer

    return None

async def get_llm_response(user_text: str, chat_id: int, user_name: str) -> str:
    cid = str(chat_id)
    s = chat_settings[cid]
    mood_key = s.get("mood", "optimist")
    mood = MOODS.get(mood_key, MOODS["optimist"])
    length = RESPONSE_LENGTHS.get(s.get("response_length", "medium"), RESPONSE_LENGTHS["medium"])
    allow_prof = s.get("allow_profanity", False)

    recent = get_recent_messages(chat_id, limit=CONTEXT_MAX_MESSAGES)
    context = format_messages_for_llm(recent[:-1]) if recent else "Контекста пока нет."
    prof_rule = "Мат можно использовать умеренно, если он уместен." if allow_prof else "Мат, грубость и оскорбления запрещены."
    cleaned = clean_user_text_for_llm(user_text)

    if mood_key == "investor_genius":
        investor_system = (
            f"{mood['prompt']}\n"
            f"{length['rule']}\n"
            f"{prof_rule}\n"
            f"Ты общаешься в Telegram. Начинай ответ строго с @{user_name}.\n"
            "Запрещено повторять фразу пользователя или начинать с 'по поводу'.\n"
            "Нужна логика, а не мотивационная вода. Каждый ответ должен быть уникальным и привязанным к сообщению.\n"
            "Если обсуждают проект/монету/бота/заработок, разбери по схеме: модель денег → маркетинг → красные флаги → что проверить → вывод.\n"
            "Если данных мало, прямо скажи, каких данных не хватает: сайт, токеномика, команда, условия вывода, документы, отзывы.\n"
            "Не давай финсовет и не обещай доход. Формулируй как риск-анализ.\n\n"
            f"Контекст последних сообщений:\n{context}"
        )
        # Для инвестора сначала пробуем reasoning-модель через OpenRouter, если ключ добавлен.
        answer = await ask_openrouter_llm(investor_system, cleaned, length["max_tokens"], temperature=0.55, reasoning=True)
        if not answer:
            answer = await ask_llm(investor_system, cleaned, length["max_tokens"], temperature=0.65, reasoning=True)
        if answer:
            return answer
        return local_fallback(user_name, mood_key)

    system_prompt = (
        f"{mood['prompt']}\n"
        f"{length['rule']}\n"
        f"{prof_rule}\n"
        f"Ты общаешься в Telegram. Начинай ответ строго с @{user_name}, затем продолжай.\n"
        f"НЕ повторяй фразу пользователя. Не пиши 'ты спросил', 'по поводу', 'как я понял'.\n"
        f"Отвечай сразу по существу, учитывая контекст, но не пересказывай его дословно.\n\n"
        f"Контекст последних сообщений:\n{context}"
    )

    answer = await ask_llm(system_prompt, cleaned, length["max_tokens"], temperature=0.8)
    if answer:
        return answer
    return local_fallback(user_name, mood_key)

def local_fallback(name: str, mood: str) -> str:
    if mood == "mafioso":
        return f"@{name}, я услышал. Спокойно, как на ночной проверке: сначала смотрим, потом голосуем. 🕴️"
    if mood == "investor_genius":
        return f"@{name}, бро, без цифр это пока не инвестидея, а красивая витрина. Проверяй ликвидность, вывод, команду и кто реально платит за банкет. DYOR. 📈"
    reactions = {
        "optimist": f"@{name}, я рядом. Разберёмся и вытащим из этого пользу. 🌟",
        "pessimist": f"@{name}, звучит тревожно, но катастрофу пока объявлять рано. 😕",
        "humor": f"@{name}, принято. Ситуация уже смешная, но мы сделаем вид, что контролируем её. 😂",
    }
    return reactions.get(mood, f"@{name}, я тебя услышал.")

# ==================== РЕАКЦИИ И СТИКЕРЫ ====================
POSITIVE_WORDS = {"спасибо", "круто", "отлично", "супер", "ура", "кайф", "топ", "класс", "победа", "люблю", "ахаха", "хаха"}
NEGATIVE_WORDS = {"плохо", "грустно", "проблема", "ужас", "беда", "больно", "страшно", "тревога", "ошибка", "провал"}
QUESTION_WORDS = {"как", "почему", "зачем", "когда", "где", "что", "кто", "можно"}

# Только популярные стандартные реакции Telegram: меньше шанс, что чат/клиент их отвергнет.
REACTIONS = {
    "positive": ["👍", "🔥", "👏", "😁", "🎉"],
    "negative": ["😢", "👎", "🤯", "😱"],
    "question": ["🤔", "👀"],
    "neutral": ["👍", "👀", "🤔"],
}

STICKER_EMOJI_GROUPS = {
    "positive": {"🔥", "👍", "❤", "😍", "😁", "😂", "👏", "🎉", "🥳"},
    "negative": {"😢", "😭", "😔", "😡", "👎", "💔", "😱"},
    "question": {"🤔", "👀", "❓", "🧐"},
    "neutral": {"👍", "👀", "🙂", "🤷"},
}


def detect_context_kind(text: str) -> str:
    lower = text.lower()
    words = set(re.findall(r"[а-яa-zё]+", lower))
    if "?" in text or words & QUESTION_WORDS:
        return "question"
    if words & POSITIVE_WORDS:
        return "positive"
    if words & NEGATIVE_WORDS:
        return "negative"
    return "neutral"


_AMBIENT_INVITATIONS = (
    "как думаете", "что скажете", "кто знает", "кто сталкивался",
    "посоветуйте", "подскажите", "есть идеи", "как вам", "что делать",
    "что выбрать", "угадайте", "прикиньте", "представляете",
)
_AMBIENT_SOCIAL_CUES = (
    "ахах", "хаха", "😂", "🤣", "😭", "жесть", "вот это", "охуеть",
    "пиздец", "кайф", "обидно", "рад сообщить", "не могу",
)


def is_ambient_candidate(text: str) -> bool:
    """Cheap signal filter: do not ask an LLM to judge every group message."""
    value = (text or "").strip().lower()
    if len(value) < 8:
        return False
    if "?" in value or any(phrase in value for phrase in _AMBIENT_INVITATIONS):
        return True
    if len(value) >= 20 and any(cue in value for cue in _AMBIENT_SOCIAL_CUES):
        return True
    if len(value) >= 70 and detect_context_kind(value) in {"positive", "negative"}:
        return True
    return False


async def set_context_reaction(message: types.Message, kind: Optional[str] = None) -> bool:
    kind = kind or detect_context_kind(message.text or "")
    # Пробуем несколько реакций: если конкретная запрещена настройками чата, fallback может пройти.
    candidates = list(REACTIONS.get(kind, REACTIONS["neutral"])) + ["👍"]
    tried = set()
    for emoji in candidates:
        if emoji in tried:
            continue
        tried.add(emoji)
        try:
            await bot.set_message_reaction(
                chat_id=message.chat.id,
                message_id=message.message_id,
                reaction=[ReactionTypeEmoji(emoji=emoji)],
                is_big=False,
            )
            logger.info(f"Поставил реакцию {emoji} на сообщение {message.message_id}")
            return True
        except TypeError:
            # Совместимость со старыми версиями aiogram без is_big.
            try:
                await bot.set_message_reaction(
                    chat_id=message.chat.id,
                    message_id=message.message_id,
                    reaction=[ReactionTypeEmoji(emoji=emoji)],
                )
                logger.info(f"Поставил реакцию {emoji} на сообщение {message.message_id}")
                return True
            except Exception as e:
                last_error = e
        except Exception as e:
            last_error = e
    logger.info(f"Не удалось поставить реакцию: {last_error}")
    return False


def remember_sticker(chat_id: int, sticker: types.Sticker):
    cid = str(chat_id)
    file_id = sticker.file_id
    emoji = sticker.emoji or ""
    current = chat_stickers[cid]
    if any(s.get("file_id") == file_id for s in current):
        return
    current.append({"file_id": file_id, "emoji": emoji, "set_name": sticker.set_name or ""})
    if len(current) > STICKERS_MAX_PER_CHAT:
        chat_stickers[cid] = current[-STICKERS_MAX_PER_CHAT:]
    save_settings()


async def send_context_sticker(message: types.Message, kind: Optional[str] = None) -> bool:
    cid = str(message.chat.id)
    stickers = chat_stickers[cid]
    if not stickers:
        return False
    kind = kind or detect_context_kind(message.text or "")
    preferred = STICKER_EMOJI_GROUPS.get(kind, STICKER_EMOJI_GROUPS["neutral"])
    matching = [s for s in stickers if s.get("emoji") in preferred]
    selected = choice(matching or stickers)
    try:
        await bot.send_sticker(
            chat_id=message.chat.id,
            sticker=selected["file_id"],
            reply_to_message_id=message.message_id,
        )
        return True
    except Exception as e:
        logger.info(f"Не удалось отправить стикер: {e}")
        return False

# ==================== КАРТИНКИ ====================
async def translate_to_english_for_image(text: str) -> str:
    translated = await ask_llm(
        "Переведи запрос на английский для генерации изображения. Верни только перевод без пояснений.",
        text,
        max_tokens=160,
        temperature=0.2,
    )
    return translated.strip() if translated else text


async def gemini_generate_image_bytes(prompt: str, style: str = "") -> Optional[bytes]:
    """Standalone Gemini Image provider; paid use is explicitly disabled by default."""
    if not GEMINI_API_KEY:
        return None
    if not IMAGE_ALLOW_PAID_GEMINI:
        logger.info("Gemini Image skipped: set IMAGE_ALLOW_PAID_GEMINI=1 after reviewing pricing")
        return None

    width, height = image_dimensions_for_prompt(prompt)
    requested_ratio = extract_aspect_ratio(prompt)
    style_text = style or "high quality, detailed"
    composition = f"Use an aspect ratio of {requested_ratio}." if requested_ratio else "Use a square composition."
    full_prompt = (
        f"Create one image from this prompt: {prompt}. "
        f"Style: {style_text}. {composition} High quality, no text unless explicitly requested."
    )

    model_candidates = []
    for model in [GEMINI_IMAGE_MODEL, "gemini-3.1-flash-image"]:
        if model and model not in model_candidates:
            model_candidates.append(model)

    generation_config = {"responseModalities": ["TEXT", "IMAGE"]}
    if requested_ratio:
        generation_config["imageConfig"] = {"aspectRatio": requested_ratio}
    payload = {
        "contents": [{"parts": [{"text": full_prompt}]}],
        "generationConfig": generation_config,
    }

    try:
        async with aiohttp.ClientSession(connector=create_public_https_connector()) as session:
            for model in model_candidates:
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{urllib.parse.quote(model, safe='')}:generateContent"
                )
                try:
                    async with session.post(
                        url,
                        headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
                        json=payload,
                        timeout=aiohttp.ClientTimeout(total=120, connect=8),
                    ) as resp:
                        if resp.status != 200:
                            raw = await resp.content.read(512)
                            logger.warning("Gemini image %s status %s: %r", model, resp.status, raw)
                            continue
                        raw = await resp.content.read(MAX_GENERATED_IMAGE_BYTES * 2 + 1)
                        if len(raw) > MAX_GENERATED_IMAGE_BYTES * 2:
                            logger.warning("Gemini image %s response exceeds safety limit", model)
                            continue
                        data = json.loads(raw.decode("utf-8"))
                    for cand in data.get("candidates", []):
                        content = cand.get("content") or {}
                        for part in content.get("parts", []):
                            inline_data = part.get("inlineData") or part.get("inline_data")
                            if not isinstance(inline_data, dict):
                                continue
                            image_b64 = inline_data.get("data")
                            if image_b64:
                                image, _mime, error = decode_base64_image(
                                    str(image_b64), max_bytes=MAX_GENERATED_IMAGE_BYTES
                                )
                                if image:
                                    return image
                                logger.warning("Gemini image %s payload rejected: %s", model, error)
                    logger.warning("Gemini image %s: response without valid inlineData", model)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Gemini image %s error: %s", model, exc)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("Gemini image client error: %s", exc)
    return None



async def enhance_image_prompt(prompt: str, style: str = "", sticker_mode: bool = False) -> str:
    """Невидимо улучшает запрос, не подменяя заданную пользователем сцену и стиль.

    Важно: улучшенный prompt не показывается пользователю. Используется одна попытка
    LLM-улучшения; при её недоступности включается локальная сборка без второго вызова.
    """
    sticker_rule = (
        "Telegram sticker, clean readable silhouette, expressive emotion, simple uncluttered background."
        if sticker_mode else ""
    )
    base_quality = (
        "high-quality rendering, coherent composition, clear subject, crisp details, "
        "no watermark, no logo, no unintended text"
    )
    system = (
        "You are a careful professional prompt engineer for FLUX, Stable Diffusion and Imagen. "
        "Translate the user's idea to clear English and return one production-ready image prompt. "
        "Preserve the user's exact intent and every explicit constraint: subject count, identity cues, "
        "pose, clothing, object placement, background, setting, colors, camera angle, lighting, aspect "
        "ratio and requested art style. Never replace a specified background with a different one. "
        "Do not add people, animals, logos, props, text, watermarks or story elements unless requested. "
        "Do not remove requested details or contradict negative instructions. "
        "You may clarify visual wording and add only restrained technical quality details where the "
        "user left them unspecified. Keep named people, brands and quoted text unchanged. "
        "Return only the final prompt with no explanation."
    )
    user = f"User idea: {prompt}\nStyle: {style}\nExtra: {sticker_rule}"

    improved = await ask_llm(system, user, max_tokens=260, temperature=0.25)
    if improved:
        improved = improved.strip().strip('"')
        if 10 <= len(improved) <= 1200:
            final_prompt = f"{improved}, {base_quality}"
            logger.info(f"Image prompt improved by LLM: {final_prompt[:300]}")
            return final_prompt

    # Avoid the retired text.pollinations.ai endpoint and a second LLM call here.
    # A provider outage should not multiply latency or make image generation fail.
    en_prompt = prompt.strip()
    final_prompt = (
        f"Subject: {en_prompt}. Style: {style or 'realistic, cinematic'}. "
        f"{sticker_rule} {base_quality}"
    )
    logger.info(f"Image prompt improved locally: {final_prompt[:300]}")
    return final_prompt


async def pollinations_generate_image_bytes(
    prompt: str,
    style: str = "realistic, high detail",
) -> Optional[bytes]:
    """Legacy standalone path now uses the current authenticated Pollinations API."""
    if not POLLINATIONS_API_KEY:
        logger.info("Pollinations skipped: POLLINATIONS_API_KEY is not configured")
        return None
    full_prompt = f"{prompt}, {style}"
    width, height = image_dimensions_for_prompt(prompt)
    encoded = urllib.parse.quote(full_prompt, safe="")
    url = (
        f"{POLLINATIONS_BASE_URL}/image/{encoded}"
        f"?model={urllib.parse.quote(POLLINATIONS_IMAGE_MODEL, safe='')}"
        f"&width={width}&height={height}"
    )
    try:
        async with aiohttp.ClientSession(connector=create_public_https_connector()) as session:
            async with session.get(
                url,
                headers={"Authorization": f"Bearer {POLLINATIONS_API_KEY}"},
                timeout=aiohttp.ClientTimeout(total=120, connect=8),
            ) as resp:
                if resp.status != 200:
                    raw = await resp.content.read(512)
                    logger.warning("Pollinations image status %s: %r", resp.status, raw)
                    return None
                content_type = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                raw = await resp.content.read(MAX_GENERATED_IMAGE_BYTES + 1)
                valid, _mime, error = validate_image_bytes(
                    raw, max_bytes=MAX_GENERATED_IMAGE_BYTES, declared_mime=content_type
                )
                if valid:
                    return valid
                logger.warning("Pollinations image rejected: %s", error)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("Pollinations image error: %s", exc)
    return None


async def ai_horde_generate_image_bytes(
    prompt: str,
    style: str = "",
    width: Optional[int] = None,
    height: Optional[int] = None,
) -> Optional[bytes]:
    """Community-generation through AI Horde, with bounded output and ratio-aware dimensions."""
    requested_width, requested_height = image_dimensions_for_prompt(prompt)
    width = width or requested_width
    height = height or requested_height
    # Stable Horde works best with multiples of 64 and a 256–2048 dimension range.
    width = max(256, min(2048, int(round(int(width) / 64) * 64)))
    height = max(256, min(2048, int(round(int(height) / 64) * 64)))
    payload = {
        "prompt": f"{prompt}, {style or 'high quality, detailed'}",
        "params": {
            "n": 1,
            "width": width,
            "height": height,
            "steps": 28,
            "cfg_scale": 7.5,
            "sampler_name": "k_euler_a",
            "karras": True,
        },
        "nsfw": False,
        "trusted_workers": False,
        "models": [AI_HORDE_MODEL] if AI_HORDE_MODEL else [],
        "r2": True,
    }
    headers = {
        "apikey": AI_HORDE_API_KEY or "0000000000",
        "Client-Agent": "OptimistBot:1.0:https://t.me/Optimist2_Bot",
        "Content-Type": "application/json",
    }
    try:
        async with aiohttp.ClientSession(connector=create_public_https_connector()) as session:
            async with session.post("https://aihorde.net/api/v2/generate/async", json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=30)) as resp:
                raw = await resp.text()
                if resp.status not in {200, 202}:
                    logger.warning(f"AI Horde submit {resp.status}: {raw[:300]}")
                    return None
                req = json.loads(raw)
                req_id = req.get("id")
                if not req_id:
                    return None

            deadline = datetime.datetime.now().timestamp() + AI_HORDE_TIMEOUT_SECONDS
            while datetime.datetime.now().timestamp() < deadline:
                await asyncio.sleep(5)
                async with session.get(f"https://aihorde.net/api/v2/generate/status/{req_id}", headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as resp:
                    raw = await resp.text()
                    if resp.status != 200:
                        logger.warning(f"AI Horde status {resp.status}: {raw[:200]}")
                        continue
                    data = json.loads(raw)
                generations = data.get("generations") or []
                if generations:
                    img = generations[0].get("img")
                    if not img:
                        return None
                    if img.startswith("http://") or img.startswith("https://"):
                        image_url = img
                        for redirect_number in range(4):
                            if not is_safe_public_image_url(image_url):
                                logger.warning("AI Horde returned unsafe image URL; refusing download")
                                break
                            async with session.get(
                                image_url,
                                timeout=aiohttp.ClientTimeout(total=30),
                                allow_redirects=False,
                            ) as img_resp:
                                if img_resp.status in {301, 302, 303, 307, 308}:
                                    location = img_resp.headers.get("Location")
                                    next_url = urllib.parse.urljoin(image_url, location or "")
                                    if not location or not is_safe_public_image_url(next_url) or redirect_number >= 3:
                                        logger.warning("AI Horde returned unsafe image redirect; refusing download")
                                        break
                                    image_url = next_url
                                    continue
                                final_url = str(getattr(img_resp, "url", image_url) or image_url)
                                if img_resp.status == 200 and is_safe_public_image_url(final_url):
                                    raw_image = await img_resp.content.read(MAX_GENERATED_IMAGE_BYTES + 1)
                                    valid, _mime, _error = validate_image_bytes(
                                        raw_image,
                                        max_bytes=MAX_GENERATED_IMAGE_BYTES,
                                        declared_mime=(img_resp.headers.get("Content-Type") or "").split(";", 1)[0],
                                    )
                                    return valid
                                break
                    raw_image, _mime, _error = decode_base64_image(
                        img, max_bytes=MAX_GENERATED_IMAGE_BYTES
                    )
                    return raw_image
                if data.get("done") is True:
                    return None
    except Exception as e:
        logger.warning(f"AI Horde image error: {e}")
    return None



def find_first_url(obj: Any) -> Optional[str]:
    """Ищет первый http(s)-URL в JSON-ответе провайдера картинок."""
    if isinstance(obj, str):
        if obj.startswith("http://") or obj.startswith("https://"):
            return obj
        return None
    if isinstance(obj, list):
        for item in obj:
            found = find_first_url(item)
            if found:
                return found
    if isinstance(obj, dict):
        for key in ["url", "image_url", "output_url", "result_url", "download_url", "image", "file", "src"]:
            if key in obj:
                found = find_first_url(obj[key])
                if found:
                    return found
        for value in obj.values():
            found = find_first_url(value)
            if found:
                return found
    return None


def find_first_base64(obj: Any) -> Optional[str]:
    """Ищет base64-картинку в JSON-ответе провайдера картинок."""
    if isinstance(obj, str):
        if obj.startswith("data:image/") or (len(obj) > 300 and re.fullmatch(r"[A-Za-z0-9+/=\n\r]+", obj.strip())):
            return obj.strip()
        return None
    if isinstance(obj, list):
        for item in obj:
            found = find_first_base64(item)
            if found:
                return found
    if isinstance(obj, dict):
        for key in ["base64", "b64", "image_base64", "imageData", "image_data", "data"]:
            if key in obj:
                found = find_first_base64(obj[key])
                if found:
                    return found
        for value in obj.values():
            found = find_first_base64(value)
            if found:
                return found
    return None



async def _download_public_provider_image(
    session: aiohttp.ClientSession,
    url: str,
    *,
    max_bytes: int = MAX_GENERATED_IMAGE_BYTES,
) -> Optional[bytes]:
    """Download a provider-returned image URL with manual redirects and DNS-safe connector."""
    current_url = str(url or "").strip()
    if not is_safe_public_image_url(current_url):
        logger.warning("Rejected unsafe provider image URL")
        return None
    for redirect_number in range(4):
        async with session.get(
            current_url,
            timeout=aiohttp.ClientTimeout(total=45, connect=8),
            allow_redirects=False,
        ) as resp:
            if resp.status in {301, 302, 303, 307, 308}:
                location = resp.headers.get("Location")
                next_url = urllib.parse.urljoin(current_url, location or "")
                if not location or not is_safe_public_image_url(next_url) or redirect_number >= 3:
                    logger.warning("Rejected unsafe provider image redirect")
                    return None
                current_url = next_url
                continue
            final_url = str(getattr(resp, "url", current_url) or current_url)
            if resp.status != 200 or not is_safe_public_image_url(final_url):
                return None
            content_type = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if not content_type.startswith("image/"):
                return None
            raw = await resp.content.read(max_bytes + 1)
            valid, _mime, error = validate_image_bytes(
                raw, max_bytes=max_bytes, declared_mime=content_type
            )
            if not valid:
                logger.warning("Rejected provider image download: %s", error)
            return valid
    return None


async def pixazo_generate_image_bytes(prompt: str, style: str = "") -> Optional[bytes]:
    """Pixazo Flux provider with bounded response parsing and verified image downloads."""
    if not PIXAZO_API_KEY:
        return None
    width, height = image_dimensions_for_prompt(prompt)
    negative = "low quality, blurry, deformed, bad anatomy, watermark, logo, text artifacts, extra fingers"
    final_prompt = f"{prompt}, {style or 'high quality'}"
    payload_variants = [
        {"prompt": final_prompt, "negative_prompt": negative, "steps": 28, "width": width, "height": height, "guidance_scale": 7.5},
        {"prompt": final_prompt, "negativePrompt": negative, "model": PIXAZO_MODEL, "width": width, "height": height},
        {"prompt": final_prompt, "model": PIXAZO_MODEL, "num_images": 1, "size": f"{width}x{height}"},
    ]
    headers = {
        "Content-Type": "application/json",
        "Cache-Control": "no-cache",
        "Ocp-Apim-Subscription-Key": PIXAZO_API_KEY,
        "Authorization": f"Bearer {PIXAZO_API_KEY}",
    }
    try:
        async with aiohttp.ClientSession(connector=create_public_https_connector()) as session:
            for payload in payload_variants:
                async with session.post(
                    PIXAZO_ENDPOINT,
                    json=payload,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=PIXAZO_TIMEOUT_SECONDS, connect=8),
                ) as resp:
                    if resp.status != 200:
                        raw_error = await resp.content.read(512)
                        logger.warning("Pixazo image status %s: %r", resp.status, raw_error)
                        continue
                    content_type = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                    raw_bytes = await resp.content.read(MAX_GENERATED_IMAGE_BYTES * 2 + 1)
                    if len(raw_bytes) > MAX_GENERATED_IMAGE_BYTES * 2:
                        logger.warning("Pixazo response exceeds safety limit")
                        continue
                    if content_type.startswith("image/"):
                        valid, _mime, error = validate_image_bytes(
                            raw_bytes,
                            max_bytes=MAX_GENERATED_IMAGE_BYTES,
                            declared_mime=content_type,
                        )
                        if valid:
                            return valid
                        logger.warning("Pixazo image rejected: %s", error)
                        continue
                    try:
                        data = json.loads(raw_bytes.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        logger.warning("Pixazo returned neither a valid image nor JSON")
                        continue
                image_url = find_first_url(data)
                if image_url:
                    downloaded = await _download_public_provider_image(session, image_url)
                    if downloaded:
                        return downloaded
                encoded = find_first_base64(data)
                if encoded:
                    decoded, _mime, error = decode_base64_image(
                        encoded, max_bytes=MAX_GENERATED_IMAGE_BYTES
                    )
                    if decoded:
                        return decoded
                    logger.warning("Pixazo base64 image rejected: %s", error)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("Pixazo image error: %s", exc)
    return None


async def huggingface_generate_image_bytes(prompt: str, style: str = "") -> Optional[bytes]:
    """Hugging Face Inference Providers with bounded output and verified downloads."""
    if not HF_TOKEN:
        return None
    width, height = image_dimensions_for_prompt(prompt)
    endpoint = HF_IMAGE_ENDPOINT.format(model=urllib.parse.quote(HF_IMAGE_MODEL, safe=""))
    is_schnell = "schnell" in HF_IMAGE_MODEL.lower()
    payload = {
        "inputs": f"{prompt}, {style or 'high quality, detailed'}",
        "parameters": {
            "width": width,
            "height": height,
            "num_inference_steps": 4 if is_schnell else 25,
            "guidance_scale": 0.0 if is_schnell else 7.0,
            "negative_prompt": "watermark, logo, blurry, low quality, distorted, extra fingers, bad anatomy",
        },
        "options": {"wait_for_model": True},
    }
    headers = {
        "Authorization": f"Bearer {HF_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "image/png",
    }
    try:
        async with aiohttp.ClientSession(connector=create_public_https_connector()) as session:
            async with session.post(
                endpoint,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=120, connect=8),
            ) as resp:
                status = resp.status
                content_type = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                raw = await resp.content.read(MAX_GENERATED_IMAGE_BYTES * 2 + 1)
            if len(raw) > MAX_GENERATED_IMAGE_BYTES * 2:
                logger.warning("Hugging Face response exceeds safety limit")
                return None
            if status == 200 and content_type.startswith("image/"):
                valid, _mime, error = validate_image_bytes(
                    raw, max_bytes=MAX_GENERATED_IMAGE_BYTES, declared_mime=content_type
                )
                if valid:
                    return valid
                logger.warning("Hugging Face image rejected: %s", error)
                return None
            if status == 200:
                try:
                    data = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    data = {}
                image_url = find_first_url(data)
                if image_url:
                    downloaded = await _download_public_provider_image(session, image_url)
                    if downloaded:
                        return downloaded
                encoded = find_first_base64(data)
                if encoded:
                    decoded, _mime, error = decode_base64_image(
                        encoded, max_bytes=MAX_GENERATED_IMAGE_BYTES
                    )
                    if decoded:
                        return decoded
                    logger.warning("Hugging Face base64 image rejected: %s", error)
            logger.warning("HF image %s status %s: %r", HF_IMAGE_MODEL, status, raw[:300])
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("HF image error: %s", exc)
    return None



async def generate_image(prompt: str, style: str = "", sticker_mode: bool = False) -> Tuple[Optional[bytes], Optional[str], str]:
    """Единая точка генерации. Возвращает (bytes, url, provider_name)."""
    improved_prompt = await enhance_image_prompt(prompt, style, sticker_mode)
    providers = []
    raw_providers = []
    # Если Pixazo ключ добавлен — всегда пробуем Pixazo первым, как основной качественный генератор.
    if PIXAZO_API_KEY:
        raw_providers.append("pixazo")
    for chunk in [IMAGE_PROVIDER, IMAGE_FALLBACK_PROVIDER, "pollinations"]:
        raw_providers.extend([p.strip() for p in (chunk or "").split(",")])
    for provider in raw_providers:
        provider = provider.lower().strip()
        if provider and provider not in providers:
            providers.append(provider)
    logger.info(f"Image providers order: {providers}")

    for provider in providers:
        if provider in {"pixazo", "pixazo-flux", "flux-schnell", "sdxl"}:
            image_bytes = await pixazo_generate_image_bytes(improved_prompt, style)
            if image_bytes:
                return image_bytes, None, f"Pixazo/{PIXAZO_MODEL}"
        elif provider in {"huggingface", "hf", "hf-inference", "hf_flux"}:
            image_bytes = await huggingface_generate_image_bytes(improved_prompt, style)
            if image_bytes:
                return image_bytes, None, f"HuggingFace/{HF_IMAGE_MODEL}"
        elif provider in {"pollinations", "pollination", "flux", "sd", "stable-diffusion"}:
            image_bytes = await pollinations_generate_image_bytes(
                improved_prompt, style or "high quality, detailed"
            )
            if image_bytes:
                return image_bytes, None, f"Pollinations/{POLLINATIONS_IMAGE_MODEL}"
        elif provider in {"horde", "ai_horde", "stablehorde", "stable-horde"}:
            image_bytes = await ai_horde_generate_image_bytes(improved_prompt, style)
            if image_bytes:
                return image_bytes, None, f"AI Horde/{AI_HORDE_MODEL}"
        elif provider in {"gemini", "nano", "nanobanana", "nano-banana"}:
            image_bytes = await gemini_generate_image_bytes(improved_prompt, style)
            if image_bytes:
                return image_bytes, None, "Gemini"
    return None, None, "none"


DRAW_PREFIXES = [
    "нарисуй мне",
    "нарисуй",
    "сделай картинку",
    "создай картинку",
    "создай изображение",
    "сгенерируй изображение",
    "сгенерируй картинку",
    "сгенерируй стикер",
    "покажи картинку",
]
EDIT_PREFIXES = [
    "отредактируй фото",
    "отредактируй изображение",
    "измени фото",
    "измени изображение",
    "измени фон",
    "поменяй фон",
    "замени фон",
    "убери фон",
]


def parse_draw_prompt(text: str) -> Tuple[str, str, bool]:
    raw = (text or "").strip()
    lower = raw.lower()
    sticker_mode = "стикер" in lower
    style = "sticker, clean background, high quality" if sticker_mode else "realistic, high detail, high quality"

    # Editing verbs are semantic instructions, not command wrappers. Preserve
    # them in full so "поменяй фон" does not degrade into the fragment "на море".
    if any(lower.startswith(prefix) for prefix in EDIT_PREFIXES):
        prompt = raw
    else:
        prompt = raw
        for prefix in DRAW_PREFIXES:
            if lower.startswith(prefix):
                prompt = raw[len(prefix):].strip()
                break

    if " в стиле " in prompt.lower():
        parts = re.split(r"\s+в стиле\s+", prompt, maxsplit=1, flags=re.IGNORECASE)
        if len(parts) == 2:
            prompt, style = parts[0].strip(), f"{parts[1].strip()}, high quality"
    return prompt, style, sticker_mode

# ==================== МЕНЮ ====================
START_TEXT = (
    "🤖 <b>Оптимист — AI-бот для Telegram</b>\n\n"
    "Я отвечаю в 5 характерах, рисую картинки, делаю резюме чата, гороскопы и мафиозный анализ.\n"
    "В группах меня можно настроить: активность, реакции, стикеры, режим только по запросу.\n\n"
    "Открой меню и выбери режим 👇"
)

ABOUT_BOT_TEXT = (
    "🤖 <b>Я — Оптимист.</b>\n"
    "Умею отвечать в 5 стилях, рисовать, делать /summary, /analyze, /horoscope и утренние сводки.\n"
    "В группе упомяни меня или напиши «оптимист», чтобы я точно ответил."
)

ABOUT_TRIGGERS = ["кто ты", "ты кто", "что ты умеешь", "твои возможности", "расскажи о себе", "что ты такое"]


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="😊 Оптимист", callback_data="mood_optimist")],
        [InlineKeyboardButton(text="😔 Пессимист", callback_data="mood_pessimist")],
        [InlineKeyboardButton(text="🤣 Юморист", callback_data="mood_humor")],
        [InlineKeyboardButton(text="💰 Инвестор", callback_data="mood_investor_genius")],
        [InlineKeyboardButton(text="🔪 Мафиози", callback_data="mood_mafioso")],
        [InlineKeyboardButton(text="📝 Резюме чата", callback_data="summary_menu")],
        [InlineKeyboardButton(text="💱 Курсы валют", callback_data="rates_menu"), InlineKeyboardButton(text="🤝 Мой рейтинг", callback_data="my_rating_menu")],
        [InlineKeyboardButton(text="⚙️ Настройки", callback_data="settings")],
        [InlineKeyboardButton(text="❔ Help", callback_data="help_menu"), InlineKeyboardButton(text="❌ Закрыть", callback_data="close_menu")],
    ])


def settings_keyboard(chat_id: int) -> Tuple[str, InlineKeyboardMarkup]:
    s = chat_settings[str(chat_id)]
    length_name = RESPONSE_LENGTHS.get(s.get("response_length"), RESPONSE_LENGTHS["medium"])["name"]
    activity_name = get_activity_name(float(s.get("activity_level", 0.25)))
    request_only = "✅ Вкл" if s.get("request_only") else "❌ Выкл"
    sleep = "😴 Спит" if s.get("sleep_mode") else "✅ Бодрствует"
    reactions = "✅ Вкл" if s.get("context_reactions") else "❌ Выкл"
    stickers = "✅ Вкл" if s.get("stickers_enabled") else "❌ Выкл"
    sticker_chance = get_sticker_chance_name(float(s.get("sticker_chance", DEFAULT_STICKER_CHANCE)))
    morning = "✅ Вкл" if s.get("morning_enabled") else "❌ Выкл"
    auto_summary = "✅ Вкл" if s.get("summary_schedule_enabled") else "❌ Выкл"
    summary_int = s.get("summary_interval_hours", 6)

    text = (
        "⚙️ <b>Настройки чата</b>\n\n"
        f"📝 Длина ответов: <b>{length_name}</b>\n"
        f"📊 Активность без обращения: <b>{activity_name}</b>\n"
        f"🎯 Только по запросу: <b>{request_only}</b>\n"
        f"💤 Состояние: <b>{sleep}</b>\n"
        f"💬 Реакции на сообщения: <b>{reactions}</b>\n"
        f"🎭 Стикеры из чата: <b>{stickers}</b> / шанс <b>{sticker_chance}</b>\n"
        f"🌅 Утро: <b>{morning}</b>\n"
        f"📝 Авто-summary: <b>{auto_summary}</b> каждые {summary_int} ч"
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"📊 Активность: {activity_name}", callback_data="activity_menu")],
        [InlineKeyboardButton(text=f"🎯 Только по запросу: {request_only}", callback_data="toggle_request_only")],
        [InlineKeyboardButton(text=f"💤 Сон: {sleep}", callback_data="toggle_sleep")],
        [InlineKeyboardButton(text=f"💬 Реакции: {reactions}", callback_data="toggle_reactions")],
        [InlineKeyboardButton(text=f"🎭 Стикеры: {stickers}", callback_data="toggle_stickers")],
        [InlineKeyboardButton(text=f"🎲 Шанс стикера: {sticker_chance}", callback_data="sticker_chance_menu")],
        [InlineKeyboardButton(text=f"🌅 Утро: {morning}", callback_data="toggle_morning")],
        [InlineKeyboardButton(text=f"📝 Авто-summary: {auto_summary}", callback_data="toggle_summary_schedule")],
        [InlineKeyboardButton(text=f"⏱ Интервал summary: {summary_int}ч", callback_data="summary_interval_menu")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_menu"), InlineKeyboardButton(text="❌ Закрыть", callback_data="close_menu")],
    ])
    return text, kb


def activity_keyboard() -> InlineKeyboardMarkup:
    rows = []
    row = []
    for key in ACTIVITY_LEVELS:
        row.append(InlineKeyboardButton(text=ACTIVITY_LEVELS[key]["name"], callback_data=f"set_activity_{key}"))
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="🔙 Настройки", callback_data="settings")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def sticker_chance_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="0%", callback_data="set_sticker_chance_0"), InlineKeyboardButton(text="1%", callback_data="set_sticker_chance_1")],
        [InlineKeyboardButton(text="3%", callback_data="set_sticker_chance_3"), InlineKeyboardButton(text="5%", callback_data="set_sticker_chance_5")],
        [InlineKeyboardButton(text="10%", callback_data="set_sticker_chance_10")],
        [InlineKeyboardButton(text="🔙 Настройки", callback_data="settings")],
    ])


def summary_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🕐 За 1 час", callback_data="summary_1"), InlineKeyboardButton(text="🕒 За 3 часа", callback_data="summary_3")],
        [InlineKeyboardButton(text="🕕 За 6 часов", callback_data="summary_6"), InlineKeyboardButton(text="📅 За день", callback_data="summary_24")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_menu"), InlineKeyboardButton(text="❌ Закрыть", callback_data="close_menu")],
    ])


def summary_interval_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="1ч", callback_data="set_summary_interval_1"), InlineKeyboardButton(text="3ч", callback_data="set_summary_interval_3")],
        [InlineKeyboardButton(text="6ч", callback_data="set_summary_interval_6"), InlineKeyboardButton(text="24ч", callback_data="set_summary_interval_24")],
        [InlineKeyboardButton(text="🔙 Настройки", callback_data="settings")],
    ])

HELP_TEXT = (
    "📋 <b>Команды Оптимиста</b>\n\n"
    "/start — краткое приветствие и меню\n"
    "/menu — меню режимов и настроек\n"
    "/help — список команд\n"
    "/stats — статистика чата\n"
    "/rates или /rate — реальные курсы BTC/USDT/USD/EUR к ₽\n"
    "/myrating — мой рейтинг отношений в чате\n"
    "/rating — общий рейтинг отношений чата\n"
    "/summary [1/3/6/24] — нейтральное резюме обсуждения\n"
    "/analyze или /анализ — мафиозный анализ как ведущий игры\n"
    "/horoscope или /гороскоп [знак] — гороскоп\n\n"
    "💬 <b>Текстовые команды:</b>\n"
    "курс / курсы / курс валют — показать курсы\n"
    "мой рейтинг / рейтинг отношений / рейтинг чата — рейтинг общения\n\n"
    "🎨 <b>Рисование:</b>\n"
    "нарисуй кота в киберпанке\n"
    "сгенерируй стикер грустный хомяк\n"
    "сделай картинку город будущего в стиле неон\n"
    "ответь на фото командой «Оптимист, нарисуй новый фон» — попробую изменить исходное фото, сохраняя внешность людей\n\n"
    "🤫 <b>Тишина:</b>\n"
    "помолчи / тихо / молчи 15 — тишина на 15 минут\n"
    "оптимист спи / оптимист спать — полный сон до обращения\n"
    "оптимист проснись — разбудить\n\n"
    "🎭 Стикеры: запоминаю стикеры чата и могу отправлять подходящий по контексту; шанс настраивается в меню.\n"
    "🎭 Манера: отдельно настраиваются тон, длина ответа, юмор, сарказм, эмодзи и уровень мата.\n"
    "📊 Активность: отдельно настраиваются вероятность текстовых реплик, дневной лимит и частота реакций.\n"
    "🤫 Лично для себя: /quiet — тише; /chatty — активнее; /ambient auto — сбросить настройку.\n"
    "💡 В группе я отвечаю на упоминание, ответ на моё сообщение или слово «оптимист»."
)

@router.message(Command("start"))
async def cmd_start(message: types.Message):
    await temporary_menu(message, START_TEXT, main_menu_keyboard())

@router.message(Command("menu"))
async def cmd_menu(message: types.Message):
    await temporary_menu(message, "🎭 <b>Меню Оптимиста</b>", main_menu_keyboard())

@router.callback_query(F.data == "close_menu")
async def close_menu(call: CallbackQuery):
    try:
        await call.message.delete()
    except Exception:
        pass
    await call.answer("Меню закрыто")

@router.callback_query(F.data == "help_menu")
async def help_menu(call: CallbackQuery):
    await safe_edit_or_reply(call, HELP_TEXT, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_menu"), InlineKeyboardButton(text="❌ Закрыть", callback_data="close_menu")]
    ]))
    await call.answer()

@router.callback_query(F.data.startswith("mood_"))
async def change_mood(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    mood_key = call.data.replace("mood_", "")
    if mood_key not in MOODS:
        await call.answer("Неизвестный режим", show_alert=True)
        return
    chat_settings[str(call.message.chat.id)]["mood"] = mood_key
    save_settings()
    await safe_edit_or_reply(call, f"✅ Режим изменён на {MOODS[mood_key]['name']}", reply_markup=None)
    await call.answer()
    if MENU_DELETE_SECONDS > 0:
        asyncio.create_task(delete_message_later(call.message.chat.id, call.message.message_id, MENU_DELETE_SECONDS))

@router.callback_query(F.data == "settings")
async def show_settings(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    text, kb = settings_keyboard(call.message.chat.id)
    await safe_edit_or_reply(call, text, reply_markup=kb)
    await call.answer()

@router.callback_query(F.data == "activity_menu")
async def show_activity_menu(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    await safe_edit_or_reply(call, 
        "📊 <b>Активность без обращения</b>\n\n"
        "0% — не вступаю самостоятельно и не ставлю реакции/стикеры.\n"
        "10% — низкая вероятность текстового ответа на подходящую реплику.\n"
        "25–50% — умеренное участие в разговорах с явным поводом.\n"
        "100% — отвечаю на каждый подходящий разговорный повод, пока не достигнут дневной лимит и пауза.\n\n"
        "Я не комментирую каждое сообщение подряд. Реакции и стикеры имеют отдельные настройки и не перехватывают выбранный текстовый ответ.",
        reply_markup=activity_keyboard(),
    )
    await call.answer()

@router.callback_query(F.data.startswith("set_activity_"))
async def set_activity(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    key = call.data.replace("set_activity_", "")
    if key not in ACTIVITY_LEVELS:
        await call.answer("Неизвестная активность", show_alert=True)
        return
    chat_settings[str(call.message.chat.id)]["activity_level"] = ACTIVITY_LEVELS[key]["value"]
    save_settings()
    await show_settings(call)

@router.callback_query(F.data == "toggle_length")
async def toggle_length(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    cid = str(call.message.chat.id)
    lengths = list(RESPONSE_LENGTHS.keys())
    current = lengths.index(chat_settings[cid].get("response_length", "medium"))
    chat_settings[cid]["response_length"] = lengths[(current + 1) % len(lengths)]
    save_settings()
    await show_settings(call)

@router.callback_query(F.data == "toggle_request_only")
async def toggle_request_only(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    s = chat_settings[str(call.message.chat.id)]
    s["request_only"] = not s.get("request_only", False)
    save_settings()
    await show_settings(call)

@router.callback_query(F.data == "toggle_sleep")
async def toggle_sleep(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    s = chat_settings[str(call.message.chat.id)]
    s["sleep_mode"] = not s.get("sleep_mode", False)
    save_settings()
    await show_settings(call)

@router.callback_query(F.data == "toggle_reactions")
async def toggle_reactions(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    s = chat_settings[str(call.message.chat.id)]
    s["context_reactions"] = not s.get("context_reactions", True)
    save_settings()
    await show_settings(call)

@router.callback_query(F.data == "toggle_stickers")
async def toggle_stickers(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    s = chat_settings[str(call.message.chat.id)]
    s["stickers_enabled"] = not s.get("stickers_enabled", True)
    save_settings()
    await show_settings(call)

@router.callback_query(F.data == "sticker_chance_menu")
async def show_sticker_chance_menu(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    await safe_edit_or_reply(call, 
        "🎲 <b>Шанс отправки стикера без обращения</b>\n\n"
        "По умолчанию 5%. Бот сначала запоминает стикеры, которые участники кидают в чат, "
        "а потом иногда отправляет подходящий по эмоции стикер.",
        reply_markup=sticker_chance_keyboard(),
    )
    await call.answer()


@router.callback_query(F.data.startswith("set_sticker_chance_"))
async def set_sticker_chance(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    key = call.data.replace("set_sticker_chance_", "")
    if key not in STICKER_CHANCES:
        await call.answer("Неизвестный шанс", show_alert=True)
        return
    s = chat_settings[str(call.message.chat.id)]
    s["sticker_chance"] = STICKER_CHANCES[key]["value"]
    save_settings()
    await show_settings(call)


@router.callback_query(F.data == "toggle_profanity")
async def toggle_profanity(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    s = chat_settings[str(call.message.chat.id)]
    s["allow_profanity"] = not s.get("allow_profanity", False)
    s["profanity_level"] = "mild" if s["allow_profanity"] else "off"
    save_settings()
    await show_settings(call)

@router.callback_query(F.data == "toggle_morning")
async def toggle_morning(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    s = chat_settings[str(call.message.chat.id)]
    s["morning_enabled"] = not s.get("morning_enabled", True)
    save_settings()
    await show_settings(call)

@router.callback_query(F.data == "toggle_summary_schedule")
async def toggle_summary_schedule(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    s = chat_settings[str(call.message.chat.id)]
    s["summary_schedule_enabled"] = not s.get("summary_schedule_enabled", False)
    s["last_summary_sent_ts"] = datetime.datetime.now().timestamp()
    save_settings()
    await show_settings(call)

@router.callback_query(F.data == "summary_interval_menu")
async def summary_interval_menu(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    await safe_edit_or_reply(call, "⏱ <b>Выбери интервал авто-summary</b>", reply_markup=summary_interval_keyboard())
    await call.answer()

@router.callback_query(F.data.startswith("set_summary_interval_"))
async def set_summary_interval(call: CallbackQuery):
    if not await require_admin_callback(call):
        return
    hours = int(call.data.replace("set_summary_interval_", ""))
    chat_settings[str(call.message.chat.id)]["summary_interval_hours"] = hours
    save_settings()
    await show_settings(call)

@router.callback_query(F.data == "back_to_menu")
async def back_to_menu(call: CallbackQuery):
    await safe_edit_or_reply(call, "🎭 <b>Меню Оптимиста</b>", reply_markup=main_menu_keyboard())
    await call.answer()

@router.callback_query(F.data == "summary_menu")
async def show_summary_menu(call: CallbackQuery):
    await safe_edit_or_reply(call, "📝 <b>За какой период сделать резюме?</b>", reply_markup=summary_keyboard())
    await call.answer()

@router.callback_query(F.data.startswith("summary_"))
async def summary_callback(call: CallbackQuery):
    hours = int(call.data.replace("summary_", ""))
    await call.answer("Составляю резюме...")
    await consume_inline_keyboard(call)
    summary = await build_summary(call.message.chat.id, hours)
    await safe_edit_or_reply(call, summary, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Периоды", callback_data="summary_menu"), InlineKeyboardButton(text="❌ Закрыть", callback_data="close_menu")]
    ]))

@router.callback_query(F.data == "rates_menu")
async def rates_menu_callback(call: CallbackQuery):
    await call.answer("Получаю курсы...")
    await consume_inline_keyboard(call)
    rates = await get_rates()
    await safe_edit_or_reply(call, format_rates_message(rates), reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔄 Обновить", callback_data="rates_menu")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_menu"), InlineKeyboardButton(text="❌ Закрыть", callback_data="close_menu")],
    ]))


@router.callback_query(F.data == "my_rating_menu")
async def my_rating_menu_callback(call: CallbackQuery):
    await call.answer("Считаю рейтинг...")
    await consume_inline_keyboard(call)
    text = await build_relationship_rating(call.message.chat.id, target_user_id=call.from_user.id)
    await safe_edit_or_reply(call, text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌐 Рейтинг чата", callback_data="chat_rating_menu")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_menu"), InlineKeyboardButton(text="❌ Закрыть", callback_data="close_menu")],
    ]))


@router.callback_query(F.data == "chat_rating_menu")
async def chat_rating_menu_callback(call: CallbackQuery):
    await call.answer("Считаю рейтинг чата...")
    await consume_inline_keyboard(call)
    text = await build_relationship_rating(call.message.chat.id, target_user_id=None)
    await safe_edit_or_reply(call, text, reply_markup=InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🤝 Мой рейтинг", callback_data="my_rating_menu")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_to_menu"), InlineKeyboardButton(text="❌ Закрыть", callback_data="close_menu")],
    ]))

# ==================== КОМАНДЫ ====================
@router.message(Command("help"))
async def cmd_help(message: types.Message):
    await message.reply(HELP_TEXT)

@router.message(Command("stats"))
async def cmd_stats(message: types.Message):
    cid = str(message.chat.id)
    stats = chat_stats[cid]
    today = datetime.date.today().isoformat()
    activity = get_activity_name(float(chat_settings[cid].get("activity_level", 0.25)))
    text = (
        "📊 <b>Статистика чата</b>\n\n"
        f"Всего сообщений: <b>{stats.get('total_messages', 0)}</b>\n"
        f"Участников: <b>{len(stats.get('participants', []))}</b>\n"
        f"Сегодня: <b>{stats.get('daily_messages', {}).get(today, 0)}</b>\n"
        f"Активность без обращения: <b>{activity}</b>\n"
        f"Сохранено сообщений для summary: <b>{len(stats.get('messages', []))}</b>\n"
        f"Стикеров запомнено: <b>{len(chat_stickers[cid])}</b>\n"
        f"Шанс стикера: <b>{get_sticker_chance_name(float(chat_settings[cid].get("sticker_chance", DEFAULT_STICKER_CHANCE)))}</b>"
    )
    await message.reply(text)

# ==================== КУРСЫ И РЕЙТИНГ ОТНОШЕНИЙ ====================
def format_rates_message(rates: Dict[str, Any]) -> str:
    source = ", ".join(dict.fromkeys(rates.get("source", []))) or "источники временно недоступны"
    if all(rates.get(k) is None for k in ["btc", "usdt", "usd", "eur"]):
        return "💱 <b>Курсы валют</b>\n\nНе удалось получить актуальные данные. Попробуй позже."
    return (
        "💱 <b>Курсы валют</b>\n\n"
        f"• BTC: <b>{fmt_money(rates.get('btc'), 0)}</b> ₽\n"
        f"• USDT: <b>{fmt_money(rates.get('usdt'))}</b> ₽\n"
        f"• USD: <b>{fmt_money(rates.get('usd'))}</b> ₽\n"
        f"• EUR: <b>{fmt_money(rates.get('eur'))}</b> ₽\n\n"
        f"<i>Источник: {html_escape(source)}</i>"
    )


@router.message(Command("rates", "rate"))
async def cmd_rates(message: types.Message):
    status = await message.reply("💱 Получаю актуальные курсы...")
    rates = await get_rates()
    try:
        await status.edit_text(format_rates_message(rates))
    except Exception:
        await message.reply(format_rates_message(rates))


def is_rates_request_text(text: str) -> bool:
    lower = (text or "").lower().strip()
    lower = re.sub(r"^@\w+\s+", "", lower)
    lower = re.sub(r"^(оптимист|бот)[,\s:;-]+", "", lower)
    lower = re.sub(r"[?!.,;:]+$", "", lower).strip()
    return lower in {"курс", "курсы", "курс валют", "курсы валют", "валюта", "валюты"}


@router.message(F.text.lower().regexp(r"^\s*(?:@\w+\s+)?(?:(?:оптимист|бот)[,\s:;-]+)?(?:курс|курсы|валюта|валюты)(?:\s+валют)?[?!.,;:\s]*$"))
async def text_rates(message: types.Message):
    await cmd_rates(message)


def message_sentiment_score(text: str) -> int:
    words = set(re.findall(r"[а-яa-zё]+", (text or "").lower()))
    return len(words & POSITIVE_WORDS) - len(words & NEGATIVE_WORDS)


def relationship_raw_report(chat_id: int, target_user_id: Optional[int] = None, hours: int = 168) -> Tuple[str, int]:
    messages = get_recent_messages(chat_id, hours=hours, limit=900)
    if not messages:
        return "Данных пока нет: бот ещё не накопил историю общения.", 0

    users: Dict[int, Dict[str, Any]] = {}
    interactions: Dict[Tuple[int, int], Dict[str, int]] = defaultdict(lambda: {"replies": 0, "positive": 0, "negative": 0, "questions": 0})

    for m in messages:
        uid = m.get("user_id")
        if not uid:
            continue
        uid = int(uid)
        users.setdefault(uid, {"name": m.get("user") or f"user_{uid}", "username": m.get("username") or "", "messages": 0, "pos": 0, "neg": 0, "questions": 0})
        users[uid]["messages"] += 1
        score = message_sentiment_score(m.get("text", ""))
        if score > 0:
            users[uid]["pos"] += 1
        elif score < 0:
            users[uid]["neg"] += 1
        if "?" in (m.get("text") or ""):
            users[uid]["questions"] += 1

        rid = m.get("reply_to_user_id")
        if rid and int(rid) != uid:
            rid = int(rid)
            users.setdefault(rid, {"name": m.get("reply_to_user") or f"user_{rid}", "username": "", "messages": 0, "pos": 0, "neg": 0, "questions": 0})
            rel = interactions[(uid, rid)]
            rel["replies"] += 1
            if score > 0:
                rel["positive"] += 1
            elif score < 0:
                rel["negative"] += 1
            if "?" in (m.get("text") or ""):
                rel["questions"] += 1

    def display(uid: int) -> str:
        u = users.get(uid, {})
        username = u.get("username")
        if username:
            return f"@{username}"
        return html_escape(u.get("name") or f"user_{uid}")

    if target_user_id:
        u = users.get(target_user_id)
        if not u:
            return "По тебе пока мало данных: напиши пару сообщений и пообщайся с участниками.", 0
        outgoing = [(to, data) for (frm, to), data in interactions.items() if frm == target_user_id]
        incoming = [(frm, data) for (frm, to), data in interactions.items() if to == target_user_id]
        all_rel = outgoing + incoming
        pos_candidates = sorted(all_rel, key=lambda x: (x[1]["positive"], x[1]["replies"]), reverse=True)[:3]
        neg_candidates = sorted(all_rel, key=lambda x: (x[1]["negative"], x[1]["replies"]), reverse=True)[:3]
        adequacy = 70 + min(15, u["pos"] * 2) - min(25, u["neg"] * 3) + min(10, len(all_rel))
        adequacy = max(1, min(100, adequacy))
        raw = [
            f"Целевой пользователь: {display(target_user_id)}",
            f"Сообщений: {u['messages']}; позитивных сигналов: {u['pos']}; негативных сигналов: {u['neg']}; вопросов: {u['questions']}",
            f"Шутливый индекс адекватности: {adequacy}/100",
            "Позитивные связи: " + (", ".join([f"{display(uid)} replies={d['replies']} pos={d['positive']}" for uid, d in pos_candidates]) or "пока не видно"),
            "Напряжённые связи: " + (", ".join([f"{display(uid)} replies={d['replies']} neg={d['negative']}" for uid, d in neg_candidates if d['negative'] > 0]) or "явного негатива не видно"),
        ]
        return "\n".join(raw), len(messages)

    top_users = sorted(users.items(), key=lambda x: x[1]["messages"], reverse=True)[:8]
    top_pairs = sorted(interactions.items(), key=lambda x: x[1]["replies"], reverse=True)[:8]
    raw = ["Общий рейтинг чата:"]
    raw.append("Активность: " + "; ".join([f"{display(uid)}={u['messages']}" for uid, u in top_users]))
    raw.append("Кто чаще отвечает друг другу: " + ("; ".join([f"{display(a)} → {display(b)}: {d['replies']}" for (a, b), d in top_pairs]) or "пока мало reply-связей"))
    return "\n".join(raw), len(messages)


async def build_relationship_rating(chat_id: int, target_user_id: Optional[int] = None) -> str:
    raw, count = relationship_raw_report(chat_id, target_user_id=target_user_id)
    if count == 0:
        return f"🤝 <b>Рейтинг отношений</b>\n\n{raw}"
    system = (
        "Ты нейтральный аналитик группового чата. По статистике общения сделай аккуратный, шутливый, но адекватный рейтинг отношений. "
        "Не ставь диагнозы, не утверждай реальные чувства, говори 'похоже', 'по переписке видно', 'игровой индекс'. "
        "Выдели: адекватность, позитивные связи, возможные напряжённые связи, короткий совет. Формат Telegram HTML."
    )
    report = await ask_llm(system, raw, max_tokens=600, temperature=0.45)
    if not report:
        report = raw
    return f"🤝 <b>Рейтинг отношений</b>\n<i>Это шутливый анализ по сообщениям, не реальная психология.</i>\n\n{html_escape(report)}"


@router.message(Command("myrating", "rating"))
async def cmd_my_rating(message: types.Message):
    first = (message.text or "").split()[0].lower()
    target = message.from_user.id if first.startswith("/myrating") else None
    await message.reply(await build_relationship_rating(message.chat.id, target_user_id=target))


def is_rating_request_text(text: str) -> Optional[str]:
    lower = (text or "").lower().strip()
    lower = re.sub(r"^@\w+\s+", "", lower)
    lower = re.sub(r"^(оптимист|бот)[,\s:;-]+", "", lower)
    lower = re.sub(r"[?!.,;:]+$", "", lower).strip()
    if lower in {"мой рейтинг", "моя оценка", "мой рейтинг отношений"}:
        return "my"
    if lower in {"рейтинг", "рейтинг отношений", "рейтинг чата", "общий рейтинг"}:
        return "chat"
    return None


@router.message(F.text.lower().regexp(r"^\s*(?:@\w+\s+)?(?:(?:оптимист|бот)[,\s:;-]+)?(?:мой рейтинг|моя оценка|мой рейтинг отношений|рейтинг|рейтинг отношений|рейтинг чата|общий рейтинг)[?!.,;:\s]*$"))
async def text_relationship_rating(message: types.Message):
    mode = is_rating_request_text(message.text or "")
    target = message.from_user.id if mode == "my" else None
    await message.reply(await build_relationship_rating(message.chat.id, target_user_id=target))

# ==================== SUMMARY И ANALYZE ====================
async def build_summary(chat_id: int, hours: int) -> str:
    messages = get_recent_messages(chat_id, hours=hours, limit=400)
    if not messages:
        return f"📝 За последние {hours} ч сообщений для резюме нет."

    context = format_messages_for_llm(messages)
    system = (
        "Ты нейтральный аналитик группового чата. НЕ используй стиль текущего режима бота. "
        "Сделай краткое изложение обсуждения: главные темы, решения, вопросы без ответа, важные договорённости. "
        "Не придумывай факты. Если сообщений мало — так и скажи. Форматируй списком."
    )
    prompt = f"Сообщения за последние {hours} часов:\n{context}"
    summary = await ask_llm(system, prompt, max_tokens=650, temperature=0.4)
    if not summary:
        summary = "Не удалось получить ответ от ИИ. Попробуй позже."
    return f"📝 <b>Резюме за {hours} ч</b>\n\n{html_escape(summary)}"

@router.message(Command("summary"))
async def cmd_summary(message: types.Message):
    hours = parse_hours_arg(message.text, default=1)
    await message.reply("📝 Собираю резюме обсуждения...")
    await message.reply(await build_summary(message.chat.id, hours))

@router.message(Command("analyze", "анализ"))
async def cmd_analyze(message: types.Message):
    messages = get_recent_messages(message.chat.id, hours=24, limit=30)
    if not messages:
        await message.reply("🔪 Сообщений мало. Ведущий пока не видит, кто мафия.")
        return

    context = format_messages_for_llm(messages)
    system = (
        "Ты ведущий классической игры в Мафию и старый дон-наблюдатель. "
        "Это НЕ обычное резюме. Проанализируй поведение игроков по сообщениям. "
        "Найди активных, молчунов, подозрительных, тех, кого стоит проверить шерифу. "
        "Дай вердикт: 'Чисто' или 'Пахнет мафией'. Пиши в стиле ведущего Мафии, с юмором, но без реальных обвинений."
    )
    prompt = f"Последние сообщения чата:\n{context}\n\nСделай мафиозный анализ как ведущий игры."
    analysis = await ask_llm(system, prompt, max_tokens=650, temperature=0.7, reasoning=True)
    if not analysis:
        analysis = "Стол молчит, ночь темна. Но я бы проверил самого спокойного — слишком уж чисто выглядит. 🕴️"
    await message.reply(f"🔪 <b>Мафиозный анализ</b>\n\n{html_escape(analysis)}")

# ==================== ГОРОСКОП ====================
ZODIAC_SIGNS = {
    "овен": "Овен", "телец": "Телец", "близнецы": "Близнецы", "рак": "Рак",
    "лев": "Лев", "дева": "Дева", "весы": "Весы", "скорпион": "Скорпион",
    "стрелец": "Стрелец", "козерог": "Козерог", "водолей": "Водолей", "рыбы": "Рыбы",
}

async def generate_horoscope(chat_id: int, user_name: str, sign: Optional[str] = None) -> str:
    cid = str(chat_id)
    today = datetime.date.today().isoformat()
    cache_key = sign if sign else "общий"
    cache = chat_settings[cid].get("horoscope_cache", {})
    if cache.get("date") == today and cache.get(cache_key):
        return cache[cache_key]

    target = f"для знака {sign}" if sign else f"для {user_name}"
    weekday = datetime.date.today().strftime("%A")
    system = (
        "Ты — эпический астролог-оптимист для Telegram. "
        "Пиши не скучный гороскоп, а заряд энергии: кинематографично, ярко, уверенно, с юмором. "
        "Структура: 1) короткий заголовок, 2) энергия дня, 3) деньги/дела, 4) общение/отношения, 5) один конкретный совет, 6) мощная финальная фраза. "
        "Не используй мрачные предсказания и не повторяйся. Без дисклеймеров."
    )
    prompt = (
        f"Сделай гороскоп на сегодня ({today}, {weekday}) {target}. "
        "Стиль: эпик-оптимизм, уверенность, огонь, но без воды. 6-9 предложений, эмодзи уместно."
    )
    text = await ask_llm(system, prompt, max_tokens=420, temperature=0.95)
    if not text:
        text = (
            f"⚡ <b>День большого хода</b>\n"
            f"@{user_name}, сегодня вселенная будто подмигивает: не стой у двери, заходи красиво. "
            "В делах включай скорость, но не суету — один точный шаг даст больше, чем десять нервных. "
            "В общении держи лёгкость: нужные люди услышат тебя с первого раза. "
            "Совет дня: выбери одну важную цель и добей её до вечера. "
            "Финал простой: сегодня не день ждать знак — сегодня ты сам знак. 🌟"
        )

    if "horoscope_cache" not in chat_settings[cid] or not isinstance(chat_settings[cid]["horoscope_cache"], dict):
        chat_settings[cid]["horoscope_cache"] = {}
    chat_settings[cid]["horoscope_cache"]["date"] = today
    chat_settings[cid]["horoscope_cache"][cache_key] = text
    save_settings()
    return text

@router.message(Command("horoscope", "гороскоп"))
async def cmd_horoscope(message: types.Message):
    user_name = message.from_user.first_name or "друг"
    parts = message.text.strip().split()
    sign = None
    if len(parts) > 1:
        raw = parts[1].lower().strip()
        for key, name in ZODIAC_SIGNS.items():
            if key == raw or key.startswith(raw) or raw.startswith(key[:4]):
                sign = name
                break
    await message.reply("🔮 Генерирую гороскоп...")
    text = await generate_horoscope(message.chat.id, user_name, sign)
    if sign:
        await message.reply(f"🔮 <b>{sign}</b>\n{text}")
    else:
        await message.reply(text)

# ==================== РИСОВАНИЕ ====================
@router.message(F.text.lower().regexp(r"^(нарисуй|сделай картинку|создай картинку|создай изображение|сгенерируй изображение|сгенерируй картинку|сгенерируй стикер|покажи картинку)"))
async def cmd_draw(message: types.Message):
    prompt, style, sticker_mode = parse_draw_prompt(message.text or "")
    if not prompt or len(prompt) < 2:
        await message.reply("🖼️ Что нарисовать? Пример: <code>нарисуй кота в стиле киберпанк</code>")
        return

    status = await message.reply(f"🎨 Рисую: <b>{html_escape(prompt)}</b>")
    image_bytes, image_url, provider = await generate_image(prompt, style, sticker_mode=sticker_mode)

    if image_bytes:
        try:
            img = BufferedInputFile(image_bytes, filename="optimist_image.png")
            await bot.send_photo(message.chat.id, img, caption=f"✨ {html_escape(prompt)}")
            try:
                await status.delete()
            except Exception:
                pass
            return
        except Exception as e:
            logger.warning(f"Ошибка отправки Gemini image: {e}")

    if image_url:
        try:
            await bot.send_photo(message.chat.id, image_url, caption=f"✨ {html_escape(prompt)}")
            try:
                await status.delete()
            except Exception:
                pass
            return
        except Exception as e:
            logger.error(f"Ошибка отправки Pollinations image: {e}")

    await message.reply("😔 Не получилось сгенерировать изображение. Попробуй другой запрос или проверь PIXAZO_API_KEY / HF_TOKEN, fallback уйдёт на Pollinations/Horde.")

# ==================== СТИКЕРЫ ====================
@router.message(F.sticker)
async def handle_sticker(message: types.Message):
    if message.sticker:
        remember_sticker(message.chat.id, message.sticker)

# ==================== СОН И ТИШИНА ====================
def parse_silence_minutes(text: str) -> int:
    m = re.search(r"(\d{1,3})", text)
    if m:
        return max(1, min(int(m.group(1)), 1440))
    return 15


def is_sleep_command(text: str) -> bool:
    lower = text.lower().strip()
    return bool(re.search(r"\bоптимист\b.*\b(спи|спать|усни|засыпай)\b", lower))


def is_wake_command(text: str) -> bool:
    lower = text.lower().strip()
    return bool(re.search(r"\bоптимист\b.*\b(проснись|вставай|пробуждайся|хватит спать)\b", lower))

# ==================== ПЕРСОНАЛЬНОЕ УПРАВЛЕНИЕ АКТИВНОСТЬЮ ====================
def _set_user_ambient_mode(chat_id: int, user_id: int, mode: str) -> None:
    settings = chat_settings[str(chat_id)]
    modes = settings.get("ambient_user_modes")
    if not isinstance(modes, dict):
        modes = {}
        settings["ambient_user_modes"] = modes
    if mode == "auto":
        modes.pop(str(user_id), None)
    else:
        modes[str(user_id)] = mode
    save_settings()


def _get_user_ambient_mode(chat_id: int, user_id: int) -> str:
    modes = chat_settings[str(chat_id)].get("ambient_user_modes", {})
    if not isinstance(modes, dict):
        return "auto"
    mode = modes.get(str(user_id), "auto")
    return mode if mode in {"auto", "quiet", "chatty"} else "auto"


@router.message(Command("quiet"))
async def cmd_personal_quiet(message: types.Message):
    if message.chat.type not in {"group", "supergroup"}:
        await message.reply("Команда /quiet работает в группе и влияет только на твоё участие в ней.")
        return
    if not message.from_user:
        await message.reply("Не удалось определить участника. Используй команду от своего аккаунта.")
        return
    _set_user_ambient_mode(message.chat.id, message.from_user.id, "quiet")
    await message.reply("🤫 Для тебя включена личная тишина: не буду сам вступать в разговор и ставить реакции на твои сообщения. На прямое обращение к Оптимисту отвечу.")


@router.message(Command("chatty"))
async def cmd_personal_chatty(message: types.Message):
    if message.chat.type not in {"group", "supergroup"}:
        await message.reply("Команда /chatty работает в группе и влияет только на твоё участие в ней.")
        return
    if not message.from_user:
        await message.reply("Не удалось определить участника. Используй команду от своего аккаунта.")
        return
    _set_user_ambient_mode(message.chat.id, message.from_user.id, "chatty")
    await message.reply("🗣 Для тебя включён активный режим: шанс самостоятельного ответа выше в полтора раза, но общий лимит и паузы группы остаются.")


@router.message(Command("ambient"))
async def cmd_personal_ambient(message: types.Message):
    if message.chat.type not in {"group", "supergroup"}:
        await message.reply("Команда /ambient работает в группе. Используй /ambient auto, чтобы вернуть общие настройки.")
        return
    if not message.from_user:
        await message.reply("Не удалось определить участника. Используй команду от своего аккаунта.")
        return
    parts = (message.text or "").split(maxsplit=1)
    requested = parts[1].strip().lower() if len(parts) > 1 else ""
    if requested and requested not in {"auto", "quiet", "chatty"}:
        await message.reply("Используй: /ambient auto, /ambient quiet или /ambient chatty.")
        return
    if requested:
        _set_user_ambient_mode(message.chat.id, message.from_user.id, requested)
    current = _get_user_ambient_mode(message.chat.id, message.from_user.id)
    labels = {"auto": "Общий режим чата", "quiet": "Личная тишина", "chatty": "Повышенная активность"}
    await message.reply(
        f"🎛 Твой режим: <b>{labels[current]}</b>\\n"
        "Команды: /quiet — тише, /chatty — активнее, /ambient auto — сбросить персональную настройку."
    )


# ==================== ОСНОВНОЙ ОБРАБОТЧИК ====================
@router.message()
async def main_handler(message: types.Message):
    if not message.text:
        return

    # Страховка: если по какой-то причине aiogram Command/Text handler не сработал,
    # не отдаём служебные команды в LLM, а выполняем их здесь.
    raw_text = message.text.strip()
    lower_raw = raw_text.lower()
    command = lower_raw.split()[0].split("@")[0] if lower_raw.startswith("/") else ""
    if command in {"/rates", "/rate"}:
        await cmd_rates(message)
        return
    if command in {"/myrating", "/rating"}:
        await cmd_my_rating(message)
        return
    if command == "/help":
        await cmd_help(message)
        return
    if command:
        return
    if is_rates_request_text(raw_text):
        await cmd_rates(message)
        return
    rating_mode = is_rating_request_text(raw_text)
    if rating_mode:
        target = message.from_user.id if rating_mode == "my" else None
        await message.reply(await build_relationship_rating(message.chat.id, target_user_id=target))
        return

    chat_id = message.chat.id
    cid = str(chat_id)
    user_name = message.from_user.first_name or "друг"
    text = message.text.strip()
    lower = text.lower()
    s = chat_settings[cid]

    reply_to_user_id = None
    reply_to_user_name = ""
    reply_to_message_id = None
    reply_to_message_text = ""
    if message.reply_to_message:
        parent = message.reply_to_message
        if parent.from_user:
            reply_to_user_id = parent.from_user.id
            reply_to_user_name = parent.from_user.first_name or "участник"
        reply_to_message_id = parent.message_id
        reply_to_message_text = parent.text or parent.caption or ""
    update_chat_stats(
        chat_id,
        message.from_user.id,
        text,
        user_name=user_name,
        username=message.from_user.username or "",
        reply_to_user_id=reply_to_user_id,
        reply_to_user_name=reply_to_user_name,
        message_id=message.message_id,
        reply_to_message_id=reply_to_message_id,
        reply_to_message_text=reply_to_message_text,
    )
    # Group history used to live only in RAM unless the bot replied or another
    # scheduled task saved settings. Flush periodically so restarts do not erase context.
    if chat_stats[cid]["total_messages"] % 10 == 0:
        await asyncio.to_thread(save_settings)

    if any(trigger in lower for trigger in ABOUT_TRIGGERS):
        await message.reply(ABOUT_BOT_TEXT)
        return

    # Режим сна: включается командой и полностью молчит до обращения.
    if is_sleep_command(text):
        s["sleep_mode"] = True
        save_settings()
        await message.reply("😴 Оптимист уходит в сон. Разбудишь меня обращением: <b>Оптимист, проснись</b>.")
        return

    if is_wake_command(text):
        s["sleep_mode"] = False
        save_settings()
        await message.reply("🌅 Я проснулся. Дон, инвестор и юморист внутри тоже потянулись.")
        return

    direct = is_direct_request(message)

    if s.get("sleep_mode", False) and not direct:
        return
    if s.get("sleep_mode", False) and direct:
        s["sleep_mode"] = False
        save_settings()

    # Обычная временная тишина.
    if float(s.get("silence_until", 0.0)) > datetime.datetime.now().timestamp() and not direct:
        return
    if any(word in lower for word in ["помолчи", "тихо", "молчи"]):
        minutes = parse_silence_minutes(lower)
        s["silence_until"] = datetime.datetime.now().timestamp() + minutes * 60
        save_settings()
        await message.reply(f"🤫 Молчу {minutes} мин.")
        return

    # Самостоятельное поведение в группе. Сначала выбираем ОДНО действие:
    # текстовый ответ имеет приоритет, реакции и стикеры не перехватывают его.
    if chat_id < 0 and not direct:
        if s.get("request_only", False):
            return

        activity = max(0.0, min(1.0, float(s.get("activity_level", 0.25))))
        activity = effective_user_activity(s, message.from_user.id, activity)
        if activity <= 0.0:
            return
        sticker_chance = max(0.0, min(0.25, float(s.get("sticker_chance", DEFAULT_STICKER_CHANCE))))
        today = datetime.datetime.now(ZoneInfo(MORNING_TZ)).date().isoformat()
        if s.get("ambient_daily_date") != today:
            s["ambient_daily_date"] = today
            s["ambient_daily_count"] = 0
            s["ambient_reaction_daily_count"] = 0
            s["ambient_sticker_daily_count"] = 0

        now_ts = datetime.datetime.now().timestamp()
        last_ambient = float(s.get("last_ambient_reply_ts", 0.0) or 0.0)
        daily_count = int(s.get("ambient_daily_count", 0) or 0)
        daily_cap = max(0, min(20, int(s.get("ambient_daily_cap", 4) or 0)))
        action = choose_ambient_action(
            candidate=is_ambient_candidate(text),
            activity=activity,
            seconds_since_last_reply=max(0.0, now_ts - last_ambient),
            daily_count=daily_count,
            daily_cap=daily_cap,
            stickers_enabled=bool(s.get("stickers_enabled", True)),
            sticker_chance=sticker_chance,
            sticker_daily_count=int(s.get("ambient_sticker_daily_count", 0) or 0),
            sticker_daily_cap=10,
            reactions_enabled=bool(s.get("context_reactions", True)),
            reaction_chance=max(0.0, min(0.50, float(s.get("reaction_chance", 0.12)))),
            reaction_daily_count=int(s.get("ambient_reaction_daily_count", 0) or 0),
            reaction_daily_cap=20,
            rng=random,
        )
        if action == "sticker":
            sent_sticker = await send_context_sticker(message, detect_context_kind(text))
            if sent_sticker:
                s["ambient_sticker_daily_count"] = int(s.get("ambient_sticker_daily_count", 0) or 0) + 1
                save_settings()
            return
        if action == "reaction":
            reacted = await set_context_reaction(message, detect_context_kind(text))
            if reacted:
                s["ambient_reaction_daily_count"] = int(s.get("ambient_reaction_daily_count", 0) or 0) + 1
                save_settings()
            return
        if action != "reply":
            return

    await bot.send_chat_action(chat_id, ChatAction.TYPING)
    response = await get_llm_response(text, chat_id, user_name)
    if not response:
        if direct:
            await message.reply(
                "Сейчас AI-провайдеры не ответили. Не буду подсовывать шаблон вместо нормального ответа — попробуй ещё раз чуть позже."
            )
        return
    try:
        await message.reply(response)
        if chat_id < 0 and not direct:
            sent_at = datetime.datetime.now(ZoneInfo(MORNING_TZ))
            s["last_ambient_reply_ts"] = sent_at.timestamp()
            today = sent_at.date().isoformat()
            if s.get("ambient_daily_date") != today:
                s["ambient_daily_date"] = today
                s["ambient_daily_count"] = 0
                s["ambient_reaction_daily_count"] = 0
                s["ambient_sticker_daily_count"] = 0
            s["ambient_daily_count"] = int(s.get("ambient_daily_count", 0) or 0) + 1
            save_settings()
    except Exception as e:
        logger.error(f"reply error: {e}")

# ==================== КУРСЫ И УТРЕННЕЕ ПРИВЕТСТВИЕ ====================
async def fetch_json(session: aiohttp.ClientSession, url: str, timeout: int = 10) -> Optional[dict]:
    try:
        async with session.get(url, timeout=aiohttp.ClientTimeout(total=timeout)) as resp:
            if resp.status == 200:
                return await resp.json()
            logger.warning(f"GET {url} -> {resp.status}")
    except Exception as e:
        logger.warning(f"GET {url} error: {e}")
    return None


def fmt_money(value: Any, digits: int = 2) -> str:
    try:
        num = float(value)
        if num >= 1000:
            return f"{num:,.0f}".replace(",", " ")
        return f"{num:.{digits}f}".replace(".", ",")
    except Exception:
        return "н/д"


async def get_rates() -> Dict[str, Any]:
    rates: Dict[str, Any] = {"btc": None, "usdt": None, "usd": None, "eur": None, "source": []}
    async with aiohttp.ClientSession() as session:
        # 1) ЦБ РФ для USD/EUR.
        cbr = await fetch_json(session, "https://www.cbr-xml-daily.ru/daily_json.js")
        if cbr and cbr.get("Valute"):
            try:
                rates["usd"] = float(cbr["Valute"]["USD"]["Value"])
                rates["eur"] = float(cbr["Valute"]["EUR"]["Value"])
                rates["source"].append("ЦБ РФ")
            except Exception as e:
                logger.warning(f"CBR parse error: {e}")

        # 2) CoinGecko для BTC/USDT в RUB.
        cg = await fetch_json(session, "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,tether&vs_currencies=rub")
        if cg:
            try:
                if cg.get("bitcoin", {}).get("rub"):
                    rates["btc"] = float(cg["bitcoin"]["rub"])
                if cg.get("tether", {}).get("rub"):
                    rates["usdt"] = float(cg["tether"]["rub"])
                rates["source"].append("CoinGecko")
            except Exception as e:
                logger.warning(f"CoinGecko parse error: {e}")

        # 3) Binance BTCUSDT + USD/RUB как fallback для BTC.
        if rates["btc"] is None and rates["usd"]:
            binance = await fetch_json(session, "https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT")
            try:
                if binance and binance.get("price"):
                    rates["btc"] = float(binance["price"]) * float(rates["usd"])
                    rates["source"].append("Binance×ЦБ")
            except Exception as e:
                logger.warning(f"Binance parse error: {e}")

        # 4) USDT fallback примерно равен USD/RUB.
        if rates["usdt"] is None and rates["usd"] is not None:
            rates["usdt"] = rates["usd"]
            rates["source"].append("USDT≈USD")

    return rates


async def send_morning_greeting(chat_id: int):
    quote = choice(OPTIMISTIC_QUOTES)
    rates = await get_rates()
    source = ", ".join(dict.fromkeys(rates.get("source", []))) or "источники временно недоступны"
    if all(rates.get(k) is None for k in ["btc", "usdt", "usd", "eur"]):
        rates_text = "💰 <b>Курсы:</b> временно не удалось получить данные."
    else:
        rates_text = (
            "💰 <b>Курсы:</b>\n"
            f"• BTC: <b>{fmt_money(rates.get('btc'), 0)}</b> ₽\n"
            f"• USDT: <b>{fmt_money(rates.get('usdt'))}</b> ₽\n"
            f"• USD: <b>{fmt_money(rates.get('usd'))}</b> ₽\n"
            f"• EUR: <b>{fmt_money(rates.get('eur'))}</b> ₽\n"
            f"<i>Источник: {html_escape(source)}</i>"
        )
    text = f"🌅 <b>Доброе утро!</b>\n\n{quote}\n\n{rates_text}"
    try:
        await bot.send_message(chat_id, text)
    except Exception as e:
        logger.error(f"Утреннее сообщение ошибка: {e}")


async def morning_loop():
    tz = ZoneInfo(MORNING_TZ)
    while True:
        try:
            now = datetime.datetime.now(tz)
            if now.hour == MORNING_HOUR and now.minute < 5:
                today = now.date().isoformat()
                for cid_str, s in list(chat_settings.items()):
                    if s.get("morning_enabled", True) and s.get("last_morning_sent") != today:
                        await send_morning_greeting(int(cid_str))
                        s["last_morning_sent"] = today
                        save_settings()
            await asyncio.sleep(60)
        except Exception as e:
            logger.error(f"Morning loop error: {e}")
            await asyncio.sleep(60)


async def summary_schedule_loop():
    while True:
        try:
            now_ts = datetime.datetime.now().timestamp()
            for cid_str, s in list(chat_settings.items()):
                if not s.get("summary_schedule_enabled", False):
                    continue
                interval = int(s.get("summary_interval_hours", 6))
                last_ts = float(s.get("last_summary_sent_ts", 0.0))
                if now_ts - last_ts < interval * 3600:
                    continue
                messages = get_recent_messages(int(cid_str), hours=interval, limit=400)
                if len(messages) < 3:
                    s["last_summary_sent_ts"] = now_ts
                    save_settings()
                    continue
                summary = await build_summary(int(cid_str), interval)
                await bot.send_message(int(cid_str), summary)
                s["last_summary_sent_ts"] = now_ts
                save_settings()
            await asyncio.sleep(300)
        except Exception as e:
            logger.error(f"Summary loop error: {e}")
            await asyncio.sleep(300)

# ==================== ПРИВЕТСТВИЕ ПРИ ДОБАВЛЕНИИ ====================
@router.message(F.new_chat_members)
async def welcome_new_chat(message: types.Message):
    for user in message.new_chat_members:
        if BOT_ID and user.id == BOT_ID:
            await message.reply(
                "🤖 <b>Привет! Я Оптимист.</b>\n"
                "Умею отвечать в разных стилях, рисовать, делать /summary и мафиозный /analyze.\n"
                "Открой /menu, чтобы настроить меня."
            )
            break

# ==================== ЗАПУСК ====================
async def on_startup():
    global BOT_USERNAME, BOT_ID
    load_settings()
    me = await bot.get_me()
    BOT_USERNAME = me.username
    BOT_ID = me.id

    commands = [
        BotCommand(command="start", description="Приветствие и меню"),
        BotCommand(command="menu", description="Меню режимов и настроек"),
        BotCommand(command="help", description="Список команд"),
        BotCommand(command="stats", description="Статистика чата"),
        BotCommand(command="rates", description="Курсы валют"),
        BotCommand(command="rate", description="Курсы валют"),
        BotCommand(command="myrating", description="Мой рейтинг отношений"),
        BotCommand(command="rating", description="Общий рейтинг отношений"),
        BotCommand(command="summary", description="Резюме чата за N часов"),
        BotCommand(command="analyze", description="Мафиозный анализ чата"),
        BotCommand(command="horoscope", description="Гороскоп на сегодня"),
        BotCommand(command="quiet", description="Личная тишина в этой группе"),
        BotCommand(command="chatty", description="Повысить свою активность в группе"),
        BotCommand(command="ambient", description="Проверить или сбросить свой режим активности"),
    ]
    await bot.set_my_commands(commands)

    logger.info(f"🚀 Бот @{BOT_USERNAME} запущен")
    asyncio.create_task(morning_loop())
    asyncio.create_task(summary_schedule_loop())


async def main():
    dp.include_router(router)
    await on_startup()
    threading.Thread(target=start_http_server, daemon=True).start()
    await dp.start_polling(bot, drop_pending_updates=True)


if __name__ == "__main__":
    asyncio.run(main())
