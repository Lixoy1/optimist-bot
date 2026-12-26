"""OpenAI-compatible DeepSeek adapter used by Optimist v3.

The default endpoint and model aliases mirror the current NOCTURNE installation
(StarIMG / DeepSeek). A direct DeepSeek account can override the base URL and
model IDs through OPTIMIST_DEEPSEEK_* environment variables.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Mapping
from urllib.parse import urlparse

import aiohttp


log = logging.getLogger(__name__)


class DeepSeekError(RuntimeError):
    """Sanitized provider failure. Never contains credentials or request text."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class DeepSeekConfig:
    api_key: str = field(repr=False)
    base_url: str
    chat_model: str
    reasoning_model: str
    timeout_seconds: int = 45
    retry_attempts: int = 1

    @property
    def enabled(self) -> bool:
        return bool(self.api_key.strip())

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "DeepSeekConfig":
        source = os.environ if env is None else env
        api_key = (
            source.get("OPTIMIST_DEEPSEEK_API_KEY")
            or source.get("DEEPSEEK_API_KEY")
            or ""
        ).strip()

        base_url = (
            source.get("OPTIMIST_DEEPSEEK_BASE_URL")
            or source.get("DEEPSEEK_BASE_URL")
            or "https://ai.starimg.ru/v1"
        ).strip().rstrip("/")
        parsed = urlparse(base_url)
        if parsed.scheme not in {"https", "http"} or not parsed.netloc:
            raise ValueError("OPTIMIST_DEEPSEEK_BASE_URL must be an HTTP(S) URL")

        is_official_endpoint = parsed.hostname == "api.deepseek.com"
        default_chat_model = "deepseek-flash" if is_official_endpoint else "deepseek-v4.1-flash-1214"
        default_reasoning_model = "deepseek-v4-pro" if is_official_endpoint else "deepseek-v4-pro-0813"

        chat_model = (
            source.get("OPTIMIST_DEEPSEEK_CHAT_MODEL")
            or source.get("NOCTURNE_DEEPSEEK_MODEL")
            or default_chat_model
        ).strip()
        reasoning_model = (
            source.get("OPTIMIST_DEEPSEEK_REASONING_MODEL")
            or source.get("NOCTURNE_DEEPSEEK_REASONING_MODEL")
            or default_reasoning_model
        ).strip()

        try:
            timeout = int(source.get("OPTIMIST_DEEPSEEK_TIMEOUT", "45"))
        except (TypeError, ValueError):
            timeout = 45
        try:
            retries = int(source.get("OPTIMIST_DEEPSEEK_RETRIES", "1"))
        except (TypeError, ValueError):
            retries = 1

        return cls(
            api_key=api_key,
            base_url=base_url,
            chat_model=chat_model,
            reasoning_model=reasoning_model,
            timeout_seconds=max(5, min(timeout, 90)),
            retry_attempts=max(0, min(retries, 2)),
        )

    def safe_summary(self) -> dict[str, Any]:
        """Return operational metadata only. The API key is never included."""
        parsed = urlparse(self.base_url)
        return {
            "configured": self.enabled,
            "provider": "StarIMG / DeepSeek" if parsed.hostname == "ai.starimg.ru" else "DeepSeek",
            "host": parsed.hostname or "unavailable",
            "chat_model": self.chat_model,
            "reasoning_model": self.reasoning_model,
            "timeout_seconds": self.timeout_seconds,
        }


@dataclass(frozen=True)
class DeepSeekResult:
    text: str
    model: str
    latency_ms: int
    prompt_tokens: int = 0
    completion_tokens: int = 0


