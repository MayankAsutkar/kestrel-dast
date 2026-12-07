"""Strict mirrors of how the PEER components parse Warden's responses.

Copied (reduced to the Warden-facing models) from baseline d8ee9d1:
  * Verification: components/verification/verification/contracts.py (Health, Capabilities,
    EvidenceRecord, Envelope) and verification/core.py (FixtureEvidence shape).
  * Controller:   components/controller/controller/orchestration.py (PolicyDecision,
    ExecutionResult) and controller/contracts.py (ApprovalSummary, Page).
They are mirrors, not imports: a peer change must be re-mirrored deliberately. A mirror proves
only that Warden's *bytes* satisfy the peer's parser, not that the peers are integrated."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Ref = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
UTC_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)$")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class V_Envelope(Strict):
    schema_version: Literal["1.0"]
    request_id: Ref
    data: dict


class V_Health(Strict):
    mode: Literal["standalone", "integrated", "unknown"]
    revision: Ref
    contract_version: Literal["1.0"]
    readiness: bool
    supported_capabilities: list[Ref]


class V_Capabilities(V_Health):
    evidence_schema_ids: list[Ref]


class V_EvidenceRecord(Strict):
    evidence_ref: Ref
    run_id: Ref
    target_ref: Ref
    revision: Ref
    plan_id: Ref
    oracle_ref: Ref
    observed_at: str
    control_outcome: Literal["pass", "fail", "unknown"]
    result_summary: Annotated[str, Field(max_length=500)]
    provenance_refs: list[Ref]
    audit_refs: list[Ref]
    artifact_digest: Digest
    source: Literal["actual_lab", "approved_staging", "test_fixture"]


class V_Evidence(Strict):
    """Verification reads `{record, measurement}`; `measurement.schema_ref` must be one it knows."""

    record: V_EvidenceRecord
    measurement: dict


class C_PolicyDecision(Strict):
    decision_id: Annotated[str, Field(min_length=1, max_length=256)]
    plan_id: Annotated[str, Field(min_length=1, max_length=256)]
    plan_digest: Digest
    allowed: bool
    status: Literal["allowed", "denied", "awaiting_approval", "halted", "expired"]
    reason_code: Annotated[str, Field(min_length=1, max_length=256)]
    audit_ref: Annotated[str, Field(min_length=1, max_length=256)]
    evaluated_at: str


class C_ExecutionResult(Strict):
    status: Annotated[str, Field(min_length=1, max_length=128)]
    reason_code: Annotated[str, Field(min_length=1, max_length=256)]
    evidence_refs: Annotated[list[str], Field(max_length=128)]
    audit_refs: Annotated[list[str], Field(max_length=128)]


class C_ApprovalSummary(Strict):
    approval_id: Annotated[str, Field(min_length=1, max_length=256)]
    plan_digest: Digest
    target_ref: Annotated[str, Field(min_length=1, max_length=256)]
    policy_ref: Annotated[str, Field(min_length=1, max_length=256)]
    expires_at: str
    status: Annotated[str, Field(min_length=1, max_length=128)]


class C_AuditRecord(Strict):
    audit_ref: Annotated[str, Field(min_length=1, max_length=256)]
    run_id: Annotated[str, Field(min_length=1, max_length=256)]
    plan_id: str | None
    sequence: Annotated[int, Field(ge=0)]
    occurred_at: str
    destination_ref: Annotated[str, Field(max_length=256)]
    decision: Annotated[str, Field(max_length=128)]
    reason_code: Annotated[str, Field(max_length=128)]
    response_status: int | None
    previous_hash: Annotated[str, Field(max_length=256)]
    hash: Annotated[str, Field(max_length=256)]
