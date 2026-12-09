#!/usr/bin/env python3
"""Runtime hotfixes for Optimist Bot.

Keeps the original monolithic bot untouched while fixing production issues:
- adaptive, context-aware normal chat replies without topic leakage;
- natural-language image intents such as "Оптимист нарисуй ...";
- current image generation fallbacks for Pixazo / Gemini / Pollinations;
- cleaner /missed formatting.
"""

import asyncio
import base64
import html
import io
import json
import os
import re
import time
import urllib.parse
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

import aiohttp
from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.types import BufferedInputFile

from optimist_image_utils import (
    MAX_GENERATED_IMAGE_BYTES,
    MAX_REFERENCE_IMAGE_BYTES,
    build_reference_edit_prompt,
    decode_base64_image,
    image_filename,
    validate_image_bytes,
    extract_aspect_ratio,
    image_dimensions_for_prompt,
    is_safe_public_image_url,
    create_public_https_connector,
)


SMART_CONTEXT_MAX_MESSAGES = max(10, int(os.getenv("SMART_CONTEXT_MAX_MESSAGES", "24")))
SMART_CONTEXT_MAX_CHARS = max(4000, int(os.getenv("SMART_CONTEXT_MAX_CHARS", "12000")))
AI_RESPONSE_TEMPERATURE = min(1.0, max(0.0, float(os.getenv("AI_RESPONSE_TEMPERATURE", "0.58"))))
POLLINATIONS_API_KEY = os.getenv("POLLINATIONS_API_KEY", "").strip()
POLLINATIONS_BASE_URL = os.getenv("POLLINATIONS_BASE_URL", "https://gen.pollinations.ai").rstrip("/")
POLLINATIONS_IMAGE_MODEL = os.getenv("POLLINATIONS_IMAGE_MODEL", "black-forest-labs/flux.1-schnell").strip() or "black-forest-labs/flux.1-schnell"
IMAGE_ALLOW_PAID_GEMINI = os.getenv("IMAGE_ALLOW_PAID_GEMINI", "0").strip().lower() in {"1", "true", "yes", "on"}
IMAGE_GENERATION_TIMEOUT_SECONDS = max(30, min(600, int(os.getenv("IMAGE_GENERATION_TIMEOUT_SECONDS", "240"))))
IMAGE_MAX_CONCURRENT = max(1, min(10, int(os.getenv("IMAGE_MAX_CONCURRENT", "5"))))
_IMAGE_SEMAPHORE = None
_IMAGE_ACTIVE = 0
_IMAGE_WAITING = 0

IMAGE_DIAGNOSTICS: Dict[str, Any] = {
    "last_provider": "none",
    "last_error": "",
    "last_ts": 0.0,
}

_ORIGINAL_GET_LLM_RESPONSE = None
_RUNTIME_ROUTER_INSTALLED = False

_DRAW_RE = re.compile(
    r"^\s*(?:@\w+\s+)?(?:(?:оптимист|бот)(?:\s+|[,!:;\-]+\s*))?"
    r"(?P<cmd>нарисуй|сделай\s+картинку|создай\s+картинку|создай\s+изображение|"
    r"сгенерируй\s+изображение|сгенерируй\s+картинку|сгенерируй\s+стикер|покажи\s+картинку|"
    r"отредактируй\s+(?:фото|изображение)|измени\s+(?:фото|изображение|фон)|"
    r"поменяй\s+фон|замени\s+фон|убери\s+фон)\b",
    re.IGNORECASE,
)

_RESET_PATTERNS = [
    re.compile(r"^(?:привет|приветик|здравствуй|здравствуйте|здорово|хай|hello|hi)[!?.\s]*$", re.I),
    re.compile(r"^(?:привет\s+)?(?:ты\s+)?оптимист[!?.\s]*$", re.I),
    re.compile(r"^(?:как\s+ты|как\s+дела|ты\s+как)[!?.\s]*$", re.I),
    re.compile(r"^(?:о[,\s]+)?(?:жив|живой|ты\s+жив|ты\s+тут|на\s+месте)[!?.\s]*$", re.I),
    re.compile(r"^(?:кто\s+ты|что\s+ты\s+умеешь)[!?.\s]*$", re.I),
]

_FOLLOWUP_RE = re.compile(
    r"^(?:почему|зачем|а\s+если|и\s+что|а\s+что|тогда|а\s+как|и\s+как|"
    r"а\s+он|а\s+она|а\s+они|а\s+это|и\s+это|это|он|она|они|да|нет|точно|"
    r"серьезно|серьёзно|правда|дальше|продолжай|и\?|а\?)\b",
    re.I,
)


def _set_image_diag(provider: str, error: str = "") -> None:
    IMAGE_DIAGNOSTICS["last_provider"] = provider
    IMAGE_DIAGNOSTICS["last_error"] = (error or "")[:240]
    IMAGE_DIAGNOSTICS["last_ts"] = time.time()


def image_diag_text() -> str:
    provider = str(IMAGE_DIAGNOSTICS.get("last_provider") or "none")
    error = str(IMAGE_DIAGNOSTICS.get("last_error") or "")
    if error:
        return f"{provider}: {error}"
    return provider


def image_runtime_text() -> str:
    return f"{_IMAGE_ACTIVE}/{IMAGE_MAX_CONCURRENT} active · {_IMAGE_WAITING} waiting"


def _pixazo_payload(prompt: str, width: int = 1024, height: int = 1024) -> Dict[str, Any]:
    return {
        "prompt": prompt,
        "steps": 25,
        "width": width,
        "height": height,
    }


