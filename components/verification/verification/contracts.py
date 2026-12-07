"""Strict local interpretation of Kestrel v1.0 DTOs."""

import re
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

Ref = Annotated[
    str, Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
]
Text = Annotated[str, Field(max_length=500)]
Count = Annotated[int, Field(ge=0)]
Confidence = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


def parse_utc(value: str) -> datetime:
    if not re.fullmatch(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)", value
    ):
        raise ValueError("UTC ISO timestamp required")
    result = datetime.fromisoformat(value)
    if result.tzinfo is None or result.utcoffset().total_seconds() != 0:
        raise ValueError("UTC timestamp required")
    return result


def validate_utc(value: str) -> str:
    parse_utc(value)
    return value


UTCStamp = Annotated[str, AfterValidator(validate_utc)]


def now_utc() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class TargetProfile(Strict):
    target_ref: Ref
    policy_ref: Ref
    revision: Ref
    identity_refs: list[Ref]
    expires_at: UTCStamp
    environment: Literal["synthetic_lab", "approved_staging"]
    authorized: bool


class Endpoint(Strict):
    endpoint_ref: Ref
    method: Ref
    route_template: Annotated[str, Field(min_length=1, max_length=500)]
    roles: list[Ref]
    first_seen: UTCStamp
    last_seen: UTCStamp | None
    sources: list[Ref]
    classification: Literal["active", "zombie", "shadow", "unknown"]
    evidence_refs: list[Ref]
    traffic_window_days: Count | None
    reachable: bool | None
    auth_exposure: Literal["required", "not_required", "unknown"]
    data_categories: list[Ref]
    version_risk: Literal["known", "unknown"]
    owner_ref: Ref | None
    recommendation: Text


class Node(Strict):
    id: Ref
    kind: Ref
    evidence_refs: list[Ref]
    confidence: Confidence | None


class Edge(Strict):
    source_ref: Ref
    target_ref: Ref
    relation: Ref
    evidence_refs: list[Ref]
    confidence: Confidence | None


class GraphSnapshot(Strict):
    snapshot_ref: Ref
    target_ref: Ref
    revision: Ref
    created_at: UTCStamp
    endpoints: list[Endpoint]
    nodes: list[Node]
    edges: list[Edge]
    capability_refs: list[Ref]
    observation_refs: list[Ref]


class Limits(Strict):
    limits_ref: Ref
    deadline_at: UTCStamp
    max_steps: Count
    max_requests: Count
    max_retries: Count
    max_model_calls: Count
    max_cost_minor: Count
    currency: Ref


class ImpactSet(Strict):
    target_ref: Ref
    previous_snapshot_ref: Ref | None
    snapshot_ref: Ref
    affected_refs: list[Ref]
    evidence_refs: list[Ref]
    completeness: Literal["complete", "partial", "unknown"]


class TestPlan(Strict):
    __test__ = False
    schema_version: Literal["1.0"]
    plan_id: Ref
    target_ref: Ref
    snapshot_ref: Ref
    policy_ref: Ref
    invariant_ref: Ref
    capability_ref: Ref
    fixture_ref: Ref
    oracle_ref: Ref
    limits_ref: Ref
    expires_at: UTCStamp
    evidence_requirements_ref: Ref


class EvidenceRecord(Strict):
    evidence_ref: Ref
    run_id: Ref
    target_ref: Ref
    revision: Ref
    plan_id: Ref
    oracle_ref: Ref
    observed_at: UTCStamp
    control_outcome: Literal["pass", "fail", "unknown"]
    result_summary: Annotated[str, Field(max_length=500)]
    provenance_refs: list[Ref]
    audit_refs: list[Ref]
    artifact_digest: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    source: Literal["actual_lab", "approved_staging", "test_fixture"]


class PlanInput(Strict):
    run_id: Ref
    target_profile: TargetProfile
    graph_snapshot: GraphSnapshot
    limits: Limits
    impact_set: ImpactSet | None = None
    model_suggestion_refs: list[Ref] = Field(default_factory=list, max_length=20)


class VerifyInput(Strict):
    run_id: Ref
    test_plan: TestPlan
    evidence_refs: list[Ref] = Field(max_length=20)
    revision: Ref


class Finding(Strict):
    finding_id: Ref
    fingerprint: Ref
    target_ref: Ref
    revision: Ref
    invariant_ref: Ref
    title: Text
    status: Literal[
        "candidate",
        "inconclusive",
        "confirmed",
        "review_required",
        "resolved",
        "reopened",
    ]
    severity: Literal["critical", "high", "medium", "low", "unknown"]
    confidence: Confidence | None
    evidence_refs: list[Ref]
    owner_ref: Ref | None
    business_impact: Text
    suggested_fix: Text
    updated_at: UTCStamp


class RetestResult(Strict):
    retest_id: Ref
    finding_id: Ref
    revision: Ref
    plan_id: Ref
    outcome: Literal["fixed", "still_present", "inconclusive", "blocked"]
    evidence_refs: list[Ref]
    evaluated_at: UTCStamp
    reason_code: Ref


class Envelope(Strict):
    schema_version: Literal["1.0"]
    request_id: Ref
    data: dict


class RetestPlanInput(Strict):
    finding: Finding
    graph_snapshot: GraphSnapshot
    target_profile: TargetProfile
    limits: Limits


class RetestResultInput(Strict):
    finding: Finding
    test_plan: TestPlan
    evidence_refs: list[Ref] = Field(max_length=20)
    revision: Ref


class PlanResponse(Strict):
    plans: list[TestPlan]
    unsupported_refs: list[Ref]
    reason_codes: list[Ref]


class VerifyResponse(Strict):
    finding: Finding | None
    status: Literal[
        "candidate",
        "review_required",
        "reopened",
        "not_observed",
        "inconclusive",
        "unsupported",
        "blocked",
    ]
    reason_code: Ref


class Health(Strict):
    mode: Literal["standalone", "integrated", "unknown"]
    revision: Ref
    contract_version: Literal["1.0"]
    readiness: bool
    supported_capabilities: list[Ref]


class Capabilities(Health):
    evidence_schema_ids: list[Ref]
