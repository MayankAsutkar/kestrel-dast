"""Trusted review records for the offline ownership fixture adapter.

Only local fixture provisioning may install these records. A review describes one
synthetic actor, run, snapshot and revision. It supplies the expected relationship
and limits independently of observations; no record here grants live authority.
"""

from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from .contracts import Limits, Ref, Strict, UTCStamp, parse_utc

POLICY = "fixture-ownership-policy-v1"
INVARIANT = "ownership-v1"
CAPABILITY = "fixture-ownership-measurements-v1"
ORACLE = "ownership-oracle-v1"
SCHEMA = "fixture-ownership-schema-v2"


class ResourcePolicy(Strict):
    resource_ref: Ref
    fixture_ref: Ref
    scope_ref: Ref
    root_cause_ref: Ref
    relationship: Literal["private", "shared", "delegated"]
    impact: Literal["ordinary", "sensitive", "unknown"]
    owner_ref: Ref | None

    @property
    def expected_access(self) -> bool:
        """The selected non-owner has access only through an explicit exception."""
        return self.relationship in ("shared", "delegated")


class FixtureReview(Strict):
    source: Literal["test_fixture"]
    decision: Literal["approved", "denied"]
    reviewer_ref: Ref
    policy_ref: Literal["fixture-ownership-policy-v1"]
    policy_revision: Ref
    limits_revision: Ref
    run_id: Ref
    identity_ref: Ref
    role: Literal["synthetic_reader"]
    target_ref: Ref
    revision: Ref
    revision_index: Annotated[int, Field(ge=1)]
    snapshot_ref: Ref
    snapshot_digest: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    reviewed_at: UTCStamp
    expires_at: UTCStamp
    limits: Limits
    resources: Annotated[
        tuple[ResourcePolicy, ...], Field(min_length=1, max_length=128)
    ]
    retest_finding_id: Ref | None = None

    @field_validator("resources", mode="before")
    @classmethod
    def freeze_resources(cls, value):
        # Accept the serialized array while keeping the installed value immutable.
        return tuple(value) if isinstance(value, list) else value

    @model_validator(mode="after")
    def validate_review(self):
        if self.identity_ref == self.reviewer_ref:
            raise ValueError("the fixture custodian and observed actor must differ")
        if parse_utc(self.reviewed_at) >= min(
            parse_utc(self.expires_at), parse_utc(self.limits.deadline_at)
        ):
            raise ValueError(
                "the review must start before its expiry and budget deadline"
            )
        if self.limits.max_model_calls or self.limits.max_cost_minor:
            raise ValueError("fixture reviews support only rules-only processing")
        if len({entry.resource_ref for entry in self.resources}) != len(self.resources):
            raise ValueError("each resource must resolve unambiguously")
        if len({entry.fixture_ref for entry in self.resources}) != len(self.resources):
            raise ValueError(
                "a fixture reference cannot identify multiple resources in a review"
            )
        return self
