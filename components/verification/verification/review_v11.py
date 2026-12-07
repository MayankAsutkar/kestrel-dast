"""Unratified, offline-only DTOs for joint D03/D05 review.

These types are deliberately not imported by the API, Warden client, readiness
checks, planning or triage.  Decoding a value using them proves only its shape;
it does not verify source identity, authority, freshness, controls, a digest,
or an ownership finding.  Do not wire them into a live endpoint or advertise
their schema until the affected owners and an independent reviewer approve the
contract and the corresponding runtime trust and safety checks.
"""

from typing import Literal

from pydantic import field_validator

from .contracts import EvidenceRecord, Ref, Strict, UTCStamp, VerifyInput
from .planning import Digest


class ReviewVerifyInput(VerifyInput):
    """Option B shape only; V1 remains strict and does not accept this field."""

    authorization_digest: Digest | None = None

    @field_validator("authorization_digest", mode="before")
    @classmethod
    def reject_explicit_null(cls, value):
        if value is None:
            raise ValueError("authorization_digest must be omitted or a digest")
        return value


class ReviewOwnershipMeasurement(Strict):
    """Proposed reviewed capability output, not a proof or a verdict."""

    schema_ref: Literal["ownership-corroborated.v1"]
    resource_ref: Ref
    identity_ref: Ref
    snapshot_ref: Ref
    authorization_digest: Digest
    positive_control_passed: bool
    negative_control_passed: bool
    authentication_valid: bool
    observation_complete: bool
    primary_source_ref: Ref
    primary_observed_at: UTCStamp
    observed_access: bool | None
    readback_source_ref: Ref
    readback_observed_at: UTCStamp
    readback_access: bool | None


class ReviewEvidenceRecord(EvidenceRecord):
    """The proposed integrated shape excludes fixture-labelled records.

    The source field remains an assertion requiring authenticated provenance;
    parsing this type does not establish a trusted source.
    """

    source: Literal["actual_lab", "approved_staging"]


class ReviewEvidence(Strict):
    record: ReviewEvidenceRecord
    measurement: ReviewOwnershipMeasurement


class SyntheticReviewEvidenceRecord(ReviewEvidenceRecord):
    source: Literal["test_fixture"]


class SyntheticReviewEvidence(Strict):
    record: SyntheticReviewEvidenceRecord
    measurement: ReviewOwnershipMeasurement


def validate_candidate_evidence(value, *, expected, now, synthetic_only=False):
    """Offline binding validator. Expected values must come from reviewed state.

    This returns evidence eligibility, never a vulnerability verdict. It is not
    connected to an API or integrated readiness.
    """
    import hashlib
    import json
    from datetime import datetime

    evidence = (
        SyntheticReviewEvidence if synthetic_only else ReviewEvidence
    ).model_validate(value)
    record, measurement = evidence.record, evidence.measurement
    for name in ("run_id", "target_ref", "revision", "plan_id", "oracle_ref"):
        if getattr(record, name) != expected[name]:
            raise ValueError("record binding mismatch")
    for name in (
        "resource_ref",
        "identity_ref",
        "snapshot_ref",
        "authorization_digest",
    ):
        if getattr(measurement, name) != expected[name]:
            raise ValueError("measurement binding mismatch")
    encoded = json.dumps(
        measurement.model_dump(),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()
    if hashlib.sha256(encoded).hexdigest() != record.artifact_digest:
        raise ValueError("artifact digest mismatch")
    sources = {measurement.primary_source_ref, measurement.readback_source_ref}
    if len(sources) != 2 or not sources <= set(record.provenance_refs):
        raise ValueError("independent provenance missing")
    if not record.audit_refs or len(set(record.audit_refs)) != len(record.audit_refs):
        raise ValueError("audit provenance missing")
    times = [
        datetime.fromisoformat(measurement.primary_observed_at),
        datetime.fromisoformat(measurement.readback_observed_at),
    ]
    issued = datetime.fromisoformat(expected["issued_at"])
    observed = datetime.fromisoformat(record.observed_at)
    if not all(issued <= stamp <= observed <= now for stamp in times):
        raise ValueError("stale evidence")
    if now >= datetime.fromisoformat(expected["expires_at"]):
        raise ValueError("review expired")
    complete = (
        measurement.positive_control_passed
        and measurement.negative_control_passed
        and measurement.authentication_valid
        and measurement.observation_complete
    )
    return (
        "eligible_for_review"
        if complete
        and measurement.observed_access is not None
        and measurement.observed_access == measurement.readback_access
        else "inconclusive"
    )