def _pollinations_url(prompt: str, width: int = 1024, height: int = 1024) -> str:
    encoded = urllib.parse.quote(prompt, safe="")
    return (
        f"{POLLINATIONS_BASE_URL}/image/{encoded}"
        f"?model={urllib.parse.quote(POLLINATIONS_IMAGE_MODEL, safe='')}"
        f"&width={int(width)}&height={int(height)}"
    )


def _clean_addressing(text: str) -> str:
    value = (text or "").strip()
    value = re.sub(r"^@\w+\s*[,!:;\-]?\s*", "", value, flags=re.I)
    value = re.sub(r"^(?:оптимист|бот)\s*[,!:;\-]?\s*", "", value, flags=re.I)
    return value.strip()


def context_mode(text: str, current_item: Optional[Dict[str, Any]] = None) -> str:
    """Return reset/followup/normal for adaptive dialogue memory."""
    cleaned = _clean_addressing(text).lower().strip()
    if any(pattern.fullmatch(cleaned) for pattern in _RESET_PATTERNS):
        return "reset"
    if current_item and current_item.get("reply_to_user_id"):
        return "followup"
    words = re.findall(r"[а-яёa-z0-9]+", cleaned, flags=re.I)
    if _FOLLOWUP_RE.search(cleaned):
        return "followup"
    if len(words) <= 5 and any(token in cleaned for token in ["это", "он", "она", "они", "там", "тогда"]):
        return "followup"
    return "normal"


def normalize_draw_text(text: str) -> Optional[str]:
    """Strip optional bot addressing and return text beginning at the draw verb."""
    match = _DRAW_RE.search(text or "")
    if not match:
        return None
    return (text or "")[match.start("cmd"):].strip()


def build_smart_context(messages: List[Dict[str, Any]], max_chars: int = SMART_CONTEXT_MAX_CHARS) -> str:
    lines: List[str] = []
    used = 0
    for item in reversed(messages):
        text = (item.get("text") or "").replace("\n", " ").strip()
        if not text:
            continue
        author = (item.get("user") or item.get("username") or "участник").strip()
        reply_to = (item.get("reply_to_user") or "").strip()
        prefix = f"{author} → {reply_to}" if reply_to else author
        line = f"{prefix}: {text[:1000]}"
        cost = len(line) + 1
        if lines and used + cost > max_chars:
            break
        lines.append(line)
        used += cost
    lines.reverse()
    return "\n".join(lines) if lines else "Контекста нет."


def _select_context(prior: List[Dict[str, Any]], mode: str) -> List[Dict[str, Any]]:
    if mode == "reset":
        return []
    if mode == "followup":
        return prior[-14:]
    return prior[-7:]


def _fallback_response(user_name: str, user_text: str, mood_key: str) -> str:
    clean = _clean_addressing(user_text).lower()
    prefix = f"@{user_name}"
    if re.search(r"\bкак\s+(?:ты|дела)\b", clean):
        return f"{prefix} Отлично 😄 Живой, бодрый и снова в строю."
    if any(word in clean for word in ["привет", "здравств", "хай", "hello"]):
        return f"{prefix} Привет! Я на месте 😄"
    if any(phrase in clean for phrase in ["жив", "ты тут", "на месте"]):
        return f"{prefix} Ага, жив 😄 И уже нормально соображаю."
    if mood_key == "pessimist":
        return f"{prefix} Я тут, но AI-провайдер сейчас не ответил. Лучше повтори через пару секунд."
    return f"{prefix} Я на месте. AI-провайдер сейчас не дал ответ — повтори через пару секунд."


async def smart_get_llm_response(app, user_text: str, chat_id: int, user_name: str) -> str:
    cid = str(chat_id)
    settings = app.chat_settings[cid]
    mood_key = settings.get("mood", "optimist")

    if mood_key == "investor_genius" and _ORIGINAL_GET_LLM_RESPONSE is not None:
        return await _ORIGINAL_GET_LLM_RESPONSE(user_text, chat_id, user_name)

    mood = app.MOODS.get(mood_key, app.MOODS["optimist"])
    length = app.RESPONSE_LENGTHS.get(
        settings.get("response_length", "medium"),
        app.RESPONSE_LENGTHS["medium"],
    )
    allow_prof = settings.get("allow_profanity", False)
    recent = app.get_recent_messages(chat_id, limit=SMART_CONTEXT_MAX_MESSAGES)
    current_item = recent[-1] if recent else None
    prior = recent[:-1] if recent else []
    mode = context_mode(user_text, current_item)
    selected = _select_context(prior, mode)
    context = build_smart_context(selected)
    cleaned = app.clean_user_text_for_llm(user_text)
    prof_rule = (
        "Мат можно использовать умеренно, только если он действительно уместен."
        if allow_prof
        else "Мат, грубость и оскорбления запрещены."
    )

    mode_rule = {
        "reset": (
            "Это самостоятельная реплика или новая тема. НЕ продолжай прошлую тему и не упоминай старый контекст. "
            "На приветствия, 'как ты?' и подобный small talk отвечай естественно, коротко и по-человечески — без советов и планов."
        ),
        "followup": (
            "Это продолжение разговора. Используй ближайший контекст, чтобы точно восстановить, к чему относятся местоимения, "
            "короткие вопросы и фразы вроде 'почему?', 'а если?', 'и что?'."
        ),
        "normal": (
            "Это обычная реплика. История — только справка: используй её лишь когда она прямо помогает понять текущий смысл. "
            "Если текущая реплика начинает новую тему, игнорируй старую историю."
        ),
    }[mode]

    system_prompt = (
        f"{mood['prompt']}\n"
        f"{length['rule']}\n"
        f"{prof_rule}\n"
        "Ты умный живой участник Telegram-чата, а не шаблонный помощник.\n"
        f"Контекстный режим: {mode}. {mode_rule}\n"
        "Главное — понять смысл текущей реплики. Не цепляйся за прошлую тему только потому, что она есть в истории.\n"
        "Ответ должен быть логичным, конкретным и естественным. Не добавляй мотивационную воду, лишние советы, планы или объяснения, если их не просили.\n"
        "Не выдумывай факты. Не обещай сделать то, чего бот в этом обработчике фактически не делает.\n"
        f"Начинай ответ с @{user_name}. Не повторяй дословно сообщение пользователя и не пиши 'ты спросил' или 'по поводу'.\n\n"
        f"Релевантная история:\n{context}"
    )

    temperature = 0.68 if mood_key == "humor" else AI_RESPONSE_TEMPERATURE
    answer = await app.ask_llm(
        system_prompt,
        cleaned,
        length["max_tokens"],
        temperature=temperature,
    )
    if answer:
        return answer
    return _fallback_response(user_name, user_text, mood_key)


