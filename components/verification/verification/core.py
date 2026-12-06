"""Offline ownership proof and triage."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from .contracts import EvidenceRecord, Ref, Strict, UTCStamp, VerifyInput, parse_utc
from .planning import Binding, Digest, digest, plan
from .policy import CAPABILITY, ORACLE, POLICY, SCHEMA, ResourcePolicy
from .triage import candidate

__all__ = [
    "CAPABILITY",
    "ORACLE",
    "POLICY",
    "SCHEMA",
    "FixtureEvidence",
    "OwnershipMeasurement",
    "Verdict",
    "candidate",
    "digest",
    "ownership_oracle",
    "plan",
    "retest_outcome",
    "verify",
]


class OwnershipMeasurement(Strict):
    """Versioned material from two synthetic observation sources for one binding."""

    schema_ref: Literal["fixture-ownership-schema-v2"]
    resource_ref: Ref
    identity_ref: Ref
    snapshot_ref: Ref
    plan_digest: Digest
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


class FixtureEvidence(Strict):
    record: EvidenceRecord
    measurement: OwnershipMeasurement


@dataclass(frozen=True)
class Verdict:
    outcome: Literal["violation", "secure", "inconclusive"]
    reason: str
    grade: Literal["observed", "corroborated"] | None = None


def ownership_oracle(m: OwnershipMeasurement, policy: ResourcePolicy) -> Verdict:
    if m.resource_ref != policy.resource_ref:
        return Verdict("inconclusive", "provenance_mismatch")
    if not m.authentication_valid:
        return Verdict("inconclusive", "authentication_failed")
    if not (m.positive_control_passed and m.negative_control_passed):
        return Verdict("inconclusive", "failed_control")
    if not m.observation_complete or m.observed_access is None:
        return Verdict("inconclusive", "insufficient_evidence")
    if m.readback_source_ref == m.primary_source_ref or m.readback_access is None:
        return Verdict("inconclusive", "missing_corroboration", "observed")
    if m.readback_access != m.observed_access:
        return Verdict("inconclusive", "conflicting_observations", "observed")
    if m.observed_access == policy.expected_access:
        return Verdict("secure", "fixture_expected_behavior", "corroborated")
    if m.observed_access:
        return Verdict("violation", "fixture_ownership_violation", "corroborated")
    # An unexpected denial of legitimate access does not demonstrate isolation.
    return Verdict("inconclusive", "unexpected_denial", "corroborated")


def _verify_record(item: FixtureEvidence, binding: Binding, now: datetime) -> Verdict:
    r, m = item.record, item.measurement
    if m.schema_ref != binding.plan.evidence_requirements_ref:
        return Verdict("inconclusive", "unsupported_schema")
    if r.source != "test_fixture":
        return Verdict("inconclusive", "invalid_fixture_provenance")
    if (r.run_id, r.revision, r.target_ref, r.plan_id, r.oracle_ref) != (
        binding.run_id,
        binding.revision,
        binding.plan.target_ref,
        binding.plan.plan_id,
        ORACLE,
    ) or (m.resource_ref, m.identity_ref, m.snapshot_ref, m.plan_digest) != (
        binding.resource_ref,
        binding.identity_ref,
        binding.plan.snapshot_ref,
        binding.plan_digest,
    ):
        return Verdict("inconclusive", "provenance_mismatch")
    sources = set(r.provenance_refs)
    if (
        not r.audit_refs
        or len(set(r.audit_refs)) != len(r.audit_refs)
        or len(sources) != len(r.provenance_refs)
        or not {m.primary_source_ref, m.readback_source_ref} <= sources
    ):
        return Verdict("inconclusive", "invalid_fixture_provenance")
    if r.artifact_digest != digest(m.model_dump()):
        return Verdict("inconclusive", "artifact_digest_mismatch")
    issued, recorded = parse_utc(binding.created_at), parse_utc(r.observed_at)
    if recorded > now or any(
        not issued <= parse_utc(timestamp) <= recorded
        for timestamp in (m.primary_observed_at, m.readback_observed_at)
    ):
        return Verdict("inconclusive", "stale_or_future_evidence")
    if r.control_outcome != "pass":
        return Verdict(
            "inconclusive",
            "failed_control" if r.control_outcome == "fail" else "missing_control",
        )
    return ownership_oracle(m, binding.resource)


def verify(
    inp: VerifyInput,
    binding: Binding,
    records: list[FixtureEvidence],
    now: datetime | None = None,
) -> Verdict:
    now = now or datetime.now(UTC)
    if (inp.run_id, inp.revision, inp.test_plan) != (
        binding.run_id,
        binding.revision,
        binding.plan,
    ):
        return Verdict("inconclusive", "binding_mismatch")
    if (
        binding.plan.evidence_requirements_ref,
        binding.plan.capability_ref,
        binding.plan.oracle_ref,
    ) != (
        SCHEMA,
        CAPABILITY,
        ORACLE,
    ):
        return Verdict("inconclusive", "unsupported_schema")
    if parse_utc(binding.plan.expires_at) <= now:
        return Verdict("inconclusive", "expired")
    if not records or not inp.evidence_refs:
        return Verdict("inconclusive", "insufficient_evidence")
    fetched = [item.record.evidence_ref for item in records]
    if len(set(fetched)) != len(fetched) or len(set(inp.evidence_refs)) != len(
        inp.evidence_refs
    ):
        return Verdict("inconclusive", "duplicate_evidence")
    if set(fetched) != set(inp.evidence_refs):
        return Verdict("inconclusive", "evidence_reference_mismatch")
    verdicts = {_verify_record(item, binding, now) for item in records}
    if len(verdicts) != 1:
        return Verdict("inconclusive", "conflicting_evidence")
    return verdicts.pop()


def retest_outcome(verdict: Verdict, *, same_scope: bool, new_revision: bool):
    """Pure fixture retest mapping; the API lifecycle is intentionally deferred."""
    if not same_scope or not new_revision:
        return "inconclusive"
    return {
        "violation": "still_present",
        "secure": "fixed",
        "inconclusive": "inconclusive",
    }[verdict.outcome]
