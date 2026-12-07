"""Opt-in mock-only P1 business invariants (BI-04 Fare Integrity & BI-07 Refund Conservation).

Disabled by default unless KESTREL_ENABLE_P1_MOCK=true. All checks operate strictly on
synthetic mock-only fixtures using integer minor-unit arithmetic and explicit currencies.
"""

from collections import defaultdict
from collections.abc import Collection
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import Field, ValidationError, field_validator, model_validator

from .contracts import (
    Count,
    EvidenceRecord,
    Limits,
    PlanInput,
    Ref,
    Strict,
    TestPlan,
    UTCStamp,
    VerifyInput,
    parse_utc,
)
from .core import Verdict
from .planning import Digest, digest

Currency = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]

POLICY_FARE = "fixture-fare-policy-v1"
INVARIANT_FARE = "fare-integrity-v1"
CAPABILITY_FARE = "fixture-fare-measurements-v1"
ORACLE_FARE = "fare-oracle-v1"
SCHEMA_FARE = "fixture-fare-schema-v1"

POLICY_REFUND = "fixture-refund-policy-v1"
INVARIANT_REFUND = "refund-conservation-v1"
CAPABILITY_REFUND = "fixture-refund-measurements-v1"
ORACLE_REFUND = "refund-oracle-v1"
SCHEMA_REFUND = "fixture-refund-schema-v1"

P1_POLICIES = {
    POLICY_FARE: (INVARIANT_FARE, CAPABILITY_FARE, ORACLE_FARE, SCHEMA_FARE),
    POLICY_REFUND: (INVARIANT_REFUND, CAPABILITY_REFUND, ORACLE_REFUND, SCHEMA_REFUND),
}
P1_CAPABILITIES = [CAPABILITY_FARE, CAPABILITY_REFUND]
P1_SCHEMAS = [SCHEMA_FARE, SCHEMA_REFUND]


class FarePolicy(Strict):
    resource_ref: Ref
    fixture_ref: Ref
    scope_ref: Ref
    root_cause_ref: Ref
    currency: Currency
    authoritative_quote_minor: Count
    max_approved_adjustment_minor: Count = 0
    impact: Literal["ordinary", "sensitive", "unknown"]
    owner_ref: Ref | None = None
    relationship: Literal["fare_quote"] = "fare_quote"


class RefundPolicy(Strict):
    resource_ref: Ref
    fixture_ref: Ref
    scope_ref: Ref
    root_cause_ref: Ref
    currency: Currency
    eligible_paid_minor: Count
    non_refundable_fee_minor: Count = 0
    max_credit_adjustment_minor: Count = 0
    impact: Literal["ordinary", "sensitive", "unknown"]
    owner_ref: Ref | None = None
    relationship: Literal["refund_ledger"] = "refund_ledger"

    @model_validator(mode="after")
    def validate_fee_bound(self):
        if self.non_refundable_fee_minor > self.eligible_paid_minor:
            raise ValueError(
                "non_refundable_fee_minor cannot exceed eligible_paid_minor"
            )
        return self


class MockP1Review(Strict):
    source: Literal["test_fixture"]
    decision: Literal["approved", "denied"]
    reviewer_ref: Ref
    policy_ref: Literal["fixture-fare-policy-v1", "fixture-refund-policy-v1"]
    policy_revision: Ref
    limits_revision: Ref
    run_id: Ref
    identity_ref: Ref
    role: Literal["synthetic_reader", "synthetic_booker"]
    target_ref: Ref
    revision: Ref
    revision_index: Annotated[int, Field(ge=1)]
    snapshot_ref: Ref
    snapshot_digest: Digest
    reviewed_at: UTCStamp
    expires_at: UTCStamp
    limits: Limits
    resources: Annotated[
        tuple[FarePolicy | RefundPolicy, ...], Field(min_length=1, max_length=128)
    ]

    @field_validator("resources", mode="before")
    @classmethod
    def freeze_resources(cls, value):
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
            raise ValueError("mock P1 reviews support only rules-only processing")
        if len({entry.resource_ref for entry in self.resources}) != len(self.resources):
            raise ValueError("each resource must resolve unambiguously")
        if len({entry.fixture_ref for entry in self.resources}) != len(self.resources):
            raise ValueError("a fixture reference cannot identify multiple resources")
        expected_type = FarePolicy if self.policy_ref == POLICY_FARE else RefundPolicy
        if any(not isinstance(entry, expected_type) for entry in self.resources):
            raise ValueError("all resources must match the reviewed policy_ref")
        return self