async def _download_image(
    session: aiohttp.ClientSession,
    url: str,
    headers: Optional[Dict[str, str]] = None,
    *,
    max_bytes: int = MAX_GENERATED_IMAGE_BYTES,
) -> Optional[bytes]:
    """Download a bounded, verified image; validate every redirect before following it."""
    current_url = str(url or "").strip()
    if not is_safe_public_image_url(current_url):
        _set_image_diag("image-download", "rejected unsafe or non-HTTPS image URL")
        return None

    for redirect_number in range(4):
        try:
            async with session.get(
                current_url,
                headers=headers or {},
                timeout=aiohttp.ClientTimeout(total=90),
                allow_redirects=False,
            ) as resp:
                if resp.status in {301, 302, 303, 307, 308}:
                    location = resp.headers.get("Location")
                    if not location:
                        _set_image_diag("image-download", "redirect has no Location header")
                        return None
                    next_url = urllib.parse.urljoin(current_url, location)
                    if not is_safe_public_image_url(next_url):
                        _set_image_diag("image-download", "rejected unsafe or non-HTTPS redirect")
                        return None
                    if redirect_number >= 3:
                        _set_image_diag("image-download", "too many redirects")
                        return None
                    current_url = next_url
                    continue

                final_url = str(getattr(resp, "url", current_url) or current_url)
                if not is_safe_public_image_url(final_url):
                    _set_image_diag("image-download", "response URL is unsafe or non-HTTPS")
                    return None
                if resp.status != 200:
                    _set_image_diag("image-download", f"HTTP {resp.status}")
                    return None

                declared = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if not declared.startswith("image/"):
                    _set_image_diag("image-download", f"unexpected content type: {declared or 'missing'}")
                    return None
                content_length = resp.headers.get("Content-Length")
                if content_length:
                    try:
                        if int(content_length) > max_bytes:
                            _set_image_diag("image-download", f"image too large: {content_length} bytes")
                            return None
                    except ValueError:
                        pass
                raw = await resp.content.read(max_bytes + 1)
                valid, _mime, error = validate_image_bytes(
                    raw, max_bytes=max_bytes, declared_mime=declared
                )
                if valid:
                    return valid
                _set_image_diag("image-download", error)
                return None
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _set_image_diag("image-download", str(exc))
            return None

    _set_image_diag("image-download", "too many redirects")
    return None


