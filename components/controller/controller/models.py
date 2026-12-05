"""Optional, fixture-only metered suggestions; no external model dispatch.

Suggestions are references only. They never confer authorization or a verdict.
The caller must configure a fixture ledger and label its usage as synthetic.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass
from typing import Protocol

from controller.budgets import BudgetError, BudgetGovernor, conservative_cost
from controller.redaction import (
    UnsafeModelData,
    build_model_input,
    create_aliases,
    validate_suggestions,
)


@dataclass(frozen=True)
class ProviderResult:
    output: bytes
    input_tokens: int
    output_tokens: int
    cost_minor: int
    request_ref: str


class Provider(Protocol):
    def generate(
        self, payload: dict[str, object], request_ref: str
    ) -> ProviderResult: ...


class MeteredFixtureProvider:
    """A deterministic, network-free provider with explicitly synthetic usage."""

    def __init__(
        self, *, malformed: bool = False, fail: bool = False, delay: float = 0
    ):
        if not 0 <= delay <= 10:
            raise ValueError("invalid fixture delay")
        self.malformed = malformed
        self.fail = fail
        self.delay = delay
        self.calls = 0
        self.last_payload: dict[str, object] | None = None

    def generate(self, payload: dict[str, object], request_ref: str) -> ProviderResult:
        self.calls += 1
        self.last_payload = payload
        if self.fail:
            raise RuntimeError("synthetic provider failure")
        aliases = payload["candidate_aliases"]
        if not isinstance(aliases, list) or not all(
            isinstance(a, str) for a in aliases
        ):
            raise ValueError("invalid fixture aliases")
        output = (
            b"{"
            if self.malformed
            else json.dumps({"suggestions": aliases[:1]}).encode()
        )
        return ProviderResult(output, 1, 1, 1, request_ref)

    async def generate_async(
        self, payload: dict[str, object], request_ref: str
    ) -> ProviderResult:
        await asyncio.sleep(self.delay)
        return self.generate(payload, request_ref)


@dataclass(frozen=True)
class SuggestionResult:
    suggestions: tuple[str, ...]
    status: str
    measurement_source: str


def rule_only() -> SuggestionResult:
    return SuggestionResult((), "rule_only", "fixture")


class FixtureGateway:
    """Reserve before fixture invocation; failures leave charges uncertain.

    The implementation intentionally rejects other provider implementations.
    This prevents accidental paid/external calls before real pricing and policy
    are independently reviewed. Every invocation gets a fresh reservation ID:
    a repeated idempotency key therefore fails closed instead of dispatching
    the same request twice, including after a process restart.
    """

    def __init__(self, governor: BudgetGovernor, provider: MeteredFixtureProvider):
        if type(provider) is not MeteredFixtureProvider:
            raise ValueError("only the local fixture provider is enabled")
        self.governor = governor
        self.provider = provider

    def suggest(
        self, run_id: str, key: str, stage: str, refs: list[str]
    ) -> SuggestionResult:
        try:
            aliases = create_aliases(refs)
            payload = build_model_input(stage, aliases)
        except UnsafeModelData:
            return SuggestionResult((), "invalid_input", "fixture")
        reservation = uuid.uuid4().hex
        # These are test units, not provider rates or actual expenditure.
        try:
            self.governor.reserve(
                reservation, run_id, key, "fixture-provider", "fixture-price-v1", 1, 2
            )
        except BudgetError:
            return SuggestionResult((), "budget_unavailable", "fixture")
        try:
            result = self.provider.generate(payload, reservation)
            self.governor.settle(
                reservation,
                result.cost_minor,
                result.input_tokens + result.output_tokens,
                "fixture-price-v1",
                result.request_ref,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
            )
        except Exception:  # noqa: BLE001 - any provider failure has uncertain billing
            # Mark before returning; if persistence fails, fail closed by raising.
            self.governor.uncertain(reservation, reservation)
            return SuggestionResult((), "provider_uncertain", "fixture")
        try:
            suggestions = validate_suggestions(result.output, aliases)
        except UnsafeModelData:
            return SuggestionResult((), "invalid_output", "fixture")
        return SuggestionResult(tuple(suggestions), "suggested", "fixture")

    async def suggest_async(
        self, run_id: str, key: str, stage: str, refs: list[str], timeout: float = 1
    ) -> SuggestionResult:
        """One bounded fixture attempt, held uncertain if interrupted after reservation."""
        if not 0 < timeout <= 5:
            raise ValueError("invalid fixture timeout")
        try:
            aliases = create_aliases(refs)
            payload = build_model_input(stage, aliases)
        except UnsafeModelData:
            return SuggestionResult((), "invalid_input", "fixture")
        reservation = uuid.uuid4().hex
        try:
            # Synthetic rates: 1 minor unit per 2 tokens, rounded upward.
            self.governor.reserve(
                reservation,
                run_id,
                key,
                "fixture-provider",
                "fixture-price-v1",
                conservative_cost(1, 1, 1, 1, 2),
                2,
            )
        except BudgetError:
            return SuggestionResult((), "budget_unavailable", "fixture")
        try:
            result = await asyncio.wait_for(
                self.provider.generate_async(payload, reservation), timeout
            )
            self.governor.settle(
                reservation,
                result.cost_minor,
                result.input_tokens + result.output_tokens,
                "fixture-price-v1",
                result.request_ref,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
            )
        except asyncio.CancelledError:
            self.governor.uncertain(reservation, reservation)
            raise
        except Exception:  # noqa: BLE001 - all fixture failures remain uncertain
            self.governor.uncertain(reservation, reservation)
            return SuggestionResult((), "provider_uncertain", "fixture")
        try:
            suggestions = validate_suggestions(result.output, aliases)
        except UnsafeModelData:
            return SuggestionResult((), "invalid_output", "fixture")
        return SuggestionResult(tuple(suggestions), "suggested", "fixture")