class P1ResolvedScope(Strict):
    binding_version: Literal["p1-mock-1"] = "p1-mock-1"
    run_id: Ref
    identity_ref: Ref
    revision: Ref
    revision_index: Count
    resource: FarePolicy | RefundPolicy
    snapshot_at: UTCStamp
    graph_digest: Digest
    review_digest: Digest
    policy_revision: Ref
    policy_expires_at: UTCStamp
    limits_revision: Ref
    limits_digest: Digest
    limits_expires_at: UTCStamp
    target_expires_at: UTCStamp

    def with_plan(self, fields: dict) -> dict:
        scope = self.model_dump(include=set(P1ResolvedScope.model_fields), mode="json")
        return {**scope, "plan": fields}


class P1Binding(P1ResolvedScope):
    created_at: UTCStamp
    plan: TestPlan
    plan_digest: Digest
    stored_digest: Digest

    @property
    def resource_ref(self) -> str:
        return self.resource.resource_ref

    def canonical(self) -> dict:
        return self.with_plan(self.plan.model_dump())

    @model_validator(mode="after")
    def check_digest(self):
        fields = self.plan.model_dump(exclude={"plan_id"})
        if self.plan.plan_id != digest(self.with_plan(fields)):
            raise ValueError("invalid plan identifier")
        if self.plan_digest != digest(self.canonical()):
            raise ValueError("invalid binding digest")
        if self.stored_digest != digest([self.plan_digest, self.created_at]):
            raise ValueError("invalid stored issuance")
        return self

    def current(self, review: MockP1Review | None, now: datetime | None = None) -> bool:
        now = now or datetime.now(UTC)
        return (
            review is not None
            and review.decision == "approved"
            and self.review_digest == digest(review.model_dump())
            and parse_utc(review.reviewed_at)
            <= parse_utc(self.created_at)
            <= now
            < parse_utc(self.plan.expires_at)
        )


class FareMeasurement(Strict):
    schema_ref: Literal["fixture-fare-schema-v1"]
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
    observed_currency: Currency
    observed_total_minor: int | None
    approved_adjustment_minor: Count = 0
    readback_source_ref: Ref
    readback_observed_at: UTCStamp
    readback_currency: Currency
    readback_total_minor: int | None


class RefundMeasurement(Strict):
    schema_ref: Literal["fixture-refund-schema-v1"]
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
    observed_currency: Currency
    cumulative_refund_minor: Count | None
    ledger_credit_adjustment_minor: Count = 0
    readback_source_ref: Ref
    readback_observed_at: UTCStamp
    readback_currency: Currency
    readback_refund_minor: Count | None


class P1FixtureEvidence(Strict):
    record: EvidenceRecord
    measurement: FareMeasurement | RefundMeasurement


def _unsupported_p1(
    invariant_ref: str,
    reason: str,
    suggestion_refs: Collection[str] = (),
):
    extra = list(dict.fromkeys(ref for ref in suggestion_refs if ref != invariant_ref))
    reasons = [reason]
    if suggestion_refs:
        reasons.append("unapproved_model_suggestion")
    return {
        "plans": [],
        "unsupported_refs": [invariant_ref, *extra],
        "reason_codes": reasons,
    }, []