async def gemini_generate_image_bytes(
    app,
    prompt: str,
    style: str = "",
    *,
    reference_image: Optional[bytes] = None,
    reference_mime: Optional[str] = None,
) -> Optional[bytes]:
    """Generate an image or edit a supplied reference with Gemini's image model."""
    api_key = getattr(app, "GEMINI_API_KEY", None)
    if not api_key:
        _set_image_diag("Gemini Image", "GEMINI_API_KEY is not configured")
        return None
    if not IMAGE_ALLOW_PAID_GEMINI:
        _set_image_diag(
            "Gemini Image",
            "paid image calls are disabled; set IMAGE_ALLOW_PAID_GEMINI=1 after reviewing Google pricing",
        )
        return None

    model = (getattr(app, "GEMINI_IMAGE_MODEL", "") or "gemini-3.1-flash-image").strip()
    candidates = []
    for candidate in (model, "gemini-3.1-flash-image"):
        if candidate and candidate not in candidates:
            candidates.append(candidate)

    if reference_image is not None:
        valid_ref, detected_mime, error = validate_image_bytes(
            reference_image,
            max_bytes=MAX_REFERENCE_IMAGE_BYTES,
            declared_mime=reference_mime,
        )
        if not valid_ref:
            _set_image_diag("Gemini Image edit", error)
            return None
        reference_image = valid_ref
        reference_mime = detected_mime
        full_prompt = build_reference_edit_prompt(prompt, style)
    else:
        style_text = style or "high quality, detailed"
        aspect_ratio = extract_aspect_ratio(prompt)
        composition = (
            f"Use an aspect ratio of {aspect_ratio}."
            if aspect_ratio else
            "Use a square composition."
        )
        full_prompt = (
            f"Create one image from this prompt: {prompt}. "
            f"Visual style: {style_text}. {composition} High quality; "
            "no text unless explicitly requested."
        )

    parts = [{"text": full_prompt}]
    if reference_image is not None:
        parts.append({
            "inline_data": {
                "mime_type": reference_mime or "image/jpeg",
                "data": base64.b64encode(reference_image).decode("ascii"),
            }
        })

    generation_config = {"responseModalities": ["TEXT", "IMAGE"]}
    requested_ratio = extract_aspect_ratio(prompt)
    if requested_ratio:
        generation_config["imageConfig"] = {"aspectRatio": requested_ratio}
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": generation_config,
    }

    try:
        async with aiohttp.ClientSession(connector=create_public_https_connector()) as session:
            for candidate in candidates:
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"{urllib.parse.quote(candidate, safe='')}:generateContent"
                )
                try:
                    async with session.post(
                        url,
                        headers={
                            "x-goog-api-key": str(api_key),
                            "Content-Type": "application/json",
                        },
                        json=payload,
                        timeout=aiohttp.ClientTimeout(total=IMAGE_GENERATION_TIMEOUT_SECONDS, connect=8),
                    ) as resp:
                        raw = await resp.content.read(MAX_GENERATED_IMAGE_BYTES * 2 + 1)
                        if resp.status != 200:
                            detail = raw[:240].decode("utf-8", errors="replace")
                            _set_image_diag(f"Gemini/{candidate}", f"HTTP {resp.status}: {detail}")
                            app.logger.warning("Gemini image %s status %s: %s", candidate, resp.status, detail)
                            continue
                        if len(raw) > MAX_GENERATED_IMAGE_BYTES * 2:
                            _set_image_diag(f"Gemini/{candidate}", "response JSON exceeds safety limit")
                            continue
                        try:
                            data = json.loads(raw.decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            _set_image_diag(f"Gemini/{candidate}", "invalid JSON response")
                            continue

                    candidates_data = data.get("candidates") or []
                    found_image = False
                    for candidate_data in candidates_data:
                        content = candidate_data.get("content") or {}
                        for part in content.get("parts") or []:
                            inline_data = part.get("inlineData") or part.get("inline_data")
                            if not isinstance(inline_data, dict):
                                continue
                            encoded = inline_data.get("data")
                            if not encoded:
                                continue
                            decoded, mime, error = decode_base64_image(
                                str(encoded), max_bytes=MAX_GENERATED_IMAGE_BYTES
                            )
                            if decoded:
                                _set_image_diag(f"Gemini/{candidate}")
                                return decoded
                            found_image = True
                            _set_image_diag(f"Gemini/{candidate}", error)
                    if not found_image:
                        feedback = data.get("promptFeedback") or {}
                        _set_image_diag(
                            f"Gemini/{candidate}",
                            str(feedback.get("blockReason") or "response contains no valid image"),
                        )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    _set_image_diag(f"Gemini/{candidate}", str(exc))
                    app.logger.warning("Gemini image %s error: %s", candidate, exc)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _set_image_diag("Gemini Image", str(exc))
        app.logger.warning("Gemini image client error: %s", exc)
    return None


async def pixazo_generate_image_bytes(app, prompt: str, style: str = "") -> Optional[bytes]:
    if not app.PIXAZO_API_KEY:
        return None
    width, height = image_dimensions_for_prompt(prompt)
    final_prompt = f"{prompt}, {style or 'high quality'}"
    headers = {
        "Content-Type": "application/json",
        "Cache-Control": "no-cache",
        "Ocp-Apim-Subscription-Key": app.PIXAZO_API_KEY,
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                app.PIXAZO_ENDPOINT,
                json=_pixazo_payload(final_prompt, width, height),
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=app.PIXAZO_TIMEOUT_SECONDS),
            ) as resp:
                raw = await resp.content.read(MAX_GENERATED_IMAGE_BYTES * 2 + 1)
                content_type = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if len(raw) > MAX_GENERATED_IMAGE_BYTES * 2:
                    _set_image_diag("Pixazo", "response exceeds safety limit")
                    return None
                if resp.status != 200:
                    _set_image_diag("Pixazo", f"HTTP {resp.status}")
                    app.logger.warning("Pixazo image status %s: %r", resp.status, raw[:300])
                    return None
                if content_type.startswith("image/"):
                    valid, _mime, error = validate_image_bytes(
                        raw, max_bytes=MAX_GENERATED_IMAGE_BYTES, declared_mime=content_type
                    )
                    if valid:
                        _set_image_diag(f"Pixazo/{app.PIXAZO_MODEL}")
                        return valid
                    _set_image_diag("Pixazo", error)
                    return None
                try:
                    data = json.loads(raw.decode("utf-8", errors="ignore"))
                except Exception:
                    _set_image_diag("Pixazo", "invalid JSON response")
                    return None
                url = app.find_first_url(data)
                if not url:
                    _set_image_diag("Pixazo", "response without image URL")
                    return None
                image = await _download_image(session, url)
                if image:
                    _set_image_diag(f"Pixazo/{app.PIXAZO_MODEL}")
                    return image
                _set_image_diag("Pixazo", "could not download output image")
    except Exception as exc:
        _set_image_diag("Pixazo", str(exc))
        app.logger.warning("Pixazo image hotfix error: %s", exc)
    return None