class DeepSeekProvider:
    """Small async chat-completions client; does not store or log user content."""

    RETRYABLE_STATUSES = {408, 425, 429, 500, 502, 503, 504}

    def __init__(self, config: DeepSeekConfig) -> None:
        self.config = config
        self.last_status: int | None = None
        self.last_error = ""
        self.last_latency_ms = 0
        self.last_usage: dict[str, int] = {}

    @staticmethod
    def _extract_text(data: Mapping[str, Any]) -> str:
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            return ""
        choice = choices[0]
        if not isinstance(choice, Mapping):
            return ""
        message = choice.get("message") or {}
        if not isinstance(message, Mapping):
            return ""
        content = message.get("content")
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            parts = [
                str(part.get("text") or "")
                for part in content
                if isinstance(part, Mapping) and part.get("type") in {"text", "output_text"}
            ]
            return "\n".join(part for part in parts if part.strip()).strip()
        return ""

    async def complete(
        self,
        system_prompt: str,
        user_text: str,
        *,
        max_tokens: int = 550,
        reasoning: bool = False,
    ) -> DeepSeekResult:
        if not self.config.enabled:
            raise DeepSeekError("DeepSeek API key is not configured")
        if not system_prompt.strip() or not user_text.strip():
            raise ValueError("system_prompt and user_text must be non-empty")

        model = self.config.reasoning_model if reasoning else self.config.chat_model
        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
            "max_tokens": max(32, min(int(max_tokens), 4096)),
        }
        # The NOCTURNE StarIMG integration already uses this OpenAI-compatible
        # payload shape. Do not send provider-specific extensions unless needed.

        endpoint = self.config.base_url + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.api_key}",
            "Content-Type": "application/json",
        }
        timeout = aiohttp.ClientTimeout(total=self.config.timeout_seconds, connect=12)
        started = time.monotonic()
        last_error = "request failed"

        for attempt in range(self.config.retry_attempts + 1):
            try:
                async with aiohttp.ClientSession(timeout=timeout) as session:
                    async with session.post(endpoint, headers=headers, json=payload) as response:
                        self.last_status = response.status
                        if response.status >= 400:
                            # Never include response body, headers, API key or prompt in logs.
                            last_error = f"HTTP {response.status}"
                            if response.status not in self.RETRYABLE_STATUSES or attempt >= self.config.retry_attempts:
                                raise DeepSeekError(last_error, status=response.status)
                        else:
                            try:
                                data = await response.json(content_type=None)
                            except (aiohttp.ContentTypeError, ValueError) as exc:
                                raise DeepSeekError("invalid JSON response", status=response.status) from exc

                            text = self._extract_text(data)
                            if not text:
                                raise DeepSeekError("empty completion", status=response.status)

                            usage = data.get("usage") or {}
                            if isinstance(usage, Mapping):
                                self.last_usage = {
                                    "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                                    "completion_tokens": int(usage.get("completion_tokens") or 0),
                                    "total_tokens": int(usage.get("total_tokens") or 0),
                                }
                            else:
                                self.last_usage = {}

                            latency_ms = int((time.monotonic() - started) * 1000)
                            self.last_latency_ms = latency_ms
                            self.last_error = ""
                            return DeepSeekResult(
                                text=text,
                                model=model,
                                latency_ms=latency_ms,
                                prompt_tokens=self.last_usage.get("prompt_tokens", 0),
                                completion_tokens=self.last_usage.get("completion_tokens", 0),
                            )

            except DeepSeekError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
                last_error = type(exc).__name__
                if attempt >= self.config.retry_attempts:
                    self.last_error = last_error
                    self.last_latency_ms = int((time.monotonic() - started) * 1000)
                    raise DeepSeekError(last_error) from exc

            if attempt < self.config.retry_attempts:
                await asyncio.sleep(0.5 * (2**attempt))

        self.last_error = last_error
        self.last_latency_ms = int((time.monotonic() - started) * 1000)
        raise DeepSeekError(last_error, status=self.last_status)

    async def probe(self) -> DeepSeekResult:
        """A tiny real completion used by /diagnose and startup readiness."""
        return await self.complete(
            "You are a connection test. Return exactly: OK",
            "ping",
            max_tokens=8,
            reasoning=False,
        )
