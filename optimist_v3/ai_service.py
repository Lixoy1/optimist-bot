"""Unified Optimist v3 AI execution path: prompt, provider and token budget."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping, Sequence

from .deepseek_adapter import (
    DeepSeekAdapter,
    ProviderConfigurationError,
    ProviderRequestError,
)
from .prompt_builder import PromptRequest, build_messages
from .personas import get_persona
from .token_budget import TokenBudgetDecision, TokenBudgetGuard
from .storage import StorageError


class OptimistAIError(RuntimeError):
    """Base error for Optimist v3 AI operations."""


class OptimistAIBudgetExceeded(OptimistAIError):
    def __init__(self, decision: TokenBudgetDecision):
        self.decision = decision
        super().__init__(
            "Optimist AI monthly token budget is exhausted or not configured"
        )


class OptimistAIRequestInProgress(OptimistAIError):
    """Raised when the same paid request ID already has an active reservation."""


@dataclass(frozen=True, slots=True)
class OptimistAIResponse:
    text: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    budget_warning: bool
    usage_reported: bool


TokenEstimator = Callable[[Sequence[Mapping[str, str]]], int]


class OptimistAIService:
    """One explicit model route for chat, creative tasks and utility prompts."""

    def __init__(
        self,
        *,
        adapter: DeepSeekAdapter,
        budget: TokenBudgetGuard,
        session,
        token_estimator: TokenEstimator,
    ):
        self.adapter = adapter
        self.budget = budget
        self.session = session
        self.token_estimator = token_estimator
        self._model_ready = False
        self._available_models: tuple[str, ...] = ()

    async def initialize(self) -> tuple[str, ...]:
        """Verify the provider model before accepting user traffic."""
        self._available_models = await self.adapter.verify_model_available(
            self.session
        )
        self._model_ready = True
        return self._available_models

    async def generate(
        self,
        request: PromptRequest,
        *,
        request_id: str,
        max_output_tokens: int = 600,
        temperature: float | None = None,
        user_id: int | None = None,
        chat_id: int | str | None = None,
    ) -> OptimistAIResponse:
        if not self._model_ready:
            await self.initialize()

        messages = build_messages(request)
        estimated_input_tokens = max(1, int(self.token_estimator(messages)))
        output_reservation = max(1, int(max_output_tokens))
        reserved_tokens = estimated_input_tokens + output_reservation

        decision = self.budget.reserve(
            request_id=request_id,
            estimated_input_tokens=estimated_input_tokens,
            max_output_tokens=output_reservation,
        )
        if not decision.allowed:
            if decision.reason == "request_in_progress":
                raise OptimistAIRequestInProgress(
                    "This Optimist AI request is already in progress"
                )
            raise OptimistAIBudgetExceeded(decision)

        selected_temperature = (
            float(temperature)
            if temperature is not None
            else get_persona(request.persona_id).temperature
        )

        try:
            result = await self.adapter.complete(
                self.session,
                messages,
                max_tokens=output_reservation,
                temperature=selected_temperature,
            )
        except (ValueError, ProviderConfigurationError):
            self.budget.release(request_id)
            raise
        except ProviderRequestError:
            # A timeout or upstream error can occur after the provider accepted
            # the request. Conservatively book the full reservation so a retry
            # cannot silently exceed the monthly cap.
            self._settle_unreported(
                request_id=request_id,
                estimated_input_tokens=estimated_input_tokens,
                reserved_tokens=reserved_tokens,
                user_id=user_id,
                chat_id=chat_id,
            )
            raise
        except Exception:
            self._settle_unreported(
                request_id=request_id,
                estimated_input_tokens=estimated_input_tokens,
                reserved_tokens=reserved_tokens,
                user_id=user_id,
                chat_id=chat_id,
            )
            raise

        usage_reported = result.usage.total_tokens > 0
        if usage_reported:
            prompt_tokens = result.usage.prompt_tokens
            completion_tokens = result.usage.completion_tokens
            total_tokens = result.usage.total_tokens
            usage_status = "ok"
        else:
            prompt_tokens = estimated_input_tokens
            completion_tokens = output_reservation
            total_tokens = reserved_tokens
            usage_status = "usage_unreported"

        self.budget.settle(
            request_id=request_id,
            provider=result.provider,
            model=result.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            user_id=user_id,
            chat_id=chat_id,
            status=usage_status,
        )
        return OptimistAIResponse(
            text=result.text,
            provider=result.provider,
            model=result.model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            budget_warning=decision.warning,
            usage_reported=usage_reported,
        )

    def _settle_unreported(
        self,
        *,
        request_id: str,
        estimated_input_tokens: int,
        reserved_tokens: int,
        user_id: int | None,
        chat_id: int | str | None,
    ) -> None:
        try:
            self.budget.settle(
                request_id=request_id,
                provider="starimg-deepseek",
                model=self.adapter.model,
                prompt_tokens=estimated_input_tokens,
                completion_tokens=max(0, reserved_tokens - estimated_input_tokens),
                total_tokens=reserved_tokens,
                user_id=user_id,
                chat_id=chat_id,
                status="usage_unreported",
            )
        except StorageError:
            # Keep the reservation until its expiry if persistence is unavailable.
            # Do not release capacity on an ambiguous upstream failure.
            return