async def huggingface_generate_image_bytes(app, prompt: str, style: str = "") -> Optional[bytes]:
    """Bounded Hugging Face Inference Providers text-to-image request."""
    token = getattr(app, "HF_TOKEN", None)
    if not token:
        return None
    model = getattr(app, "HF_IMAGE_MODEL", "black-forest-labs/FLUX.1-schnell")
    template = getattr(
        app,
        "HF_IMAGE_ENDPOINT",
        "https://router.huggingface.co/hf-inference/models/{model}",
    )
    endpoint = template.format(model=urllib.parse.quote(model, safe=""))
    width, height = image_dimensions_for_prompt(prompt)
    is_schnell = "schnell" in str(model).lower()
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
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "image/png",
    }
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                endpoint,
                json=payload,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=120, connect=8),
            ) as resp:
                raw = await resp.content.read(MAX_GENERATED_IMAGE_BYTES * 2 + 1)
                content_type = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if len(raw) > MAX_GENERATED_IMAGE_BYTES * 2:
                    _set_image_diag(f"HuggingFace/{model}", "response exceeds safety limit")
                    return None
                if resp.status == 200 and content_type.startswith("image/"):
                    valid, _mime, error = validate_image_bytes(
                        raw, max_bytes=MAX_GENERATED_IMAGE_BYTES, declared_mime=content_type
                    )
                    if valid:
                        _set_image_diag(f"HuggingFace/{model}")
                        return valid
                    _set_image_diag(f"HuggingFace/{model}", error)
                    return None
                if resp.status == 200:
                    try:
                        data = json.loads(raw.decode("utf-8", errors="ignore"))
                    except Exception:
                        data = {}
                    url = app.find_first_url(data)
                    if url:
                        image = await _download_image(session, url)
                        if image:
                            _set_image_diag(f"HuggingFace/{model}")
                            return image
                    encoded = app.find_first_base64(data)
                    if encoded:
                        image, _mime, error = decode_base64_image(
                            encoded, max_bytes=MAX_GENERATED_IMAGE_BYTES
                        )
                        if image:
                            _set_image_diag(f"HuggingFace/{model}")
                            return image
                        _set_image_diag(f"HuggingFace/{model}", error)
                detail = raw[:240].decode("utf-8", errors="replace")
                _set_image_diag(f"HuggingFace/{model}", f"HTTP {resp.status}: {detail}")
                app.logger.warning("Hugging Face image status %s: %s", resp.status, detail)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _set_image_diag(f"HuggingFace/{model}", str(exc))
        app.logger.warning("Hugging Face image error: %s", exc)
    return None


async def pollinations_generate_image_bytes(app, prompt: str, style: str = "") -> Optional[bytes]:
    if not POLLINATIONS_API_KEY:
        return None
    full_prompt = f"{prompt}, {style or 'high quality, detailed'}"
    width, height = image_dimensions_for_prompt(prompt)
    url = _pollinations_url(full_prompt, width, height)
    headers = {"Authorization": f"Bearer {POLLINATIONS_API_KEY}"}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=120)) as resp:
                raw = await resp.content.read(MAX_GENERATED_IMAGE_BYTES + 1)
                content_type = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if resp.status == 200 and content_type.startswith("image/"):
                    valid, _mime, error = validate_image_bytes(
                        raw, max_bytes=MAX_GENERATED_IMAGE_BYTES, declared_mime=content_type
                    )
                    if valid:
                        _set_image_diag(f"Pollinations/{POLLINATIONS_IMAGE_MODEL}")
                        return valid
                    _set_image_diag("Pollinations", error)
                    return None
                body = raw[:220].decode("utf-8", errors="ignore")
                _set_image_diag("Pollinations", f"HTTP {resp.status}: {body}")
                app.logger.warning("Pollinations image status %s: %r", resp.status, raw[:300])
    except Exception as exc:
        _set_image_diag("Pollinations", str(exc))
        app.logger.warning("Pollinations image error: %s", exc)
    return None


def _configured_provider_order(app) -> List[str]:
    """Honor IMAGE_PROVIDER and IMAGE_FALLBACK_PROVIDER instead of silently ignoring them."""
    ordered: List[str] = []
    for chunk in (
        getattr(app, "IMAGE_PROVIDER", "pixazo,gemini,pollinations"),
        getattr(app, "IMAGE_FALLBACK_PROVIDER", "huggingface,horde"),
    ):
        for value in str(chunk or "").split(","):
            provider = value.strip().lower()
            if provider and provider not in ordered:
                ordered.append(provider)

    return ordered


def _provider_is_configured(app, provider: str) -> bool:
    if provider in {"pixazo", "pixazo-flux", "flux-schnell", "sdxl"}:
        return bool(getattr(app, "PIXAZO_API_KEY", None))
    if provider in {"gemini", "nano", "nanobanana", "nano-banana"}:
        return bool(getattr(app, "GEMINI_API_KEY", None)) and IMAGE_ALLOW_PAID_GEMINI
    if provider in {"huggingface", "hf", "hf-inference", "hf_flux"}:
        return bool(getattr(app, "HF_TOKEN", None))
    if provider in {"pollinations", "pollination", "flux", "sd", "stable-diffusion"}:
        return bool(POLLINATIONS_API_KEY)
    if provider in {"horde", "ai_horde", "stablehorde", "stable-horde"}:
        return True
    return False


