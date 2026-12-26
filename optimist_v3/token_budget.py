"""Monthly token budget gate for Optimist's independent AI usage."""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping

from .storage import BudgetReservationReport, SQLiteStore


@dataclass(frozen=True, slots=True)
class TokenBudgetConfig:
    monthly_token_limit: int
    warning_ratio: float = 0.80
    reservation_ttl_seconds: int = 600

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
    ) -> "TokenBudgetConfig":
        source = os.environ if env is None else env
        raw_limit = source.get("OPTIMIST_AI_MONTHLY_TOKEN_BUDGET", "").strip()
        if not raw_limit:
            limit = 0
        else:
            try:
                limit = int(raw_limit)
            except ValueError as exc:
                raise ValueError(
                    "OPTIMIST_AI_MONTHLY_TOKEN_BUDGET must be an integer"
                ) from exc
        if limit < 0:
            raise ValueError("OPTIMIST_AI_MONTHLY_TOKEN_BUDGET cannot be negative")

        raw_warning = source.get("OPTIMIST_AI_BUDGET_WARNING_RATIO", "0.80")
        try:
            warning_ratio = float(raw_warning)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "OPTIMIST_AI_BUDGET_WARNING_RATIO must be numeric"
            ) from exc
        if not 0.5 <= warning_ratio <= 0.99:
            raise ValueError(
                "OPTIMIST_AI_BUDGET_WARNING_RATIO must be between 0.5 and 0.99"
            )

        try:
            ttl = int(source.get("OPTIMIST_AI_RESERVATION_TTL_SECONDS", "600"))
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "OPTIMIST_AI_RESERVATION_TTL_SECONDS must be an integer"
            ) from exc
        if not 30 <= ttl <= 86400:
            raise ValueError(
                "OPTIMIST_AI_RESERVATION_TTL_SECONDS must be between 30 and 86400"
            )

        return cls(
            monthly_token_limit=limit,
            warning_ratio=warning_ratio,
            reservation_ttl_seconds=ttl,
        )


@dataclass(frozen=True, slots=True)
class TokenBudgetDecision:
    allowed: bool
    warning: bool
    used_tokens: int
    reserved_tokens: int
    remaining_tokens: int
    reason: str


def utc_month_start_timestamp(now: float | None = None) -> float:
    current = (
        datetime.now(timezone.utc)
        if now is None
        else datetime.fromtimestamp(float(now), tz=timezone.utc)
    )
    month_start = datetime(
        year=current.year,
        month=current.month,
        day=1,
        tzinfo=timezone.utc,
    )
    return month_start.timestamp()


class TokenBudgetGuard:
    """Reserves worst-case request usage before an AI call is sent."""

    def __init__(
        self,
        store: SQLiteStore,
        config: TokenBudgetConfig,
        *,
        scope: str = "optimist",
    ):
        self.store = store
        self.config = config
        self.scope = scope

    def reserve(
        self,
        *,
        request_id: str,
        estimated_input_tokens: int,
        max_output_tokens: int,
        now: float | None = None,
    ) -> TokenBudgetDecision:
        input_count = max(0, int(estimated_input_tokens))
        output_count = max(0, int(max_output_tokens))
        reserve_count = input_count + output_count
        current = datetime.now(timezone.utc).timestamp() if now is None else float(now)
        period_start = utc_month_start_timestamp(current)

        report: BudgetReservationReport = self.store.reserve_usage(
            request_id=request_id,
            scope=self.scope,
            monthly_limit=self.config.monthly_token_limit,
            reserve_tokens=reserve_count,
            period_start=period_start,
            now=current,
            expires_after_seconds=self.config.reservation_ttl_seconds,
        )
        spent_or_reserved = report.used_tokens + report.reserved_tokens
        warning = report.allowed and (
            spent_or_reserved >= self.config.monthly_token_limit * self.config.warning_ratio
        )
        return TokenBudgetDecision(
            allowed=report.allowed,
            warning=warning,
            used_tokens=report.used_tokens,
            reserved_tokens=report.reserved_tokens,
            remaining_tokens=report.remaining_tokens,
            reason=report.reason,
        )

    def settle(
        self,
        *,
        request_id: str,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        total_tokens: int | None = None,
        user_id: int | None = None,
        chat_id: int | str | None = None,
        status: str = "ok",
        created_at: float | None = None,
    ) -> int:
        return self.store.record_reserved_usage(
            request_id=request_id,
            provider=provider,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            user_id=user_id,
            chat_id=chat_id,
            status=status,
            created_at=created_at,
        )

    def release(self, request_id: str) -> bool:
        return self.store.release_usage_reservation(request_id)
