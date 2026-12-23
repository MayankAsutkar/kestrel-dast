"""Strict Contract V1 response DTOs consumed from the Controller.

Every upstream response is validated against these models before the UI sees
it. Unknown fields, wrong types, non-UTC timestamps and out-of-range values
fail closed (the product reports ``invalid_upstream`` instead of rendering a
partially understood record). Field names follow ``01_CONTRACT_V1.md``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

T = TypeVar("T")


def _utc(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != UTC.utcoffset(parsed):
        raise ValueError("timestamp must be UTC")
    return value


UtcTimestamp = Annotated[str, Field(max_length=64), AfterValidator(_utc)]
Ref = Annotated[str, Field(min_length=1, max_length=256)]
OptRef = Annotated[str, Field(max_length=256)]
ShortText = Annotated[str, Field(max_length=512)]
BoundedText = Annotated[str, Field(max_length=2048)]
RefList = Annotated[list[Ref], Field(max_length=128)]
Confidence = Annotated[float, Field(ge=0, le=1)] | None
NonNegative = Annotated[int, Field(ge=0)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class CandidateReceipt(Strict):
    receipt_id: Ref
    run_id: Ref
    plan_id: Ref
    target_ref: Ref
    state: Literal["in_flight", "completed", "failed", "cancelled", "interrupted"]
    outcome: Literal[
        "in_flight",
        "uncertain",
        "completed",
        "failed",
        "reconciled_no_effect_confirmed",
        "reconciled_effect_confirmed",
    ]
    started_ms: NonNegative
    ended_ms: NonNegative | None
    reconciled_by: Ref | None
    replay_blocked: bool


class Envelope(Strict):
    schema_version: Literal["1.0"]
    request_id: Annotated[str, Field(min_length=1, max_length=128)]
    data: dict | list


class ErrorBody(Strict):
    code: Annotated[str, Field(min_length=1, max_length=64)]
    message: Annotated[str, Field(max_length=512)]
    retryable: bool


class ErrorEnvelope(Strict):
    schema_version: Literal["1.0"]
    request_id: Annotated[str, Field(min_length=1, max_length=128)]
    error: ErrorBody


class Page(Strict, Generic[T]):
    items: Annotated[list[T], Field(max_length=100)]
    next_cursor: Annotated[str, Field(max_length=256)] | None


class Health(Strict):
    mode: Annotated[str, Field(max_length=64)]
    revision: Annotated[str, Field(max_length=128)]
    contract_version: Literal["1.0"]
    ready: bool


class Capabilities(Health):
    capabilities: Annotated[list[Annotated[str, Field(max_length=128)]], Field(max_length=64)]


class DemoWorkspace(Strict):
    revisions: dict[Annotated[str, Field(pattern=r"^lab-[1-9]$")], Literal["r1", "r2"]]
    run_ids: Annotated[list[Annotated[str, Field(pattern=r"^fx-run-[0-9]{4,16}$")]], Field(max_length=50)]


class TargetProfile(Strict):
    target_ref: Ref
    policy_ref: Ref
    revision: Ref
    identity_refs: Annotated[list[Ref], Field(max_length=32)]
    expires_at: UtcTimestamp
    environment: Literal["synthetic_lab", "approved_staging"]
    authorized: bool


class TargetRegistered(Strict):
    target_ref: Ref
    readiness: Annotated[str, Field(min_length=1, max_length=64)]


class RunStarted(Strict):
    run_id: Ref
    status: Annotated[str, Field(min_length=1, max_length=64)]


class Run(Strict):
    run_id: Ref
    target_ref: Ref
    revision: Ref
    status: Annotated[str, Field(min_length=1, max_length=64)]
    stage: Annotated[str, Field(max_length=64)] | None
    started_at: UtcTimestamp | None
    ended_at: UtcTimestamp | None


class RunEvent(Strict):
    event_id: Ref
    run_id: Ref
    seq: Annotated[int, Field(ge=1)]
    occurred_at: UtcTimestamp
    stage: Annotated[str, Field(max_length=64)]
    status: Annotated[str, Field(max_length=64)]
    reason_code: Annotated[str, Field(max_length=128)]
    evidence_refs: RefList
    source: Literal["actual", "fixture", "recorded"]
    summary: ShortText


class Endpoint(Strict):
    endpoint_ref: Ref
    method: Annotated[str, Field(min_length=1, max_length=16)]
    route_template: Annotated[str, Field(min_length=1, max_length=1024)]
    roles: Annotated[list[Annotated[str, Field(max_length=128)]], Field(max_length=64)]
    first_seen: UtcTimestamp
    last_seen: UtcTimestamp | None
    sources: Annotated[list[Annotated[str, Field(max_length=64)]], Field(max_length=16)]
    classification: Literal["active", "zombie", "shadow", "unknown"]
    evidence_refs: RefList
    traffic_window_days: NonNegative | None
    reachable: bool | None
    auth_exposure: Literal["required", "not_required", "unknown"]
    data_categories: Annotated[list[Annotated[str, Field(max_length=128)]], Field(max_length=64)]
    version_risk: Literal["known", "unknown"]
    owner_ref: OptRef | None
    recommendation: BoundedText


class GraphNode(Strict):
    id: Ref
    kind: Annotated[str, Field(max_length=64)]
    evidence_refs: RefList
    confidence: Confidence


class GraphEdge(Strict):
    source_ref: Ref
    target_ref: Ref
    relation: Annotated[str, Field(max_length=128)]
    evidence_refs: RefList
    confidence: Confidence


class GraphSnapshot(Strict):
    snapshot_ref: Ref
    target_ref: Ref
    revision: Ref
    created_at: UtcTimestamp
    endpoints: Annotated[list[Endpoint], Field(max_length=5000)]
    nodes: Annotated[list[GraphNode], Field(max_length=10000)]
    edges: Annotated[list[GraphEdge], Field(max_length=20000)]
    capability_refs: Annotated[list[Ref], Field(max_length=1000)]
    observation_refs: Annotated[list[Ref], Field(max_length=10000)]


FindingStatus = Literal["candidate", "inconclusive", "confirmed", "review_required", "resolved", "reopened"]
Severity = Literal["critical", "high", "medium", "low", "unknown"]


class Finding(Strict):
    finding_id: Ref
    fingerprint: Ref
    target_ref: Ref
    revision: Ref
    invariant_ref: Ref
    title: ShortText
    status: FindingStatus
    severity: Severity
    confidence: Confidence
    evidence_refs: RefList
    owner_ref: OptRef | None
    business_impact: BoundedText
    suggested_fix: BoundedText
    updated_at: UtcTimestamp


class UsageRecord(Strict):
    run_id: Ref
    model_calls: NonNegative
    input_tokens: NonNegative
    output_tokens: NonNegative
    cached_tokens: NonNegative
    actual_minor: NonNegative
    reserved_minor: NonNegative
    uncertain_minor: NonNegative
    currency: Annotated[str, Field(min_length=3, max_length=3)]
    pricing_ref: OptRef | None
    mode: Literal["rule_only", "local", "cloud"]
    measurement_source: Literal["actual", "estimate", "fixture"]


class AuditRecord(Strict):
    audit_ref: Ref
    run_id: Ref
    plan_id: OptRef | None
    sequence: NonNegative
    occurred_at: UtcTimestamp
    destination_ref: OptRef
    decision: Annotated[str, Field(max_length=128)]
    reason_code: Annotated[str, Field(max_length=128)]
    response_status: Annotated[int, Field(ge=100, le=599)] | None
    previous_hash: OptRef
    hash: OptRef


class AuditVerification(Strict):
    integrity: Literal["valid", "invalid", "unknown"]
    record_count: NonNegative
    checked_at: UtcTimestamp
    completeness: Literal["verified", "unknown"]


class AuditPage(Page[AuditRecord]):
    verification: AuditVerification


class ApprovalSummary(Strict):
    approval_id: Ref
    plan_digest: Digest
    target_ref: Ref
    policy_ref: Ref
    expires_at: UtcTimestamp
    status: Annotated[str, Field(min_length=1, max_length=128)]


class Approval(Strict):
    approval_id: Ref
    plan_digest: Digest
    target_ref: Ref
    policy_ref: Ref
    reviewer_ref: Ref
    decision: Literal["approve", "deny"]
    expires_at: UtcTimestamp
    reason_code: Annotated[str, Field(min_length=1, max_length=128)]


class HaltResult(Strict):
    status: Annotated[str, Field(min_length=1, max_length=64)]
    halt_ref: Ref
    # Controller V1 returns only status + halt_ref. Warden's count is optional
    # here so that a later contract revision can surface it; absent = unknown.
    in_flight_count: NonNegative | None = None


# Request bodies the browser may send (validated before forwarding).


class RunRequest(Strict):
    target_ref: Ref
    revision: Ref
    limits_ref: Ref
    event_id: Ref | None = None


class HaltRequest(Strict):
    reason_code: Annotated[str, Field(min_length=1, max_length=128)]


class RetestRequest(Strict):
    revision: Ref
    limits_ref: Ref


class FixtureRetest(Strict):
    source: Literal["fixture"]
    finding_id: Annotated[Ref, Field(pattern=r"^fx-finding-fx-run-[0-9]+-[0-9]+$")]
    invariant_ref: Ref
    target_ref: Ref
    previous_revision: Ref
    revision: Ref
    outcome: Literal["fixed", "still_present", "inconclusive", "unavailable"]
    evidence_refs: RefList

    @model_validator(mode="after")
    def check_outcome(self):
        if self.previous_revision == self.revision:
            raise ValueError("a retest needs a different revision")
        if self.outcome in {"fixed", "still_present"} and not any(ref.strip() for ref in self.evidence_refs):
            raise ValueError("a decisive synthetic outcome needs evidence references")
        return self


class FixtureRetests(Strict):
    run_id: Ref
    items: Annotated[list[FixtureRetest], Field(max_length=1)]


class ApprovalDecisionRequest(Strict):
    decision: Literal["approve", "deny"]
    plan_digest: Digest
    reason_code: Annotated[str, Field(min_length=1, max_length=128)]


class CandidateKbisInputs(Strict):
    impact_weight: float
    exposure_factor: float
    business_factor: float


class CandidateKbis(Strict):
    methodology: ShortText
    supplemental_score: float
    inputs: CandidateKbisInputs
    disclaimer: BoundedText


class CandidateControls(Strict):
    positive_control_passed: bool
    negative_control_passed: bool
    authentication_valid: bool
    observation_complete: bool
    primary_source_ref: Ref
    readback_source_ref: Ref


class CandidateProofExplanation(Strict):
    summary: BoundedText
    controls_and_corroboration: CandidateControls
    reviewed_relationship: Literal["private", "shared", "delegated"]
    supplemental_kbis: CandidateKbis | None = None


class CandidateProvenance(Strict):
    evidence_ref: Ref | None = None
    run_id: Ref | None = None
    target_ref: Ref | None = None
    revision: Ref | None = None
    plan_id: Ref | None = None
    oracle_ref: Ref | None = None
    authorization_digest: Digest | None = None
    provenance_refs: RefList = Field(default_factory=list)
    audit_refs: RefList = Field(default_factory=list)
    policy_ref: OptRef | None = None
    policy_revision: OptRef | NonNegative | None = None
    context_digest: Digest | None = None
    operation_id: OptRef | None = None
    policy_digest: Digest | None = None
    limits_digest: Digest | None = None


class CandidateFindingSummary(Strict):
    finding_id: Ref
    fingerprint: Ref
    target_ref: Ref
    revision: Ref
    invariant_ref: Ref
    title: ShortText
    status: Literal["candidate", "inconclusive", "review_required", "resolved", "reopened"]
    severity: Severity
    verified_live_finding: Literal[False]
    source: Literal["test_fixture", "actual_lab", "approved_staging"]
    evidence_refs: RefList
    owner_ref: OptRef | None
    business_impact: BoundedText
    suggested_fix: BoundedText
    updated_at: UtcTimestamp


class CandidateRetestSummary(Strict):
    finding_id: Ref | None = None
    revision: Ref | None = None
    outcome: Literal["fixed", "still_present", "inconclusive", "unsupported"]
    reason_code: Annotated[str, Field(max_length=128)]
    evaluated_at: UtcTimestamp | None = None


class CandidateVerificationData(Strict):
    status: Literal[
        "eligible_for_review",
        "candidate",
        "review_required",
        "not_observed",
        "inconclusive",
        "unsupported",
        "blocked",
        "resolved",
        "reopened",
    ]
    source: Literal["test_fixture", "actual_lab", "approved_staging", "unknown"]
    verified_live_finding: Literal[False] = False
    outcome: Literal["violation", "secure", "inconclusive", "unsupported", "blocked"] | None = None
    reason_code: Annotated[str, Field(max_length=128)] | None = None
    evidence_grade: Literal["observed", "corroborated"] | None = None
    finding: CandidateFindingSummary | None = None
    retest: CandidateRetestSummary | None = None
    proof_explanation: CandidateProofExplanation | None = None
    provenance: CandidateProvenance | None = None
    redacted: bool = True
    evaluated_at: UtcTimestamp | None = None


class CandidateEvidence(Strict):
    status: Literal["available", "unavailable", "unsupported"]
    reason_code: Annotated[str, Field(max_length=128)] | None = None
    data: CandidateVerificationData | None = None

    @model_validator(mode="after")
    def check_state(self):
        if self.status == "unavailable" and self.data is not None:
            raise ValueError("unavailable evidence cannot include data")
        if self.status == "available" and self.data is None:
            raise ValueError("available evidence requires data")
        if self.status == "unsupported" and self.data is None and not self.reason_code:
            raise ValueError("unsupported evidence requires reason_code or data")
        return self