async def _generate_image_unlimited(
    app,
    prompt: str,
    style: str = "",
    sticker_mode: bool = False,
    *,
    reference_image: Optional[bytes] = None,
    reference_mime: Optional[str] = None,
) -> Tuple[Optional[bytes], Optional[str], str]:
    """Generate or edit an image. Reference edits never silently drop the reference."""
    if reference_image is not None:
        if not getattr(app, "GEMINI_API_KEY", None):
            _set_image_diag("Gemini Image edit", "reference editing requires GEMINI_API_KEY")
            return None, None, "Gemini Image edit unavailable"
        if not IMAGE_ALLOW_PAID_GEMINI:
            _set_image_diag(
                "Gemini Image edit",
                "paid image calls are disabled; set IMAGE_ALLOW_PAID_GEMINI=1 after reviewing Google pricing",
            )
            return None, None, "Gemini Image edit disabled (paid provider opt-in required)"
        image = await gemini_generate_image_bytes(
            app,
            prompt,
            style,
            reference_image=reference_image,
            reference_mime=reference_mime,
        )
        if image:
            return image, None, f"Gemini edit/{getattr(app, 'GEMINI_IMAGE_MODEL', 'gemini-3.1-flash-image')}"
        return None, None, "Gemini Image edit"

    requested_ratio = extract_aspect_ratio(prompt)
    try:
        improved_prompt = await app.enhance_image_prompt(prompt, style, sticker_mode)
        if not improved_prompt or not str(improved_prompt).strip():
            improved_prompt = prompt
        if requested_ratio and not extract_aspect_ratio(improved_prompt):
            improved_prompt = f"{improved_prompt}. Compose in {requested_ratio} aspect ratio."
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _set_image_diag("prompt-enhancement", str(exc))
        app.logger.warning("Image prompt enhancement failed; using original prompt: %s", exc)
        improved_prompt = prompt

    providers = [
        p for p in _configured_provider_order(app)
        if _provider_is_configured(app, p)
    ]
    app.logger.info("Image providers order (configured only): %s", providers)

    for provider in providers:
        try:
            image = None
            provider_name = provider
            if provider in {"pixazo", "pixazo-flux", "flux-schnell", "sdxl"}:
                image = await pixazo_generate_image_bytes(app, improved_prompt, style)
                provider_name = f"Pixazo/{getattr(app, 'PIXAZO_MODEL', 'configured')}"
            elif provider in {"gemini", "nano", "nanobanana", "nano-banana"}:
                image = await gemini_generate_image_bytes(app, improved_prompt, style)
                provider_name = f"Gemini/{getattr(app, 'GEMINI_IMAGE_MODEL', 'gemini-3.1-flash-image')}"
            elif provider in {"huggingface", "hf", "hf-inference", "hf_flux"}:
                image = await app.huggingface_generate_image_bytes(improved_prompt, style)
                provider_name = f"HuggingFace/{getattr(app, 'HF_IMAGE_MODEL', 'configured')}"
            elif provider in {"pollinations", "pollination", "flux", "sd", "stable-diffusion"}:
                image = await pollinations_generate_image_bytes(app, improved_prompt, style)
                provider_name = f"Pollinations/{POLLINATIONS_IMAGE_MODEL}"
            elif provider in {"horde", "ai_horde", "stablehorde", "stable-horde"}:
                width, height = image_dimensions_for_prompt(improved_prompt)
                image = await app.ai_horde_generate_image_bytes(
                    improved_prompt, style, width=width, height=height
                )
                provider_name = f"AI Horde/{getattr(app, 'AI_HORDE_MODEL', 'default')}"
            if not image:
                continue
            valid, _mime, validation_error = validate_image_bytes(
                image, max_bytes=MAX_GENERATED_IMAGE_BYTES
            )
            if not valid:
                _set_image_diag(provider_name, validation_error)
                app.logger.warning("Rejected image from %s: %s", provider_name, validation_error)
                continue
            _set_image_diag(provider_name)
            return valid, None, provider_name
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _set_image_diag(provider, str(exc))
            app.logger.warning("Image provider %s failed: %s", provider, exc)

    if not providers:
        _set_image_diag("none", "no image provider has credentials or is enabled")
    elif not IMAGE_DIAGNOSTICS.get("last_error"):
        _set_image_diag("none", "all configured image providers failed")
    return None, None, "none"


async def generate_image(
    app,
    prompt: str,
    style: str = "",
    sticker_mode: bool = False,
    *,
    reference_image: Optional[bytes] = None,
    reference_mime: Optional[str] = None,
) -> Tuple[Optional[bytes], Optional[str], str]:
    """Fairly queue image jobs and bound external-provider concurrency."""
    global _IMAGE_SEMAPHORE, _IMAGE_ACTIVE, _IMAGE_WAITING
    if _IMAGE_SEMAPHORE is None:
        _IMAGE_SEMAPHORE = asyncio.Semaphore(IMAGE_MAX_CONCURRENT)
    semaphore = _IMAGE_SEMAPHORE
    _IMAGE_WAITING += 1
    acquired = False
    try:
        await semaphore.acquire()
        acquired = True
        _IMAGE_WAITING = max(0, _IMAGE_WAITING - 1)
        _IMAGE_ACTIVE += 1
        try:
            return await _generate_image_unlimited(
                app,
                prompt,
                style,
                sticker_mode,
                reference_image=reference_image,
                reference_mime=reference_mime,
            )
        finally:
            _IMAGE_ACTIVE = max(0, _IMAGE_ACTIVE - 1)
            semaphore.release()
    finally:
        if not acquired:
            _IMAGE_WAITING = max(0, _IMAGE_WAITING - 1)


def _telegram_html_from_llm(text: str) -> str:
    escaped = html.escape((text or "").strip())
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped, flags=re.S)
    escaped = re.sub(r"(?m)^#{1,4}\s*", "", escaped)
    return escaped


def _recent_messages_for_hours(app, chat_id: int, hours: int) -> List[Dict[str, Any]]:
    cutoff = time.time() - hours * 3600
    messages = app.chat_stats[str(chat_id)].get("messages", [])
    return [m for m in messages if float(m.get("ts", 0)) >= cutoff]


def _is_image_reference_message(message: Any) -> bool:
    if message is None:
        return False
    if getattr(message, "photo", None):
        return True
    document = getattr(message, "document", None)
    return bool(document and str(getattr(document, "mime_type", "") or "").lower().startswith("image/"))


class _ReferenceImageTooLarge(ValueError):
    pass


