"""Small OpenAI-compatible provider router for DeepSeek and Groq."""
from __future__ import annotations

import logging
from typing import Any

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

    async def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        task: str = "chat",
        max_tokens: int = 1200,
    ) -> str:
        """task: chat | reasoning | vision. Vision is routed only to DeepSeek Flash."""
        if task not in {"chat", "reasoning", "vision"}:
            raise ValueError(f"Unsupported task: {task}")

        deepseek_key = self.settings.deepseek_api_key
        contains_image = any(
            isinstance(message.get("content"), list)
            and any(part.get("type") == "image_url" for part in message["content"] if isinstance(part, dict))
            for message in messages
        )

        if deepseek_key:
            if task == "reasoning":
                model = self.settings.deepseek_reasoning_model
                payload = {
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "thinking": {"type": "enabled"},
                    "reasoning_effort": "high",
                }
            else:
                model = self.settings.deepseek_chat_model
                payload = {
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_tokens,
                    "thinking": {"type": "disabled"},
                }
            try:
                answer = await self._post(
                    "https://api.deepseek.com/chat/completions",
                    deepseek_key,
                    payload,
                    provider="DeepSeek",
                    model=model,
                )
                if answer:
                    return answer
            except Exception as exc:
                self.last_error = str(exc)[:240]
                log.warning("DeepSeek request failed (%s): %s", model, self.last_error)
                if contains_image:
                    raise ProviderError(
                        "Не удалось обработать изображение через DeepSeek Vision. "
                        "Проверь ключ и лимиты API."
                    ) from exc

                # If premium Pro reasoning is unavailable or over quota, retry
                # with Flash in thinking mode before leaving DeepSeek entirely.
                if task == "reasoning" and model != self.settings.deepseek_chat_model:
                    try:
                        flash_payload = {
                            "model": self.settings.deepseek_chat_model,
                            "messages": messages,
                            "max_tokens": max_tokens,
                            "thinking": {"type": "enabled"},
                            "reasoning_effort": "high",
                        }
                        answer = await self._post(
                            "https://api.deepseek.com/chat/completions",
                            deepseek_key,
                            flash_payload,
                            provider="DeepSeek",
                            model=self.settings.deepseek_chat_model,
                        )
                        if answer:
                            return answer
                    except Exception as flash_exc:
                        self.last_error = str(flash_exc)[:240]
                        log.warning("DeepSeek Flash reasoning fallback failed: %s", self.last_error)

        # Groq fallback is text-only for this deployment. Never silently drop an image.
        if contains_image:
            raise ProviderError(
                "Для анализа скриншотов нужен рабочий DEEPSEEK_API_KEY: "
                "резервная текстовая модель Groq не получает изображение."
            )

        if self.settings.groq_api_key:
            payload = {
                "model": self.settings.groq_fallback_model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": 0.72,
            }
            try:
                answer = await self._post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    self.settings.groq_api_key,
                    payload,
                    provider="Groq",
                    model=self.settings.groq_fallback_model,
                )
                if answer:
                    return answer
            except Exception as exc:
                self.last_error = str(exc)[:240]
                log.warning("Groq fallback failed: %s", self.last_error)

        raise ProviderError(
            "Сейчас ни один AI-провайдер не ответил. Проверь API-ключи, баланс и лимиты."
        )

    async def _post(
        self,
        url: str,
        api_key: str,
        payload: dict[str, Any],
        *,
        provider: str,
        model: str,
    ) -> str:
        timeout = aiohttp.ClientTimeout(total=70, connect=12)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(
                url,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            ) as response:
                body = await response.text()
                if response.status >= 400:
                    raise ProviderError(f"{provider} HTTP {response.status}: {body[:300]}")
                try:
                    data = await response.json(content_type=None)
                    message = data["choices"][0]["message"]
                    content = message.get("content")
                except (ValueError, KeyError, IndexError, TypeError) as exc:
                    raise ProviderError(f"{provider} returned an unexpected response") from exc
                if isinstance(content, list):
                    content = "\n".join(
                        str(item.get("text", "")) for item in content if isinstance(item, dict)
                    )
                if not isinstance(content, str) or not content.strip():
                    raise ProviderError(f"{provider} returned an empty completion")
                self.last_provider = provider
                self.last_model = model
                self.last_error = ""
                return content.strip()
