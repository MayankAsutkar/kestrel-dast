"""Controller-owned Contract V1 request types; unknown fields fail closed."""

from datetime import UTC, datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

T = TypeVar("T")
Ref = str


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Envelope(StrictModel, Generic[T]):
    schema_version: Literal["1.0"]
    request_id: str = Field(min_length=1, max_length=128)
    data: T


def utc_timestamp(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("invalid timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != UTC.utcoffset(parsed):
        raise ValueError("timestamp must be UTC")
    return value


class TargetProfile(StrictModel):
    target_ref: str = Field(min_length=1, max_length=256)
    policy_ref: str = Field(min_length=1, max_length=256)
    revision: str = Field(min_length=1, max_length=256)
    identity_refs: list[str] = Field(max_length=32)
    expires_at: str
    environment: Literal["synthetic_lab", "approved_staging"]
    authorized: bool
    _timestamp = field_validator("expires_at")(utc_timestamp)


class ChangeEvent(StrictModel):
    event_id: str = Field(min_length=1, max_length=256)
    target_ref: str = Field(min_length=1, max_length=256)
    revision: str = Field(min_length=1, max_length=256)
    previous_revision: str | None
    observed_at: str
    source: Literal["deploy", "traffic", "bundle", "dns"]
    source_verified: bool
    affected_refs: list[str] = Field(max_length=128)
    evidence_refs: list[str] = Field(max_length=128)
    _timestamp = field_validator("observed_at")(utc_timestamp)


class Limits(StrictModel):
    limits_ref: str = Field(min_length=1, max_length=256)
    deadline_at: str
    max_steps: int = Field(ge=0, le=10000)
    max_requests: int = Field(ge=0, le=10000)
    max_retries: int = Field(ge=0, le=10)
    max_model_calls: int = Field(ge=0, le=10000)
    max_cost_minor: int = Field(ge=0, le=2**63 - 1)
    currency: str = Field(min_length=3, max_length=3)
    _timestamp = field_validator("deadline_at")(utc_timestamp)


class RunRequest(StrictModel):
    target_ref: str = Field(min_length=1, max_length=256)
    revision: str = Field(min_length=1, max_length=256)
    limits_ref: str = Field(min_length=1, max_length=256)
    event_id: str | None = None


class HaltRequest(StrictModel):
    reason_code: str = Field(min_length=1, max_length=128)


class RetestRequest(StrictModel):
    revision: str = Field(min_length=1, max_length=256)
    limits_ref: str = Field(min_length=1, max_length=256)


class ApprovalRequest(StrictModel):
    decision: Literal["approve", "deny"]
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    reason_code: str = Field(min_length=1, max_length=128)


class ApprovalSummary(StrictModel):
    approval_id: str = Field(min_length=1, max_length=256)
    plan_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    target_ref: str = Field(min_length=1, max_length=256)
    policy_ref: str = Field(min_length=1, max_length=256)
    expires_at: str
    status: str = Field(min_length=1, max_length=128)
    _timestamp = field_validator("expires_at")(utc_timestamp)


class AuditRecord(StrictModel):
    audit_ref: str = Field(min_length=1, max_length=256)
    run_id: str = Field(min_length=1, max_length=256)
    plan_id: str | None
    sequence: int = Field(ge=0)
    occurred_at: str
    destination_ref: str = Field(max_length=256)
    decision: str = Field(max_length=128)
    reason_code: str = Field(max_length=128)
    response_status: int | None
    previous_hash: str = Field(max_length=256)
    hash: str = Field(max_length=256)
    _timestamp = field_validator("occurred_at")(utc_timestamp)


class AuditVerification(StrictModel):
    integrity: Literal["valid", "invalid", "unknown"]
    record_count: int = Field(ge=0)
    checked_at: str
    completeness: Literal["verified", "unknown"]
    _timestamp = field_validator("checked_at")(utc_timestamp)


class Page(StrictModel, Generic[T]):
    items: list[T] = Field(max_length=100)
    next_cursor: str | None = Field(max_length=256)
