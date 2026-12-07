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