class _BoundedImageBuffer(io.BytesIO):
    """BytesIO destination that refuses a Telegram download beyond the cap."""
    def __init__(self, max_bytes: int):
        super().__init__()
        self.max_bytes = max(1, int(max_bytes))

    def write(self, data):
        if self.tell() + len(data) > self.max_bytes:
            raise _ReferenceImageTooLarge("reference image exceeds download cap")
        return super().write(data)


async def _download_reference_image(app, message: types.Message):
    """Return (bytes, MIME, error); only explicit attached/replied images are used."""
    target = message if _is_image_reference_message(message) else getattr(message, "reply_to_message", None)
    if not _is_image_reference_message(target):
        return None, None, ""

    photo_sizes = getattr(target, "photo", None) or []
    document = getattr(target, "document", None)
    if photo_sizes:
        source = max(photo_sizes, key=lambda item: int(getattr(item, "file_size", 0) or 0))
        file_id = source.file_id
        known_size = int(getattr(source, "file_size", 0) or 0)
        declared_mime = None
    elif document:
        file_id = document.file_id
        known_size = int(getattr(document, "file_size", 0) or 0)
        declared_mime = getattr(document, "mime_type", None)
    else:
        return None, None, ""

    if known_size and known_size > MAX_REFERENCE_IMAGE_BYTES:
        return None, None, "Исходное изображение больше 10 МБ. Отправь его как обычное фото или файл меньшего размера."

    try:
        file_info = await app.bot.get_file(file_id)
        server_size = int(getattr(file_info, "file_size", 0) or 0)
        if server_size and server_size > MAX_REFERENCE_IMAGE_BYTES:
            return None, None, "Исходное изображение больше 10 МБ. Отправь файл меньшего размера."
        file_path = getattr(file_info, "file_path", None)
        if not file_path:
            return None, None, "Telegram не вернул путь к исходному изображению."
        buffer = _BoundedImageBuffer(MAX_REFERENCE_IMAGE_BYTES)
        await app.bot.download_file(file_path, destination=buffer)
        raw = buffer.getvalue()
        valid, mime, error = validate_image_bytes(
            raw,
            max_bytes=MAX_REFERENCE_IMAGE_BYTES,
            declared_mime=declared_mime,
        )
        if not valid:
            return None, None, f"Не удалось прочитать исходное изображение: {error}."
        return valid, mime, ""
    except asyncio.CancelledError:
        raise
    except _ReferenceImageTooLarge:
        return None, None, "Исходное изображение больше 10 МБ. Отправь фото меньшего размера."
    except Exception as exc:
        app.logger.warning("Reference image download failed: %s", exc)
        return None, None, "Не получилось скачать исходное фото из Telegram. Попробуй отправить его ещё раз."


