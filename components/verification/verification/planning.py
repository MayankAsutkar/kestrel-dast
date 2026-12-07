"""Bounded metadata planning for the local ownership fixtures."""

import hashlib
import json
from collections import defaultdict
from collections.abc import Collection
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import Field, model_validator

from .contracts import Count, PlanInput, Ref, Strict, TestPlan, UTCStamp, parse_utc
from .policy import (
    CAPABILITY,
    INVARIANT,
    ORACLE,
    POLICY,
    SCHEMA,
    FixtureReview,
    ResourcePolicy,
)

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def digest(value) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class ResolvedScope(Strict):
    """Exact, local resolution of the inputs that give an opaque plan its meaning."""

    binding_version: Literal["fixture-2"] = "fixture-2"
    run_id: Ref
    identity_ref: Ref
    revision: Ref
    revision_index: Count
    resource: ResourcePolicy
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
        scope = self.model_dump(include=set(ResolvedScope.model_fields), mode="json")
        return {**scope, "plan": fields}


class Binding(ResolvedScope):
    created_at: UTCStamp
    plan: TestPlan
    plan_digest: Digest
    stored_digest: Digest

    @property
    def resource_ref(self):
        return self.resource.resource_ref

    def canonical(self):
        return self.with_plan(self.plan.model_dump())

    @model_validator(mode="after")
    def check_digest(self):
        fields = self.plan.model_dump(exclude={"plan_id"})
        if self.plan.plan_id != digest(self.with_plan(fields)):
            raise ValueError("invalid plan identifier")
        if self.plan_digest != digest(self.canonical()):
            raise ValueError("invalid binding digest")
        # Issuance belongs to the stored record. An identical proposal made later
        # has the same plan digest and must reuse the first issuance time.
        if self.stored_digest != digest([self.plan_digest, self.created_at]):
            raise ValueError("invalid stored issuance")
        return self

    def current(
        self, review: FixtureReview | None, now: datetime | None = None
    ) -> bool:
        """Caller supplies the currently active review from the trusted local store."""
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


def unsupported(reason: str, suggestion_refs: Collection[str] = ()):
    extra = list(dict.fromkeys(ref for ref in suggestion_refs if ref != INVARIANT))
    reasons = [reason]
    if suggestion_refs:
        reasons.append("unapproved_model_suggestion")
    return {
        "plans": [],
        "unsupported_refs": [INVARIANT, *extra],
        "reason_codes": reasons,
    }, []