def plan_p1(
    inp: PlanInput,
    review: MockP1Review | None = None,
    now: datetime | None = None,
):
    now = now or datetime.now(UTC)
    target, graph, limits = inp.target_profile, inp.graph_snapshot, inp.limits
    suggestions = inp.model_suggestion_refs
    spec = P1_POLICIES.get(target.policy_ref)
    if spec is None:
        return _unsupported_p1(target.policy_ref, "unsupported_policy", suggestions)
    invariant_ref, capability_ref, oracle_ref, schema_ref = spec

    if target.environment != "synthetic_lab" or not target.authorized:
        return _unsupported_p1(invariant_ref, "blocked", suggestions)
    if (target.target_ref, target.revision) != (graph.target_ref, graph.revision):
        return _unsupported_p1(
            invariant_ref, "revision_or_target_mismatch", suggestions
        )
    if parse_utc(graph.created_at) > now:
        return _unsupported_p1(invariant_ref, "invalid_snapshot_time", suggestions)
    deadline = min((target.expires_at, limits.deadline_at), key=parse_utc)
    if parse_utc(deadline) <= now:
        return _unsupported_p1(invariant_ref, "expired", suggestions)
    if review is None or review.decision != "approved":
        return _unsupported_p1(invariant_ref, "unreviewed_policy", suggestions)
    if (
        review.policy_ref,
        review.run_id,
        review.target_ref,
        review.revision,
        review.snapshot_ref,
    ) != (
        target.policy_ref,
        inp.run_id,
        graph.target_ref,
        graph.revision,
        graph.snapshot_ref,
    ):
        return _unsupported_p1(invariant_ref, "review_scope_mismatch", suggestions)
    if target.identity_refs != [review.identity_ref] or review.limits != limits:
        return _unsupported_p1(invariant_ref, "review_scope_mismatch", suggestions)
    if not parse_utc(review.reviewed_at) <= now < parse_utc(review.expires_at):
        return _unsupported_p1(invariant_ref, "expired", suggestions)
    if capability_ref not in graph.capability_refs:
        return _unsupported_p1(invariant_ref, "unsupported_capability", suggestions)

    graph_hash = digest(graph.model_dump())
    if review.snapshot_digest != graph_hash:
        return _unsupported_p1(invariant_ref, "snapshot_digest_mismatch", suggestions)

    nodes = {n.id: n for n in graph.nodes}
    if len(nodes) != len(graph.nodes):
        return _unsupported_p1(invariant_ref, "ambiguous_binding", suggestions)
    observations = set(graph.observation_refs)

    def grounded(item) -> bool:
        return (
            item is not None
            and item.confidence is not None
            and item.confidence > 0
            and bool(item.evidence_refs)
            and observations.issuperset(item.evidence_refs)
        )

    policy_node = nodes.get(target.policy_ref)
    if not grounded(policy_node) or policy_node.kind != "policy":
        return _unsupported_p1(invariant_ref, "insufficient_evidence", suggestions)

    links = defaultdict(list)
    for edge in graph.edges:
        if edge.relation == "governed_by":
            links[edge.source_ref].append(edge)

    impact = inp.impact_set
    if impact and (impact.target_ref, impact.snapshot_ref) != (
        graph.target_ref,
        graph.snapshot_ref,
    ):
        return _unsupported_p1(invariant_ref, "impact_mismatch", suggestions)
    affected = None
    if (
        impact
        and impact.completeness == "complete"
        and impact.evidence_refs
        and observations.issuperset(impact.evidence_refs)
    ):
        affected = set(impact.affected_refs)

    candidates = []
    missing_evidence = False
    for resource in review.resources:
        ref = resource.resource_ref
        if affected is not None and ref not in affected:
            continue
        if len(links[ref]) > 1:
            return _unsupported_p1(invariant_ref, "ambiguous_binding", suggestions)
        node = nodes.get(ref)
        if node is None or node.kind != "protected_resource":
            continue
        if not grounded(node) or not links[ref] or not grounded(links[ref][0]):
            missing_evidence = True
            continue
        if links[ref][0].target_ref == target.policy_ref:
            candidates.append(resource)

    if not candidates:
        return _unsupported_p1(
            invariant_ref,
            "insufficient_evidence" if missing_evidence else "not_applicable",
            suggestions,
        )

    cap = min(limits.max_steps, limits.max_requests, 20)
    if not cap:
        return _unsupported_p1(invariant_ref, "budget_exhausted", suggestions)

    eligible_refs = {resource.resource_ref for resource in candidates}
    suggestion_rank: dict[str, int] = {}
    rejected_suggestions: list[str] = []
    seen_rejected: set[str] = set()
    for idx, ref in enumerate(suggestions):
        if ref in eligible_refs:
            suggestion_rank.setdefault(ref, idx)
        elif ref not in seen_rejected:
            seen_rejected.add(ref)
            rejected_suggestions.append(ref)

    priority = {"sensitive": 0, "ordinary": 1, "unknown": 2}
    default_rank = len(suggestions) + 1
    candidates.sort(
        key=lambda r: (
            priority[r.impact],
            suggestion_rank.get(r.resource_ref, default_rank),
            r.resource_ref,
        )
    )

    review_hash, limits_hash = digest(review.model_dump()), digest(limits.model_dump())
    expiry = min((deadline, review.expires_at), key=parse_utc)
    issued = now.astimezone(UTC).isoformat().replace("+00:00", "Z")
    bindings: list[P1Binding] = []
    for resource in candidates[:cap]:
        scope = P1ResolvedScope(
            run_id=inp.run_id,
            identity_ref=review.identity_ref,
            revision=graph.revision,
            revision_index=review.revision_index,
            resource=resource,
            snapshot_at=graph.created_at,
            graph_digest=graph_hash,
            review_digest=review_hash,
            policy_revision=review.policy_revision,
            policy_expires_at=review.expires_at,
            limits_revision=review.limits_revision,
            limits_digest=limits_hash,
            limits_expires_at=limits.deadline_at,
            target_expires_at=target.expires_at,
        )
        fields = {
            "schema_version": "1.0",
            "target_ref": target.target_ref,
            "snapshot_ref": graph.snapshot_ref,
            "policy_ref": target.policy_ref,
            "invariant_ref": invariant_ref,
            "capability_ref": capability_ref,
            "fixture_ref": resource.fixture_ref,
            "oracle_ref": oracle_ref,
            "limits_ref": limits.limits_ref,
            "expires_at": expiry,
            "evidence_requirements_ref": schema_ref,
        }
        proposal = TestPlan(plan_id=digest(scope.with_plan(fields)), **fields)
        plan_hash = digest(scope.with_plan(proposal.model_dump()))
        bindings.append(
            P1Binding(
                **scope.model_dump(),
                created_at=issued,
                plan=proposal,
                plan_digest=plan_hash,
                stored_digest=digest([plan_hash, issued]),
            )
        )

    reasons = ["fixture_only", "p1_mock_only"]
    if missing_evidence:
        reasons.append("insufficient_evidence")
    if suggestion_rank:
        reasons.append("bounded_model_hints_applied")
    if rejected_suggestions:
        reasons.append("unapproved_model_suggestion")
    if len(candidates) > cap:
        reasons.append("budget_exhausted")
    return {
        "plans": [b.plan.model_dump() for b in bindings],
        "unsupported_refs": rejected_suggestions,
        "reason_codes": reasons,
    }, bindings


