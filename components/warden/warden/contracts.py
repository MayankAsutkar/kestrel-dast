"""Typed wire contracts for Kestrel v1.0 (Warden subset). Strict: unknown fields are rejected."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "1.0"
REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:\-]{0,127}$")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def parse_ts(value: str) -> datetime:
    if not value.endswith("Z"):
        raise ValueError("timestamp must be UTC ISO 8601 ending in Z")
    return datetime.fromisoformat(value[:-1] + "+00:00").astimezone(UTC)


def canonical_json(obj: Any) -> bytes:
    """Sorted keys, compact separators, UTF-8, no NaN (contract canonicalization rule)."""
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _check_ref(v: str) -> str:
    if not REF_RE.match(v):
        raise ValueError("invalid reference format")
    return v


class TestPlan(Strict):
    __test__ = False  # not a pytest class
    schema_version: Literal["1.0"]
    plan_id: str
    target_ref: str
    snapshot_ref: str
    policy_ref: str
    invariant_ref: str
    capability_ref: str
    fixture_ref: str
    oracle_ref: str
    limits_ref: str
    expires_at: str
    evidence_requirements_ref: str

    @field_validator(
        "plan_id",
        "target_ref",
        "snapshot_ref",
        "policy_ref",
        "invariant_ref",
        "capability_ref",
        "fixture_ref",
        "oracle_ref",
        "limits_ref",
        "evidence_requirements_ref",
    )
    @classmethod
    def _refs(cls, v: str) -> str:
        return _check_ref(v)

    @field_validator("expires_at")
    @classmethod
    def _ts(cls, v: str) -> str:
        parse_ts(v)
        return v


class AuthorizeRequest(Strict):
    run_id: str
    test_plan: TestPlan
    identity_ref: str

    @model_validator(mode="before")
    @classmethod
    def _plan_alias(cls, data: Any) -> Any:
        """Peer compatibility (decision W-D08): the Controller sends the TestPlan as `plan`, the
        contract appendix says `TestPlan`. Exactly one spelling is accepted. The digest binds the
        plan content, never the field name, so this grants no authority."""
        if isinstance(data, dict) and "plan" in data:
            if "test_plan" in data:
                raise ValueError("send exactly one of plan/test_plan")
            data = {**data, "test_plan": data["plan"]}
            del data["plan"]
        return data

    @field_validator("run_id", "identity_ref")
    @classmethod
    def _refs(cls, v: str) -> str:
        return _check_ref(v)


class ObserveRequest(Strict):
    run_id: str
    target_ref: str
    identity_ref: str
    approved_observation_capability_ref: str
    limits_ref: str

    @field_validator(
        "run_id", "target_ref", "identity_ref", "approved_observation_capability_ref", "limits_ref"
    )
    @classmethod
    def _refs(cls, v: str) -> str:
        return _check_ref(v)


class ApprovalDecisionRequest(Strict):
    decision: Literal["approve", "deny"]
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    reason_code: str = Field(pattern=r"^[a-z0-9_]{1,64}$")


class HaltRequest(Strict):
    reason_code: str = Field(pattern=r"^[a-z0-9_]{1,64}$")


class ReconcileRequest(Strict):
    resolution: Literal["no_effect_confirmed", "effect_confirmed"]
    reason_code: str = Field(pattern=r"^[a-z0-9_]{1,64}$")


class PolicyDecision(Strict):
    decision_id: str
    plan_id: str
    plan_digest: str
    allowed: bool
    status: Literal["allowed", "denied", "awaiting_approval", "halted", "expired"]
    reason_code: str
    audit_ref: str
    evaluated_at: str


class Approval(Strict):
    approval_id: str
    plan_digest: str
    target_ref: str
    policy_ref: str
    reviewer_ref: str | None
    decision: Literal["approve", "deny"] | None
    expires_at: str
    reason_code: str | None


EXECUTE_STATUSES = (
    "completed",
    "denied",
    "awaiting_approval",
    "halted",
    "budget_exhausted",
    "expired",
    "invalid_schema",
    "unsupported",
    "dependency_unavailable",
    "failed",
)


def envelope_ok(request_id: str, data: Any) -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "request_id": request_id, "data": data}


def envelope_err(request_id: str, code: str, message: str, retryable: bool = False) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "request_id": request_id,
        "error": {"code": code, "message": message, "retryable": retryable},
    }
