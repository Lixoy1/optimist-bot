"""OpenAI-compatible provider router for StarIMG DeepSeek and OpenRouter."""
from __future__ import annotations

import logging
from typing import Any
from urllib.parse import urljoin

import aiohttp

from .config import Settings

log = logging.getLogger(__name__)


class ProviderError(RuntimeError):
    pass


class LLMRouter:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.last_provider = "none"
        self.last_model = "none"
        self.last_error = ""
        self.last_finish_reason = ""

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        task: str = "chat",
        max_tokens: int = 1200,
    ) -> str:
        """Route chat/reasoning/vision to StarIMG first, then OpenRouter."""
        self.last_finish_reason = ""
        if task not in {"chat", "reasoning", "vision"}:
            raise ValueError(f"Unsupported task: {task}")

        contains_image = any(
            isinstance(message.get("content"), list)
            and any(
                isinstance(part, dict) and part.get("type") == "image_url"
                for part in message["content"]
            )
            for message in messages
        )
        if task == "vision" and not contains_image:
            raise ValueError("Vision task requires an image_url message.")

        primary_model = {
            "chat": self.settings.deepseek_chat_model,
            "reasoning": self.settings.deepseek_reasoning_model,
            "vision": self.settings.deepseek_vision_model,
        }[task]

        if self.settings.deepseek_api_key:
            payload = {
                "model": primary_model,
                "messages": messages,
                "max_tokens": max_tokens,
            }
            try:
                answer = await self._post(
                    self.settings.deepseek_base_url,
                    self.settings.deepseek_api_key,
                    payload,
                    provider="StarIMG / DeepSeek",
                    model=primary_model,
                )
                if answer:
                    self.last_provider = "StarIMG / DeepSeek"
                    self.last_model = primary_model
                    self.last_error = ""
                    return answer
            except Exception as exc:
                self.last_error = str(exc)[:240]
                log.warning("Primary AI request failed (%s): %s", primary_model, self.last_error)

        # OpenRouter is the first fallback. It can handle images only when its
        # configured vision model supports the OpenAI image_url content format.
        fallback_model = (
            self.settings.openrouter_vision_model
            if contains_image
            else self.settings.openrouter_model
        )
        if self.settings.openrouter_api_key and fallback_model:
            payload = {
                "model": fallback_model,
                "messages": messages,
                "max_tokens": max_tokens,
            }
            try:
                answer = await self._post(
                    self.settings.openrouter_base_url,
                    self.settings.openrouter_api_key,
                    payload,
                    provider="OpenRouter",
                    model=fallback_model,
                )
                if answer:
                    self.last_provider = "OpenRouter"
                    self.last_model = fallback_model
                    self.last_error = ""
                    return answer
            except Exception as exc:
                self.last_error = str(exc)[:240]
                log.warning("OpenRouter fallback failed (%s): %s", fallback_model, self.last_error)

        # Preserve the old optional text-only Groq fallback for existing installs.
        if not contains_image and self.settings.groq_api_key:
            payload = {
                "model": self.settings.groq_fallback_model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": 0.72,
            }
            try:
                answer = await self._post(
                    "https://api.groq.com/openai/v1",
                    self.settings.groq_api_key,
                    payload,
                    provider="Groq",
                    model=self.settings.groq_fallback_model,
                )
                if answer:
                    self.last_provider = "Groq"
                    self.last_model = self.settings.groq_fallback_model
                    self.last_error = ""
                    return answer
            except Exception as exc:
                self.last_error = str(exc)[:240]
                log.warning("Legacy Groq fallback failed: %s", self.last_error)

        if contains_image:
            raise ProviderError(
                "Не удалось обработать скриншот. Проверь StarIMG Vision и настройку "
                "OPENROUTER_VISION_MODEL для резервного провайдера."
            )
        raise ProviderError(
            "Сейчас ни один AI-провайдер не ответил. Проверь API-ключи, баланс и лимиты."
        )

    async def _post(
        self,
        base_url: str,
        api_key: str,
        payload: dict[str, Any],
        *,
        provider: str,
        model: str,
    ) -> str:
        endpoint = base_url.rstrip("/") + "/chat/completions"
        timeout = aiohttp.ClientTimeout(total=70, connect=12)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                endpoint,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            ) as response:
                body = await response.text()
                if response.status >= 400:
                    # Do not log or return request headers, which contain secrets.
                    raise ProviderError(f"{provider} HTTP {response.status}: {body[:300]}")
                try:
                    data = await response.json(content_type=None)
                    choice = data["choices"][0]
                    self.last_finish_reason = str(choice.get("finish_reason") or "")
                    message = choice["message"]
                    content = message.get("content")
                except (ValueError, KeyError, IndexError, TypeError) as exc:
                    raise ProviderError(f"{provider} returned an unexpected response") from exc
                if isinstance(content, list):
                    content = "\n".join(
                        str(item.get("text", ""))
                        for item in content
                        if isinstance(item, dict)
                    )
                if not isinstance(content, str) or not content.strip():
                    raise ProviderError(f"{provider} returned an empty completion")
                self.last_provider = provider
                self.last_model = model
                self.last_error = ""
                return content.strip()