def build_runtime_router(app) -> Router:
    router = Router(name="optimist_runtime_intents")

    async def _handle_draw(message: types.Message):
        raw_text = message.text or message.caption or ""
        normalized = normalize_draw_text(raw_text)
        if not normalized:
            return
        prompt, style, sticker_mode = app.parse_draw_prompt(normalized)
        if not prompt or len(prompt) < 2:
            await message.reply("🖼️ Что нарисовать? Например: <code>Оптимист, нарисуй кота в киберпанке</code>")
            return

        reference_image, reference_mime, reference_error = await _download_reference_image(app, message)
        if reference_error:
            await message.reply(f"⚠️ {html.escape(reference_error)}")
            return

        is_edit = reference_image is not None
        status_text = (
            f"🪄 Редактирую фото: <b>{html.escape(prompt)}</b>"
            if is_edit else
            f"🎨 Рисую: <b>{html.escape(prompt)}</b>"
        )
        status = await message.reply(status_text)

        try:
            image_bytes, image_url, provider = await asyncio.wait_for(
                app.generate_image(
                    prompt,
                    style,
                    sticker_mode=sticker_mode,
                    reference_image=reference_image,
                    reference_mime=reference_mime,
                ),
                timeout=IMAGE_GENERATION_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            _set_image_diag("image-generation", f"overall timeout after {IMAGE_GENERATION_TIMEOUT_SECONDS}s")
            image_bytes, image_url, provider = None, None, "timeout"
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _set_image_diag("image-generation", str(exc))
            app.logger.exception("Image generation failed")
            image_bytes, image_url, provider = None, None, "error"

        caption = f"✨ {html.escape(prompt)}\n<i>{html.escape(provider)}</i>"
        sent = False
        if image_bytes:
            try:
                filename = image_filename(image_bytes)
                upload = BufferedInputFile(image_bytes, filename=filename)
                mime = validate_image_bytes(image_bytes)[1]
                if len(image_bytes) > 9 * 1024 * 1024 or mime not in {"image/jpeg", "image/png"}:
                    await app.bot.send_document(message.chat.id, upload, caption=caption)
                else:
                    await app.bot.send_photo(message.chat.id, upload, caption=caption)
                sent = True
            except Exception as exc:
                app.logger.warning("Image send_photo failed; trying document upload: %s", exc)
                try:
                    upload = BufferedInputFile(image_bytes, filename=image_filename(image_bytes))
                    await app.bot.send_document(message.chat.id, upload, caption=caption)
                    sent = True
                except Exception as document_exc:
                    app.logger.warning("Image send_document failed: %s", document_exc)

        if not sent and image_url:
            try:
                await app.bot.send_photo(message.chat.id, image_url, caption=caption)
                sent = True
            except Exception as exc:
                app.logger.warning("Image URL send error: %s", exc)

        if sent:
            try:
                await status.delete()
            except Exception:
                pass
            return

        diagnostic = html.escape(image_diag_text())
        if is_edit and not getattr(app, "GEMINI_API_KEY", None):
            failure = (
                "⚠️ Для редактирования исходного фото нужна настроенная Gemini Image API. "
                "Я не буду незаметно игнорировать фото и выдавать обычную генерацию за редактирование."
            )
        elif is_edit and not IMAGE_ALLOW_PAID_GEMINI:
            failure = (
                "💳 Редактирование фото через Gemini Image платное и сейчас отключено по умолчанию. "
                "Запрос не был отправлен в платную модель. Владелец бота может отдельно включить "
                "<code>IMAGE_ALLOW_PAID_GEMINI=1</code> после проверки тарифа. "
                "Я не буду подменять редактирование обычной генерацией."
            )
        else:
            failure = (
                "😔 Не получилось получить или отправить изображение. "
                f"Последняя диагностика: <code>{diagnostic}</code>. "
                "Попробуй ещё раз или проверь /status."
            )
        try:
            await status.edit_text(failure)
        except Exception:
            await message.reply(failure)

    @router.message(F.text.func(lambda text: bool(normalize_draw_text(text or ""))))
    async def natural_draw_text(message: types.Message):
        await _handle_draw(message)

    @router.message(F.caption.func(lambda text: bool(normalize_draw_text(text or ""))))
    async def natural_draw_caption(message: types.Message):
        await _handle_draw(message)

    @router.message(Command("missed", "catchup"))
    async def clean_missed(message: types.Message):
        parts = (message.text or "").split()
        hours = 8
        if len(parts) > 1:
            try:
                hours = max(1, min(int(parts[1]), 168))
            except ValueError:
                await message.reply("Используй: <code>/missed 8</code> — число часов от 1 до 168.")
                return
        messages = _recent_messages_for_hours(app, message.chat.id, hours)
        if not messages:
            await message.reply(f"😴 За последние {hours} ч. сообщений для сводки нет.")
            return
        if len(messages) < 3:
            authors = Counter((m.get("user") or m.get("username") or "Участник") for m in messages)
            names = ", ".join(f"{html.escape(name)} — {count}" for name, count in authors.most_common(3))
            await message.reply(
                f"📰 <b>Что я пропустил за {hours} ч.</b>\n\n💬 Сообщений: <b>{len(messages)}</b>\n👥 {names}"
            )
            return

        transcript = "\n".join(
            f"{m.get('user') or m.get('username') or 'Участник'}: {(m.get('text') or '').replace(chr(10), ' ')[:500]}"
            for m in messages[-160:]
            if (m.get("text") or "").strip()
        )[-24000:]
        system = (
            "Ты ведущий Telegram-группы. Сделай короткий фактический catch-up. Не выдумывай. "
            "Не используй Markdown-звёздочки, Markdown-заголовки или кодовые блоки; верни обычный текст с эмодзи и переносами строк."
        )
        prompt = (
            "Структура: Главная тема; яркий/смешной момент, если был; спор или напряжение, если было; "
            "самый заметный участник и почему; короткий финал в стиле Оптимиста.\n\nСООБЩЕНИЯ:\n" + transcript
        )
        status = await message.reply(f"📰 Собираю, что ты пропустил за <b>{hours} ч.</b>...")
        result = await app.ask_llm(system, prompt, max_tokens=600, temperature=0.45)
        if result:
            final_text = f"📰 <b>Что я пропустил за {hours} ч.</b>\n\n{_telegram_html_from_llm(result)}"
        else:
            final_text = f"📰 <b>Что я пропустил за {hours} ч.</b>\n\nAI сейчас не ответил, но сохранено сообщений: <b>{len(messages)}</b>."
        try:
            await status.edit_text(final_text)
        except Exception:
            await message.reply(final_text)

    return router


def install(app) -> None:
    """Patch runtime lookup points and register intent handlers before the legacy router."""
    global _ORIGINAL_GET_LLM_RESPONSE, _RUNTIME_ROUTER_INSTALLED
    if _ORIGINAL_GET_LLM_RESPONSE is None:
        _ORIGINAL_GET_LLM_RESPONSE = app.get_llm_response

    async def _smart(user_text: str, chat_id: int, user_name: str) -> str:
        return await smart_get_llm_response(app, user_text, chat_id, user_name)

    async def _image(
        prompt: str,
        style: str = "",
        sticker_mode: bool = False,
        reference_image: Optional[bytes] = None,
        reference_mime: Optional[str] = None,
    ):
        return await generate_image(
            app,
            prompt,
            style,
            sticker_mode,
            reference_image=reference_image,
            reference_mime=reference_mime,
        )

    async def _gemini_image(
        prompt: str,
        style: str = "",
        reference_image: Optional[bytes] = None,
        reference_mime: Optional[str] = None,
    ):
        return await gemini_generate_image_bytes(
            app,
            prompt,
            style,
            reference_image=reference_image,
            reference_mime=reference_mime,
        )

    async def _huggingface_image(prompt: str, style: str = ""):
        return await huggingface_generate_image_bytes(app, prompt, style)

    app.get_llm_response = _smart
    app.generate_image = _image
    app.gemini_generate_image_bytes = _gemini_image
    app.huggingface_generate_image_bytes = _huggingface_image

    if not _RUNTIME_ROUTER_INSTALLED:
        app.dp.include_router(build_runtime_router(app))
        _RUNTIME_ROUTER_INSTALLED = True

    app.logger.info(
        "🧠 AI hotfix installed: adaptive context temp=%.2f max=%s; natural draw intents ON; image providers Pixazo/Gemini/HF/Pollinations/Horde",
        AI_RESPONSE_TEMPERATURE,
        SMART_CONTEXT_MAX_MESSAGES,
    )
