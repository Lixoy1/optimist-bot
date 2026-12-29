"""Install the additive Optimist v3 provider and personality layers."""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

from .deepseek import DeepSeekConfig, DeepSeekError, DeepSeekProvider
from .personality import build_system_prompt


log = logging.getLogger(__name__)

_REASONING_MARKERS = (
    "глубокий разбор", "разбери подробно", "проанализируй подробно",
    "спроектируй", "архитектура", "сравни варианты", "исследование",
    "пошаговый план", "сложный код", "отладка", "deep dive",
)


class OptimistV3Runtime:
    """Holds only runtime clients/config; no secret is exposed in repr/logging."""

    def __init__(self, config: DeepSeekConfig, provider: DeepSeekProvider) -> None:
        self.config = config
        self.provider = provider
        self._primary_failures = 0
        self._primary_cooldown_until = 0.0

    def _mark_primary_failure(self, status: int | None) -> None:
        self._primary_failures += 1
        if status in {401, 403, 404}:
            cooldown = 300.0
        else:
            cooldown = min(60.0, 10.0 * (2 ** min(self._primary_failures - 1, 2)))
        self._primary_cooldown_until = time.monotonic() + cooldown

    def _mark_primary_success(self) -> None:
        self._primary_failures = 0
        self._primary_cooldown_until = 0.0

    @staticmethod
    def _needs_reasoning(user_text: str) -> bool:
        lower = (user_text or "").casefold()
        return any(marker in lower for marker in _REASONING_MARKERS)

    def install(self, app: Any, group_memory: Any) -> None:
        if getattr(app, "_optimist_v3_runtime", None) is self:
            return

        original_groq_chat = group_memory.groq_chat

        # Do not keep using the retired Qwen 3.6 model. DeepSeek is primary when
        # configured; otherwise use the current Groq fast model. GPT-OSS remains
        # the quality fallback before the legacy Gemini/OpenRouter/GitHub chain.
        if self.config.enabled:
            dialogue_model = self.config.chat_model
            fallback_model = (
                os.getenv("GROUP_GROQ_FALLBACK_MODEL", "").strip()
                or getattr(app, "GROQ_MODEL", "")
                or "openai/gpt-oss-120b"
            )
        else:
            dialogue_model = (
                getattr(app, "GROQ_FAST_MODEL", "")
                or getattr(app, "GROQ_MODEL", "")
                or "openai/gpt-oss-20b"
            )
            fallback_model = (
                os.getenv("GROUP_GROQ_FALLBACK_MODEL", "").strip()
                or getattr(app, "GROQ_MODEL", "")
                or "openai/gpt-oss-120b"
            )

        group_memory.LEGACY_DIALOGUE_MODEL = dialogue_model
        group_memory.GROUP_GROQ_FALLBACK_MODEL = fallback_model

        async def routed_groq_chat(
            app_obj: Any,
            model: str,
            system_prompt: str,
            user_text: str,
            max_tokens: int,
            temperature: float,
            *,
            reasoning: bool = False,
            on_delta: Any | None = None,
            stop_event: asyncio.Event | None = None,
        ) -> str | None:
            if self.config.enabled and model == self.config.chat_model:
                remaining = self._primary_cooldown_until - time.monotonic()
                if remaining > 0:
                    app_obj.logger.info(
                        "DeepSeek primary temporarily skipped; fallback route active for %.1fs",
                        remaining,
                    )
                    return None
                use_reasoning = reasoning or self._needs_reasoning(user_text)
                selected_model = (
                    self.config.reasoning_model if use_reasoning else self.config.chat_model
                )
                started = time.monotonic()
                try:
                    if on_delta is not None:
                        result = await self.provider.complete_stream(
                            system_prompt,
                            user_text,
                            max_tokens=max_tokens,
                            reasoning=use_reasoning,
                            on_delta=on_delta,
                            stop_event=stop_event,
                        )
                    else:
                        result = await self.provider.complete(
                            system_prompt,
                            user_text,
                            max_tokens=max_tokens,
                            reasoning=use_reasoning,
                        )
                    group_memory._set_ai_diag(
                        "StarIMG / DeepSeek",
                        result.model,
                        200,
                        result.latency_ms,
                    )
                    self._mark_primary_success()
                    return result.text
                except DeepSeekError as exc:
                    self._mark_primary_failure(exc.status)
                    latency = int((time.monotonic() - started) * 1000)
                    group_memory._set_ai_diag(
                        "StarIMG / DeepSeek",
                        selected_model,
                        exc.status,
                        latency,
                        str(exc),
                    )
                    app_obj.logger.warning(
                        "DeepSeek request failed (%s): %s",
                        selected_model,
                        str(exc),
                    )
                    # A stop request wins over every fallback path. A failed
                    # stream is never replayed as a second DeepSeek completion:
                    # that used to double the wait and could duplicate a billable
                    # request. The caller now proceeds to configured fallbacks.
                    if stop_event is not None and stop_event.is_set():
                        return None
                    if on_delta is not None:
                        app_obj.logger.info(
                            "DeepSeek stream failed; handing off to configured fallback (%s)",
                            selected_model,
                        )
                    return None
            # Existing Groq/fallback calls remain non-streaming. Streaming is
            # enabled only for the configured DeepSeek primary route.
            return await original_groq_chat(
                app_obj,
                model,
                system_prompt,
                user_text,
                max_tokens,
                temperature,
                reasoning=reasoning,
            )

        group_memory.groq_chat = routed_groq_chat

        # Keep the canonical voice separate from mode overlays and chat context.
        def v3_system_prompt(
            app_obj: Any,
            mood_key: str,
            user_name: str,
            context: str,
        ) -> str:
            mood = app_obj.MOODS.get(mood_key, app_obj.MOODS["optimist"])
            return build_system_prompt(
                mood_key=mood_key,
                user_name=user_name,
                context=context,
                legacy_mode_prompt=str(mood.get("prompt") or ""),
            )

        group_memory._legacy_system_prompt = v3_system_prompt

        async def probe_all(app_obj: Any) -> dict[str, dict[str, Any]]:
            probes: dict[str, dict[str, Any]] = {}

            # Probe Groq first. DeepSeek runs last so its result is reflected in
            # the user-facing "last AI" diagnostic when it is healthy.
            if getattr(app_obj, "GROQ_API_KEY", None):
                seen: set[str] = set()
                for model in (
                    getattr(app_obj, "GROQ_FAST_MODEL", ""),
                    group_memory.GROUP_GROQ_FALLBACK_MODEL,
                ):
                    if not model or model in seen:
                        continue
                    seen.add(model)
                    started = time.monotonic()
                    try:
                        answer = await original_groq_chat(
                            app_obj,
                            model,
                            "Reply with exactly: OK",
                            "ping",
                            8,
                            0.0,
                            reasoning=False,
                        )
                        probes[f"Groq inference {model}"] = {
                            "ok": bool(answer),
                            "status": 200 if answer else group_memory.AI_DIAGNOSTICS.get("last_status"),
                            "detail": f"{model}; {int((time.monotonic() - started) * 1000)}ms"
                            if answer else str(group_memory.AI_DIAGNOSTICS.get("last_error") or "no completion")[:180],
                        }
                        if answer:
                            break
                    except Exception as exc:
                        probes[f"Groq inference {model}"] = {
                            "ok": False,
                            "status": None,
                            "detail": type(exc).__name__,
                        }

            if self.config.enabled:
                try:
                    result = await self.provider.probe()
                    group_memory._set_ai_diag(
                        "StarIMG / DeepSeek",
                        result.model,
                        200,
                        result.latency_ms,
                    )
                    probes[f"DeepSeek inference {self.config.chat_model}"] = {
                        "ok": True,
                        "status": 200,
                        "detail": f"{result.model}; {result.latency_ms}ms",
                    }
                except DeepSeekError as exc:
                    probes[f"DeepSeek inference {self.config.chat_model}"] = {
                        "ok": False,
                        "status": exc.status,
                        "detail": str(exc)[:180],
                    }

            return probes

        async def verify_provider_readiness(app_obj: Any) -> dict[str, dict[str, Any]]:
            probes = await probe_all(app_obj)
            working = [name for name, result in probes.items() if result.get("ok")]
            ready = bool(working)
            group_memory.AI_DIAGNOSTICS["startup_ready"] = ready
            group_memory.AI_DIAGNOSTICS["startup_detail"] = (
                ", ".join(working) if working else "no working inference provider"
            )
            if group_memory.REQUIRE_GROQ_READY and not ready:
                details = "; ".join(
                    f"{name}: {result.get('status')} {str(result.get('detail') or '')[:100]}"
                    for name, result in probes.items()
                )
                raise RuntimeError(
                    "AI readiness failed: no configured provider completed a real request. "
                    + (details or "No providers configured.")
                )
            app_obj.logger.info(
                "✅ AI provider readiness: %s",
                group_memory.AI_DIAGNOSTICS["startup_detail"],
            )
            return probes

        group_memory.probe_groq_inference = probe_all
        group_memory.verify_startup_readiness = verify_provider_readiness

        app._optimist_v3_runtime = self
        app.OPTIMIST_V3_PROVIDER = self.provider
        app.OPTIMIST_V3_CONFIG = self.config.safe_summary()

        app.logger.info(
            "✨ Optimist v3 runtime installed: DeepSeek=%s model=%s; Groq fallback=%s",
            self.config.enabled,
            self.config.chat_model if self.config.enabled else "disabled",
            group_memory.GROUP_GROQ_FALLBACK_MODEL,
        )


def install_v3(app: Any, group_memory: Any) -> OptimistV3Runtime:
    """Install v3 layers after group_memory.install() and before bot startup."""
    existing = getattr(app, "_optimist_v3_runtime", None)
    if isinstance(existing, OptimistV3Runtime):
        return existing
    config = DeepSeekConfig.from_env()
    runtime = OptimistV3Runtime(config, DeepSeekProvider(config))
    runtime.install(app, group_memory)
    return runtime