def _common_controls(
    m: FareMeasurement | RefundMeasurement, policy: FarePolicy | RefundPolicy
) -> Verdict | None:
    if m.resource_ref != policy.resource_ref:
        return Verdict("inconclusive", "provenance_mismatch")
    if not m.authentication_valid:
        return Verdict("inconclusive", "authentication_failed")
    if not (m.positive_control_passed and m.negative_control_passed):
        return Verdict("inconclusive", "failed_control")
    if not m.observation_complete:
        return Verdict("inconclusive", "insufficient_evidence")
    if m.readback_source_ref == m.primary_source_ref:
        return Verdict("inconclusive", "missing_corroboration", "observed")
    return None


def fare_integrity_oracle(m: FareMeasurement, policy: FarePolicy) -> Verdict:
    early = _common_controls(m, policy)
    if early is not None:
        return early
    if m.observed_total_minor is None:
        return Verdict("inconclusive", "insufficient_evidence")
    if m.readback_total_minor is None:
        return Verdict("inconclusive", "missing_corroboration", "observed")
    if (
        m.readback_currency != m.observed_currency
        or m.readback_total_minor != m.observed_total_minor
    ):
        return Verdict("inconclusive", "conflicting_observations", "observed")
    if m.observed_currency != policy.currency:
        return Verdict("violation", "fixture_currency_mismatch", "corroborated")
    if m.approved_adjustment_minor > policy.max_approved_adjustment_minor:
        return Verdict("inconclusive", "unapproved_adjustment_claim", "observed")
    expected_minor = policy.authoritative_quote_minor + m.approved_adjustment_minor
    if m.observed_total_minor == expected_minor:
        return Verdict("secure", "fixture_expected_fare", "corroborated")
    return Verdict("violation", "fixture_fare_integrity_violation", "corroborated")


