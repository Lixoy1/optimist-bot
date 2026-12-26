"""OpenAI-compatible DeepSeek adapter for Optimist v3.

This adapter is intentionally opt-in and is not wired into the production router.
It reads only Optimist-specific environment variables and never logs credentials
or raw provider error bodies.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence
from urllib.parse import urlparse

import aiohttp


class ProviderConfigurationError(ValueError):
    """Raised when Optimist's dedicated provider configuration is incomplete."""


class ProviderRequestError(RuntimeError):
    """Sanitized provider error; deliberately excludes raw response bodies."""


@dataclass(frozen=True, slots=True)
class DeepSeekConfig:
    base_url: str
    api_key: str = field(repr=False)
    model: str
    timeout_seconds: float = 45.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "DeepSeekConfig":
        source = os.environ if env is None else env
        api_key = source.get("OPTIMIST_DEEPSEEK_API_KEY", "").strip()
        base_url = source.get(
            "OPTIMIST_DEEPSEEK_BASE_URL",
            "https://ai.starimg.ru/v1",
        ).strip().rstrip("/")
        model = source.get("OPTIMIST_DEEPSEEK_MODEL", "").strip()

        if not api_key:
            raise ProviderConfigurationError(
                "OPTIMIST_DEEPSEEK_API_KEY is not configured"
            )
        if not model:
            raise ProviderConfigurationError(
                "OPTIMIST_DEEPSEEK_MODEL must be explicitly configured after model discovery"
            )

        parsed = urlparse(base_url)
        local_http = parsed.scheme == "http" and parsed.hostname in {
            "localhost",
            "127.0.0.1",
        }
        if parsed.scheme != "https" and not local_http:
            raise ProviderConfigurationError(
                "Provider base URL must use HTTPS"
            )
        if (
            not parsed.netloc
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise ProviderConfigurationError(
                "Provider base URL must not contain credentials, query parameters or fragments"
            )

        try:
            timeout = float(source.get("OPTIMIST_DEEPSEEK_TIMEOUT", "45"))
        except (TypeError, ValueError) as exc:
            raise ProviderConfigurationError(
                "OPTIMIST_DEEPSEEK_TIMEOUT must be numeric"
            ) from exc
        if not 3 <= timeout <= 180:
            raise ProviderConfigurationError(
                "OPTIMIST_DEEPSEEK_TIMEOUT must be between 3 and 180 seconds"
            )

        return cls(
            base_url=base_url,
            api_key=api_key,
            model=model,
            timeout_seconds=timeout,
        )


@dataclass(frozen=True, slots=True)
class ProviderUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass(frozen=True, slots=True)
class CompletionResult:
    text: str
    provider: str
    model: str
    usage: ProviderUsage


def _safe_int(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _extract_message_text(payload: Mapping[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        return ""

    first = choices[0]
    if not isinstance(first, dict):
        return ""
    message = first.get("message")
    if not isinstance(message, dict):
        return ""

    content = message.get("content")
    if isinstance(content, str):
        return content.strip()

    if isinstance(content, list):
        pieces: list[str] = []
        for part in content:
            if not isinstance(part, dict):
                continue
            value = part.get("text") or part.get("content")
            if isinstance(value, str) and value.strip():
                pieces.append(value.strip())
        return "\n".join(pieces).strip()

    return ""


def _extract_usage(payload: Mapping[str, Any]) -> ProviderUsage:
    raw = payload.get("usage")
    if not isinstance(raw, dict):
        return ProviderUsage()
    prompt_tokens = _safe_int(raw.get("prompt_tokens"))
    completion_tokens = _safe_int(raw.get("completion_tokens"))
    total_tokens = _safe_int(raw.get("total_tokens"))
    if total_tokens == 0:
        total_tokens = prompt_tokens + completion_tokens
    return ProviderUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
    )


class DeepSeekAdapter:
    """Small async adapter; caller owns the aiohttp session lifecycle."""

    def __init__(self, config: DeepSeekConfig):
        self._config = config
        self._timeout = aiohttp.ClientTimeout(total=config.timeout_seconds)
        self._verified_model = False

    @property
    def model(self) -> str:
        return self._config.model

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._config.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    async def list_models(
        self,
        session: aiohttp.ClientSession,
    ) -> tuple[str, ...]:
        """Discover model IDs without issuing a token-consuming completion."""
        url = f"{self._config.base_url}/models"
        try:
            async with session.get(
                url,
                headers=self._headers(),
                timeout=self._timeout,
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    raise ProviderRequestError(
                        f"Model discovery failed with HTTP {response.status}"
                    )
                payload = await response.json(content_type=None)
        except ProviderRequestError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            raise ProviderRequestError(
                f"Model discovery request failed: {type(exc).__name__}"
            ) from None

        if not isinstance(payload, dict):
            raise ProviderRequestError("Model discovery returned an invalid response")
        entries = payload.get("data")
        if not isinstance(entries, list):
            raise ProviderRequestError("Model discovery response has no model list")

        model_ids = []
        for item in entries:
            if isinstance(item, dict):
                model_id = item.get("id")
                if isinstance(model_id, str) and model_id.strip():
                    model_ids.append(model_id.strip())
        return tuple(dict.fromkeys(model_ids))

    async def verify_model_available(
        self,
        session: aiohttp.ClientSession,
    ) -> tuple[str, ...]:
        """Discover models and require an exact configured model ID match."""
        models = await self.list_models(session)
        if self._config.model not in models:
            self._verified_model = False
            raise ProviderConfigurationError(
                f"Configured Optimist model '{self._config.model}' was not returned by /models"
            )
        self._verified_model = True
        return models

    async def complete(
        self,
        session: aiohttp.ClientSession,
        messages: Sequence[Mapping[str, str]],
        *,
        max_tokens: int = 600,
        temperature: float = 0.72,
    ) -> CompletionResult:
        """Run one non-streaming completion; no automatic retries to avoid duplicate spend."""
        if not self._verified_model:
            raise ProviderConfigurationError(
                "Configured model has not been verified through /models"
            )
        if not messages:
            raise ValueError("messages must not be empty")
        if not 1 <= int(max_tokens) <= 8192:
            raise ValueError("max_tokens must be between 1 and 8192")
        if not 0.0 <= float(temperature) <= 1.5:
            raise ValueError("temperature must be between 0 and 1.5")

        clean_messages = []
        for item in messages:
            role = item.get("role")
            content = item.get("content")
            if role not in {"system", "user", "assistant"} or not isinstance(content, str):
                raise ValueError("messages must contain valid role/content pairs")
            clean_messages.append({"role": role, "content": content})

        body = {
            "model": self._config.model,
            "messages": clean_messages,
            "max_tokens": int(max_tokens),
            "temperature": float(temperature),
            "stream": False,
        }
        url = f"{self._config.base_url}/chat/completions"

        try:
            async with session.post(
                url,
                headers=self._headers(),
                json=body,
                timeout=self._timeout,
                allow_redirects=False,
            ) as response:
                if response.status != 200:
                    # Do not include provider body: it may contain user prompts,
                    # account details or other sensitive values.
                    raise ProviderRequestError(
                        f"Chat completion failed with HTTP {response.status}"
                    )
                payload = await response.json(content_type=None)
        except ProviderRequestError:
            raise
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            raise ProviderRequestError(
                f"Chat completion request failed: {type(exc).__name__}"
            ) from None

        if not isinstance(payload, dict):
            raise ProviderRequestError("Chat completion returned an invalid response")
        text = _extract_message_text(payload)
        if not text:
            raise ProviderRequestError("Chat completion returned no text")
        return CompletionResult(
            text=text,
            provider="starimg-deepseek",
            model=self._config.model,
            usage=_extract_usage(payload),
        )
