#!/usr/bin/env python3
"""Current AI model routing and safe provider health checks for Optimist Bot."""

import os
from typing import Any, Dict

import aiohttp


CURRENT_GROQ_MODEL = os.getenv("OPTIMIST_GROQ_MODEL", "openai/gpt-oss-120b").strip() or "openai/gpt-oss-120b"
CURRENT_GROQ_FAST_MODEL = os.getenv("OPTIMIST_GROQ_FAST_MODEL", "openai/gpt-oss-20b").strip() or "openai/gpt-oss-20b"
CURRENT_OPENROUTER_REASONING_MODEL = os.getenv(
    "OPTIMIST_OPENROUTER_REASONING_MODEL", "deepseek/deepseek-r1-0528:free"
).strip() or "deepseek/deepseek-r1-0528:free"
CURRENT_GEMINI_MODEL = os.getenv(
    "OPTIMIST_GEMINI_MODEL", "gemini-3.8-flash"
).strip() or "gemini-3.8-flash"
CURRENT_GEMINI_IMAGE_MODEL = os.getenv(
    "OPTIMIST_GEMINI_IMAGE_MODEL", "gemini-nano-banana-3"
).strip() or "gemini-nano-banana-3"

DEPRECATED_GROQ_MODELS = {
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
}
LEGACY_OPENROUTER_REASONING_MODELS = {
    "deepseek/deepseek-r1:free",
}
LEGACY_GEMINI_TEXT_MODELS = {
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-2.5-flash-lite",
}
LEGACY_GEMINI_IMAGE_MODELS = {
    "gemini-2.5-flash-image-preview",
    "gemini-2.5-flash-image",
    "gemini-3.1-flash-image-preview",
    "gemini-3.1-flash-image",
}


def install(app) -> None:
    """Migrate known stale model IDs while keeping explicit escape hatches."""
    allow_legacy = os.getenv("OPTIMIST_ALLOW_LEGACY_MODELS", "0").strip().lower() in {"1", "true", "yes", "on"}

    old_primary = getattr(app, "GROQ_MODEL", "")
    old_fast = getattr(app, "GROQ_FAST_MODEL", "")
    if not allow_legacy and old_primary in DEPRECATED_GROQ_MODELS:
        app.GROQ_MODEL = CURRENT_GROQ_MODEL
    if not allow_legacy and old_fast in DEPRECATED_GROQ_MODELS:
        app.GROQ_FAST_MODEL = CURRENT_GROQ_FAST_MODEL

    old_reasoning = getattr(app, "OPENROUTER_REASONING_MODEL", "")
    if not allow_legacy and old_reasoning in LEGACY_OPENROUTER_REASONING_MODELS:
        app.OPENROUTER_REASONING_MODEL = CURRENT_OPENROUTER_REASONING_MODEL

    old_gemini = getattr(app, "GEMINI_MODEL", "")
    if not allow_legacy and old_gemini in LEGACY_GEMINI_TEXT_MODELS:
        app.GEMINI_MODEL = CURRENT_GEMINI_MODEL

    old_image = getattr(app, "GEMINI_IMAGE_MODEL", "")
    if not allow_legacy and old_image in LEGACY_GEMINI_IMAGE_MODELS:
        app.GEMINI_IMAGE_MODEL = CURRENT_GEMINI_IMAGE_MODEL

    app.logger.info(
        "🤖 Optional fallback routing: Gemini=%s image=%s | OpenRouter reasoning=%s",
        getattr(app, "GEMINI_MODEL", "none"),
        getattr(app, "GEMINI_IMAGE_MODEL", "none"),
        getattr(app, "OPENROUTER_REASONING_MODEL", "none"),
    )


def effective_models(app) -> Dict[str, str]:
    return {
        "groq": str(getattr(app, "GROQ_MODEL", "none")),
        "groq_fast": str(getattr(app, "GROQ_FAST_MODEL", "none")),
        "gemini": str(getattr(app, "GEMINI_MODEL", "none")),
        "gemini_image": str(getattr(app, "GEMINI_IMAGE_MODEL", "none")),
        "openrouter": str(getattr(app, "OPENROUTER_MODEL", "none")),
        "openrouter_reasoning": str(getattr(app, "OPENROUTER_REASONING_MODEL", "none")),
    }


def mode_contract(app) -> Dict[str, str]:
    """Expose configured personalities for tests/status without changing them."""
    result: Dict[str, str] = {}
    for key, value in getattr(app, "MOODS", {}).items():
        result[str(key)] = str(value.get("name") or key)
    return result


async def _get(
    session: aiohttp.ClientSession,
    url: str,
    headers: Dict[str, str],
    *,
    max_chars: int = 500,
) -> tuple[int, str]:
    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=12)) as resp:
            text = await resp.text()
            return resp.status, text[:max(1, max_chars)]
    except Exception as exc:
        return 0, str(exc)[:240]


async def probe_apis(app) -> Dict[str, Dict[str, Any]]:
    """Lightweight provider checks. Never returns or logs secret values."""
    result: Dict[str, Dict[str, Any]] = {}
    async with aiohttp.ClientSession() as session:
        async def gemini_models_for_key(key: str | None) -> tuple[int | None, str]:
            if not key:
                return None, "key not configured"
            status, body = await _get(
                session,
                "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
                {"x-goog-api-key": str(key)},
                max_chars=1_000_000,
            )
            return status, body

        text_model = str(getattr(app, "GEMINI_MODEL", "")).strip()
        image_model = str(getattr(app, "GEMINI_IMAGE_MODEL", "")).strip()
        text_key = getattr(app, "GEMINI_API_KEY", None)
        image_key = getattr(app, "GEMINI_IMAGE_API_KEY", None)

        text_status, text_catalog = await gemini_models_for_key(text_key)
        result["Gemini Text"] = {
            "ok": text_status == 200 and bool(text_model) and text_model in text_catalog,
            "status": text_status,
            "detail": (
                text_model
                if text_status == 200 and text_model in text_catalog
                else (text_catalog[:120] or "text model unavailable")
            ),
        }

        # Nano Banana uses a separately billed image key. Do not infer access
        # from GEMINI_API_KEY, even when both keys happen to be identical.
        if image_key and image_key == text_key:
            image_status, image_catalog = text_status, text_catalog
        else:
            image_status, image_catalog = await gemini_models_for_key(image_key)
        result["Gemini Image"] = {
            "ok": image_status == 200 and bool(image_model) and image_model in image_catalog,
            "status": image_status,
            "detail": (
                image_model
                if image_status == 200 and image_model in image_catalog
                else (image_catalog[:120] or "image key not configured" if image_status is None else "image model unavailable")
            ),
        }

        # OpenRouter: current-key metadata validates a normal API key without a generation request.
        if getattr(app, "OPENROUTER_API_KEY", None):
            status, body = await _get(
                session,
                "https://openrouter.ai/api/v1/key",
                {"Authorization": f"Bearer {app.OPENROUTER_API_KEY}"},
            )
            result["OpenRouter"] = {
                "ok": status == 200,
                "status": status,
                "detail": str(getattr(app, "OPENROUTER_REASONING_MODEL", "")) if status == 200 else body[:120],
            }
        else:
            result["OpenRouter"] = {"ok": False, "status": None, "detail": "key not configured"}


    return result
