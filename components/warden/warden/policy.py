"""Policy bundle loading/validation and independent plan evaluation. Default deny."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError, field_validator

from .capabilities import (
    Capability,
    Fixture,
    Identity,
    Limits,
    Oracle,
    Origin,
    matches_prohibited,
)
from .contracts import (
    REF_RE,
    Strict,
    TestPlan,
    canonical_json,
    parse_ts,
    sha256_hex,
)

HARD_MAX_RPS = 20.0
HARD_MAX_CONCURRENCY = 8
HARD_MAX_RESPONSE_BYTES = 1_048_576
HARD_MAX_TIMEOUT_S = 30.0
BINDING_VERSION = "1"


class PolicyError(RuntimeError):
    """Policy missing/invalid/unavailable: callers must fail closed."""


class ProhibitedPattern(Strict):
    pattern: str
    reason: str


class ApprovalCfg(Strict):
    ttl_seconds: int


class HealthCfg(Strict):
    window: int
    failure_threshold: int
    cooldown_seconds: int


class GlobalCfg(Strict):
    max_concurrency: int


class PolicyBundle(Strict):
    policy_ref: str
    revision: int
    target_ref: str
    environment: Literal["synthetic_lab", "approved_staging"]
    expires_at: str
    organizer_authorization_ref: str | None
    isolation_release_gate_passed: bool
    origins: list[Origin]
    prohibited_route_patterns: list[ProhibitedPattern]
    identities: list[Identity]
    capabilities: list[Capability]
    fixtures: list[Fixture]
    oracles: list[Oracle]
    evidence_schemas: list[str]
    limits: list[Limits]
    approval: ApprovalCfg
    health: HealthCfg
    global_limits: GlobalCfg

    @field_validator("policy_ref", "target_ref")
    @classmethod
    def _ref(cls, v: str) -> str:
        if not REF_RE.match(v):
            raise ValueError("invalid reference format")
        return v


@dataclass(frozen=True)
class Policy:
    bundle: PolicyBundle
    digest: str
    capabilities: dict[str, Capability] = field(default_factory=dict)
    identities: dict[str, Identity] = field(default_factory=dict)
    fixtures: dict[str, Fixture] = field(default_factory=dict)
    oracles: dict[str, Oracle] = field(default_factory=dict)
    limits: dict[str, Limits] = field(default_factory=dict)
    origins: dict[str, Origin] = field(default_factory=dict)

    def limits_digest(self, limits_ref: str) -> str:
        return sha256_hex(canonical_json(self.limits[limits_ref].model_dump()))

    def capability_digest(self, capability_ref: str) -> str:
        return sha256_hex(canonical_json(self.capabilities[capability_ref].model_dump()))


def _unique(items: list, attr: str, label: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for it in items:
        k = getattr(it, attr)
        if k in out:
            raise PolicyError(f"duplicate {label}")
        out[k] = it
    return out


def parse_policy(raw: dict[str, Any], mode: str, now: datetime) -> Policy:
    try:
        b = PolicyBundle.model_validate(raw)
    except ValidationError as exc:
        raise PolicyError("policy bundle schema invalid") from exc
    if parse_ts(b.expires_at) <= now:
        raise PolicyError("policy bundle expired")
    if b.environment == "approved_staging":
        if mode != "integrated":
            raise PolicyError("approved_staging requires integrated mode")
        if not b.organizer_authorization_ref or not b.isolation_release_gate_passed:
            raise PolicyError("staging requires organizer authorization and isolation gate")
    caps = _unique(b.capabilities, "capability_ref", "capability")
    ids = _unique(b.identities, "identity_ref", "identity")
    fx = _unique(b.fixtures, "fixture_ref", "fixture")
    orc = _unique(b.oracles, "oracle_ref", "oracle")
    lim = _unique(b.limits, "limits_ref", "limits")
    org = _unique(b.origins, "origin_ref", "origin")
    patterns = [p.pattern for p in b.prohibited_route_patterns]
    for o in b.origins:
        if o.port < 1 or o.port > 65535 or not o.allowed_cidrs:
            raise PolicyError("origin invalid")
    for c in b.capabilities:
        if c.origin_ref not in org:
            raise PolicyError("capability references unknown origin")
        if c.evidence_schema_id not in b.evidence_schemas:
            raise PolicyError("capability references unsupported evidence schema")
        if c.effect_class == "prohibited":
            if c.requires_approval:
                raise PolicyError("prohibited capability cannot be approval-gated")
            continue
        if c.method != "GET":
            raise PolicyError("only GET capabilities are supported (no mutating dispatch)")
        if matches_prohibited(c.route_template, patterns):
            raise PolicyError("capability route matches a prohibited pattern")
        if sorted(c.template_params()) != sorted(c.params):
            raise PolicyError("capability params do not match template")
        if c.discovered_param is not None and (
            c.discovered_param not in c.params or c.kind != "probe" or c.risk != "low"
        ):
            raise PolicyError("discovered parameter is only valid on low-risk probes")
        if c.kind == "observe":
            for r in c.observation_routes:
                if matches_prohibited(r.route_template, patterns):
                    raise PolicyError("observation route matches a prohibited pattern")
        if c.risk == "high" and not c.requires_approval:
            raise PolicyError("high-risk capability must require approval")
        for f in c.allowed_fixture_refs:
            if f not in fx:
                raise PolicyError("capability references unknown fixture")
    for i in b.identities:
        for c in i.capabilities:
            if c not in caps:
                raise PolicyError("identity references unknown capability")
    for lm in b.limits:
        if not (
            0 < lm.rate_per_second <= HARD_MAX_RPS
            and 0 < lm.max_concurrency <= HARD_MAX_CONCURRENCY
            and 0 < lm.max_response_bytes <= HARD_MAX_RESPONSE_BYTES
            and 0 < lm.request_timeout_s <= HARD_MAX_TIMEOUT_S
            and lm.max_requests > 0
            and lm.max_steps > 0
            and lm.max_retries >= 0
        ):
            raise PolicyError("limits exceed hard caps or are non-positive")
        parse_ts(lm.deadline_at)
    if (
        b.global_limits.max_concurrency <= 0
        or b.global_limits.max_concurrency > HARD_MAX_CONCURRENCY
    ):
        raise PolicyError("global concurrency invalid")
    if b.approval.ttl_seconds <= 0 or b.approval.ttl_seconds > 3600:
        raise PolicyError("approval ttl invalid")
    if b.health.window <= 0 or b.health.failure_threshold <= 0 or b.health.cooldown_seconds <= 0:
        raise PolicyError("health thresholds invalid")
    digest = sha256_hex(canonical_json(b.model_dump()))
    return Policy(b, digest, caps, ids, fx, orc, lim, org)


class PolicyStore:
    """Re-reads the policy file when it changes. Any failure => PolicyError (fail closed)."""

    def __init__(self, path: str | Path, mode: str):
        self.path = Path(path)
        self.mode = mode
        self._cache: tuple[float, int, dict[str, Any]] | None = None

    def current(self, now: datetime) -> Policy:
        try:
            st = self.path.stat()
            key = (st.st_mtime, st.st_size)
            if self._cache is None or self._cache[:2] != key:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self._cache = (key[0], key[1], raw)
            raw = self._cache[2]
        except (OSError, ValueError) as exc:
            self._cache = None
            raise PolicyError("policy unavailable") from exc
        return parse_policy(raw, self.mode, now)


@dataclass(frozen=True)
class Evaluation:
    status: Literal["allowed", "denied", "awaiting_approval", "halted", "expired"]
    reason_code: str
    digest: str | None = None
    binding: dict[str, Any] | None = None
    capability: Capability | None = None
    requires_approval: bool = False
    policy: Policy | None = None


def plan_binding(
    policy: Policy, run_id: str, identity_ref: str, plan: TestPlan
) -> tuple[dict[str, Any], str]:
    binding = {
        "binding_version": BINDING_VERSION,
        "run_id": run_id,
        "identity_ref": identity_ref,
        "plan": plan.model_dump(),
        "policy": {
            "policy_ref": policy.bundle.policy_ref,
            "revision": policy.bundle.revision,
            "digest": policy.digest,
        },
        "limits": {
            "limits_ref": plan.limits_ref,
            "revision": policy.limits[plan.limits_ref].revision,
            "digest": policy.limits_digest(plan.limits_ref),
        },
        "capability": {
            "capability_ref": plan.capability_ref,
            "digest": policy.capability_digest(plan.capability_ref),
        },
    }
    return binding, sha256_hex(canonical_json(binding))


def evaluate_plan(
    policy: Policy, run_id: str, identity_ref: str, plan: TestPlan, now: datetime
) -> Evaluation:
    """Pure policy evaluation (no approval/halt/limits state). Default deny."""

    def deny(reason: str, status: str = "denied") -> Evaluation:
        return Evaluation(status, reason, policy=policy)  # type: ignore[arg-type]

    if parse_ts(plan.expires_at) <= now:
        return deny("plan_expired", "expired")
    if plan.policy_ref != policy.bundle.policy_ref:
        return deny("policy_ref_mismatch")
    if plan.target_ref != policy.bundle.target_ref:
        return deny("target_not_authorized")
    cap = policy.capabilities.get(plan.capability_ref)
    if cap is None:
        return deny("unknown_capability")
    if cap.effect_class == "prohibited":
        return deny("prohibited_action")
    if cap.kind != "probe":
        return deny("capability_not_executable")
    ident = policy.identities.get(identity_ref)
    if ident is None or plan.capability_ref not in ident.capabilities:
        return deny("identity_not_permitted")
    if plan.fixture_ref not in policy.fixtures or plan.fixture_ref not in cap.allowed_fixture_refs:
        return deny("fixture_not_permitted")
    if plan.oracle_ref not in policy.oracles:
        return deny("unsupported_oracle")
    if plan.evidence_requirements_ref not in policy.bundle.evidence_schemas:
        return deny("unsupported_evidence_schema")
    if plan.evidence_requirements_ref != cap.evidence_schema_id:
        return deny("evidence_schema_mismatch")
    lim = policy.limits.get(plan.limits_ref)
    if lim is None:
        return deny("unknown_limits")
    if parse_ts(lim.deadline_at) <= now:
        return deny("limits_deadline_passed", "expired")
    binding, digest = plan_binding(policy, run_id, identity_ref, plan)
    return Evaluation(
        "allowed",
        "policy_allows",
        digest,
        binding,
        cap,
        requires_approval=cap.requires_approval or cap.risk == "high",
        policy=policy,
    )