def plan(
    inp: PlanInput,
    review: FixtureReview | None = None,
    now: datetime | None = None,
    *,
    eligible: Collection[str] | None = None,
):
    now = now or datetime.now(UTC)
    target, graph, limits = inp.target_profile, inp.graph_snapshot, inp.limits
    suggestions = inp.model_suggestion_refs
    if target.environment != "synthetic_lab" or not target.authorized:
        return unsupported("blocked", suggestions)
    if target.policy_ref != POLICY:
        return unsupported("unsupported_policy", suggestions)
    if (target.target_ref, target.revision) != (graph.target_ref, graph.revision):
        return unsupported("revision_or_target_mismatch", suggestions)
    if parse_utc(graph.created_at) > now:
        return unsupported("invalid_snapshot_time", suggestions)
    # Compare instants but retain the bytes of the selected wire timestamp.
    deadline = min((target.expires_at, limits.deadline_at), key=parse_utc)
    if parse_utc(deadline) <= now:
        return unsupported("expired", suggestions)
    if review is None or review.decision != "approved":
        return unsupported("unreviewed_policy", suggestions)
    if (review.run_id, review.target_ref, review.revision, review.snapshot_ref) != (
        inp.run_id,
        graph.target_ref,
        graph.revision,
        graph.snapshot_ref,
    ):
        return unsupported("review_scope_mismatch", suggestions)
    if target.identity_refs != [review.identity_ref] or review.limits != limits:
        return unsupported("review_scope_mismatch", suggestions)
    if not parse_utc(review.reviewed_at) <= now < parse_utc(review.expires_at):
        return unsupported("expired", suggestions)
    if CAPABILITY not in graph.capability_refs:
        return unsupported("unsupported_capability", suggestions)
    graph_hash = digest(graph.model_dump())
    if review.snapshot_digest != graph_hash:
        return unsupported("snapshot_digest_mismatch", suggestions)

    nodes = {n.id: n for n in graph.nodes}
    if len(nodes) != len(graph.nodes):
        return unsupported("ambiguous_binding", suggestions)
    observations = set(graph.observation_refs)

    def grounded(item):
        return (
            item is not None
            and item.confidence is not None
            and item.confidence > 0
            and bool(item.evidence_refs)
            and observations.issuperset(item.evidence_refs)
        )

    policy_node = nodes.get(POLICY)
    if not grounded(policy_node) or policy_node.kind != "policy":
        return unsupported("insufficient_evidence", suggestions)
    links = defaultdict(list)
    for edge in graph.edges:
        if edge.relation == "governed_by":
            links[edge.source_ref].append(edge)
    impact = inp.impact_set
    if impact and (impact.target_ref, impact.snapshot_ref) != (
        graph.target_ref,
        graph.snapshot_ref,
    ):
        return unsupported("impact_mismatch", suggestions)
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
        if (eligible is not None and ref not in eligible) or (
            affected is not None and ref not in affected
        ):
            continue
        if len(links[ref]) > 1:
            return unsupported("ambiguous_binding", suggestions)
        node = nodes.get(ref)
        if node is None or node.kind != "protected_resource":
            continue
        if not grounded(node) or not links[ref] or not grounded(links[ref][0]):
            missing_evidence = True
            continue
        if links[ref][0].target_ref == POLICY:
            candidates.append(resource)
    if not candidates:
        return unsupported(
            "insufficient_evidence" if missing_evidence else "not_applicable",
            suggestions,
        )

    cap = min(limits.max_steps, limits.max_requests, 20)
    if not cap:
        return unsupported("budget_exhausted", suggestions)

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

    endpoint_by_ref = {ep.endpoint_ref: ep for ep in graph.endpoints}
    resource_endpoints: dict[str, list] = defaultdict(list)
    for ref in eligible_refs:
        if ref in endpoint_by_ref:
            resource_endpoints[ref].append(endpoint_by_ref[ref])
    for edge in graph.edges:
        if edge.source_ref in eligible_refs and edge.target_ref in endpoint_by_ref:
            resource_endpoints[edge.source_ref].append(endpoint_by_ref[edge.target_ref])
        elif edge.target_ref in eligible_refs and edge.source_ref in endpoint_by_ref:
            resource_endpoints[edge.target_ref].append(endpoint_by_ref[edge.source_ref])

    def _context_priority(resource_ref: str) -> int:
        linked = resource_endpoints.get(resource_ref, ())
        if any(ep.auth_exposure == "not_required" for ep in linked):
            return 0
        if any(ep.classification in {"shadow", "zombie"} for ep in linked):
            return 1
        return 2

    priority = {"sensitive": 0, "ordinary": 1, "unknown": 2}
    default_rank = len(suggestions) + 1
    candidates.sort(
        key=lambda r: (
            priority[r.impact],
            _context_priority(r.resource_ref),
            suggestion_rank.get(r.resource_ref, default_rank),
            r.resource_ref,
        )
    )
    review_hash, limits_hash = digest(review.model_dump()), digest(limits.model_dump())
    expiry = min((deadline, review.expires_at), key=parse_utc)
    issued = now.astimezone(UTC).isoformat().replace("+00:00", "Z")
    bindings = []
    for resource in candidates[:cap]:
        scope = ResolvedScope(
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
            "policy_ref": POLICY,
            "invariant_ref": INVARIANT,
            "capability_ref": CAPABILITY,
            "fixture_ref": resource.fixture_ref,
            "oracle_ref": ORACLE,
            "limits_ref": limits.limits_ref,
            "expires_at": expiry,
            "evidence_requirements_ref": SCHEMA,
        }
        proposal = TestPlan(plan_id=digest(scope.with_plan(fields)), **fields)
        plan_hash = digest(scope.with_plan(proposal.model_dump()))
        bindings.append(
            Binding(
                **scope.model_dump(),
                created_at=issued,
                plan=proposal,
                plan_digest=plan_hash,
                stored_digest=digest([plan_hash, issued]),
            )
        )
    reasons = ["fixture_only"]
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
