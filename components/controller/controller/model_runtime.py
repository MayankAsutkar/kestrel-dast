"""A separately metered, explicitly synthetic fixture model runtime.

This module has no external provider and cannot execute plans or alter policy.
Its isolated TST currency ledger must never be presented as actual expenditure.
"""

from __future__ import annotations

from pathlib import Path

from controller.budgets import BudgetError, BudgetGovernor
from controller.models import (
    FixtureGateway,
    MeteredFixtureProvider,
    SuggestionResult,
    rule_only,
)


class FixtureModelRuntime:
    def __init__(
        self,
        path: str | Path,
        *,
        mode: str,
        daily_cap: int,
        approved_refs: list[str],
        provider: MeteredFixtureProvider | None = None,
        timeout: float = 1.0,
        max_concurrent: int = 4,
    ):
        if mode != "standalone":
            raise ValueError("fixture model requires standalone mode")
        if type(daily_cap) is not int or not 0 <= daily_cap <= 2**63 - 1:
            raise ValueError("invalid fixture daily cap")
        if (
            not isinstance(approved_refs, list)
            or len(approved_refs) > 64
            or any(
                not isinstance(x, str) or not x or len(x) > 256 for x in approved_refs
            )
            or len(set(approved_refs)) != len(approved_refs)
        ):
            raise ValueError("invalid approved fixture references")
        if not 0 < timeout <= 5:
            raise ValueError("invalid timeout")
        self.approved_refs = frozenset(approved_refs)
        self.timeout = timeout
        self.governor = BudgetGovernor(path)
        self.governor.configure("TST", daily_cap, max_concurrent)
        self.governor.register_price("fixture-price-v1", "fixture-provider", "TST")
        self.provider = provider or MeteredFixtureProvider()
        self.gateway = FixtureGateway(self.governor, self.provider)

    async def suggest(
        self,
        run_id: str,
        limits: dict,
        candidates: list[str],
        *,
        stage: str = "plan",
        key: str = "planner",
    ) -> SuggestionResult:
        if limits.get("currency") != "TST":
            return SuggestionResult((), "fixture_currency_required", "fixture")
        calls, cost = limits.get("max_model_calls"), limits.get("max_cost_minor")
        if (
            type(calls) is not int
            or type(cost) is not int
            or not 0 <= calls <= 10000
            or not 0 <= cost <= 2**63 - 1
        ):
            return SuggestionResult((), "invalid_limits", "fixture")
        if (
            not isinstance(candidates, list)
            or len(candidates) > 10000
            or any(not isinstance(x, str) for x in candidates)
        ):
            return SuggestionResult((), "invalid_input", "fixture")
        refs = sorted(set(candidates) & self.approved_refs)
        if not refs:
            return rule_only()
        try:
            self.governor.register_run(run_id, cost, calls, calls * 2)
        except BudgetError:
            return SuggestionResult((), "invalid_limits", "fixture")
        return await self.gateway.suggest_async(
            run_id, key, stage, refs, timeout=self.timeout
        )

    def usage(self, run_id: str) -> dict:
        usage = self.governor.usage(run_id)
        tokens = self.governor.token_usage(run_id)
        return {
            "run_id": run_id,
            **usage,
            **tokens,
            "cached_tokens": 0,
            "currency": "TST",
            "pricing_ref": "fixture-price-v1" if usage["model_calls"] else None,
            "mode": "local",
            "measurement_source": "fixture",
        }