def refund_conservation_oracle(m: RefundMeasurement, policy: RefundPolicy) -> Verdict:
    early = _common_controls(m, policy)
    if early is not None:
        return early
    if m.cumulative_refund_minor is None:
        return Verdict("inconclusive", "insufficient_evidence")
    if m.readback_refund_minor is None:
        return Verdict("inconclusive", "missing_corroboration", "observed")
    if (
        m.readback_currency != m.observed_currency
        or m.readback_refund_minor != m.cumulative_refund_minor
    ):
        return Verdict("inconclusive", "conflicting_observations", "observed")
    if m.observed_currency != policy.currency:
        return Verdict("violation", "fixture_currency_mismatch", "corroborated")
    if m.ledger_credit_adjustment_minor > policy.max_credit_adjustment_minor:
        return Verdict("inconclusive", "unapproved_adjustment_claim", "observed")
    max_allowed_minor = (
        policy.eligible_paid_minor
        - policy.non_refundable_fee_minor
        + m.ledger_credit_adjustment_minor
    )
    if m.cumulative_refund_minor <= max_allowed_minor:
        return Verdict("secure", "fixture_refund_conserved", "corroborated")
    return Verdict("violation", "fixture_refund_conservation_violation", "corroborated")


def _verify_p1_record(
    item: P1FixtureEvidence, binding: P1Binding, now: datetime
) -> Verdict:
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
        binding.plan.oracle_ref,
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
        not issued <= parse_utc(ts) <= recorded
        for ts in (m.primary_observed_at, m.readback_observed_at)
    ):
        return Verdict("inconclusive", "stale_or_future_evidence")
    if r.control_outcome != "pass":
        return Verdict(
            "inconclusive",
            "failed_control" if r.control_outcome == "fail" else "missing_control",
        )
    if isinstance(binding.resource, FarePolicy) and isinstance(m, FareMeasurement):
        return fare_integrity_oracle(m, binding.resource)
    if isinstance(binding.resource, RefundPolicy) and isinstance(m, RefundMeasurement):
        return refund_conservation_oracle(m, binding.resource)
    return Verdict("inconclusive", "unsupported_schema")


def verify_p1(
    inp: VerifyInput,
    binding: P1Binding,
    records: list[P1FixtureEvidence],
    now: datetime | None = None,
) -> Verdict:
    now = now or datetime.now(UTC)
    if (inp.run_id, inp.revision, inp.test_plan) != (
        binding.run_id,
        binding.revision,
        binding.plan,
    ):
        return Verdict("inconclusive", "binding_mismatch")
    spec = P1_POLICIES.get(binding.plan.policy_ref)
    if spec is None:
        return Verdict("inconclusive", "unsupported_schema")
    invariant_ref, capability_ref, oracle_ref, schema_ref = spec
    if (
        binding.plan.invariant_ref,
        binding.plan.capability_ref,
        binding.plan.oracle_ref,
        binding.plan.evidence_requirements_ref,
    ) != (invariant_ref, capability_ref, oracle_ref, schema_ref):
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
    verdicts = {_verify_p1_record(item, binding, now) for item in records}
    if len(verdicts) != 1:
        return Verdict("inconclusive", "conflicting_evidence")
    return verdicts.pop()


def validate_p1_evidence_payload(raw_list: list[dict]) -> list[P1FixtureEvidence]:
    records = []
    for stored in raw_list:
        if (
            isinstance(stored, dict)
            and isinstance(stored.get("measurement"), dict)
            and stored["measurement"].get("schema_ref") not in P1_SCHEMAS
        ):
            raise ValueError("unsupported_evidence_schema")
        records.append(P1FixtureEvidence.model_validate(stored))
    return records


def p1_finding_metadata(policy_ref: str) -> tuple[str, str]:
    if policy_ref == POLICY_FARE:
        return (
            "Synthetic mock fare integrity violation",
            "Enforce authoritative server-side fare/quote recomputation and currency validation before booking.",
        )
    return (
        "Synthetic mock refund conservation violation",
        "Enforce atomic mock-ledger refund bounds against eligible paid minor units and non-refundable fees.",
    )


def parse_p1_review_json(raw: str) -> MockP1Review:
    try:
        return MockP1Review.model_validate_json(raw)
    except ValidationError as exc:
        raise ValueError("Invalid stored P1 mock review.") from exc
