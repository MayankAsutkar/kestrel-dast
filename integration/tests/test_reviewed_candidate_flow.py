"""Inactive V1.1 candidate handoff using actual component producers, no target I/O."""

import hashlib
from copy import deepcopy

import pytest
from controller.orchestration import GraphSnapshot, ImpactSet
from discovery.review_v11 import CandidateDiscovery
from pydantic import ValidationError
from warden.admin import build_lab_policy
from warden.contracts import ObserveRequest, iso, utcnow
from warden.evidence import EvidenceStore, measure
from warden.gateway import GatewayResult
from warden.policy import parse_policy
from warden.review_v11 import produce_reviewed_observation
from warden.service import observation_item
from warden.storage import Storage

from contracts.review_v11 import (
    ReviewedObservationBatch,
    ReviewedRunContext,
    ScopedIdentityRegistry,
    ScopedPrincipal,
)


def principal(name, token, role, target="tgt-synthetic-lab", run="run-1"):
    return ScopedPrincipal(
        principal_id=name,
        token_sha256=hashlib.sha256(token.encode()).hexdigest(),
        roles=[role],
        targets=[target],
        runs=[run],
    )


def offline_flow(tmp_path):
    policy = parse_policy(build_lab_policy(9999), "standalone", utcnow())
    capability = policy.capabilities["cap.observe_basic"]
    limits = policy.limits["lim-lab"]
    context = ReviewedRunContext(
        run_id="run-1",
        target_ref=policy.bundle.target_ref,
        revision="reviewed-rev-1",
        revision_event_ref="deploy-1",
        identity_ref="id-alice",
        policy_ref=policy.bundle.policy_ref,
        policy_revision=policy.bundle.revision,
        policy_digest=policy.digest,
        limits_ref=limits.limits_ref,
        limits_revision=limits.revision,
        limits_digest=policy.limits_digest(limits.limits_ref),
        observation_capability_ref=capability.capability_ref,
        capability_digest=policy.capability_digest(capability.capability_ref),
        expires_at=policy.bundle.expires_at,
    )
    store = Storage(tmp_path / "warden")
    measurement = measure(
        capability,
        GatewayResult(
            200,
            "application/json",
            b'{"user":"synthetic"}',
            False,
            False,
            "untrusted-header-rev",
        ),
    )
    evidence_ref = EvidenceStore(store).save(
        context.run_id,
        "obs-plan-1",
        context.target_ref,
        "untrusted-header-rev",
        "orc-observation-none",
        "unknown",
        measurement,
        ["snapshot:none", "policy:pol-lab:rev1", "capability:cap.observe_basic"],
        ["audit-1"],
        "test_fixture",
        [],
    )
    record, measurement = EvidenceStore(store).get(evidence_ref)
    request = ObserveRequest(
        run_id=context.run_id,
        target_ref=context.target_ref,
        identity_ref=context.identity_ref,
        approved_observation_capability_ref=context.observation_capability_ref,
        limits_ref=context.limits_ref,
    )
    item = observation_item(
        request,
        capability.observation_routes[0],
        capability,
        record,
        measurement,
        evidence_ref,
    )
    reviewed = produce_reviewed_observation(
        policy, context, item, {"record": record, "measurement": measurement}
    )
    store.close()
    identities = ScopedIdentityRegistry(
        [
            principal("deployer-1", "deploy-secret", "deployer"),
            principal("controller-1", "controller-secret", "controller"),
        ]
    )

    class FixedObserver:
        def __init__(self, rows):
            self.rows = rows
            self.calls = 0

        def fetch(self, bound_context):
            assert bound_context == context
            self.calls += 1
            return {"schema_version": "1.1", "items": self.rows}

    observer = FixedObserver([reviewed.model_dump()])
    discovery = CandidateDiscovery(
        tmp_path / "discovery.db", identities, [context], observer
    )
    event = {
        "schema_version": "1.1",
        "event_id": "deploy-1",
        "run_id": "run-1",
        "target_ref": context.target_ref,
        "previous_revision": None,
        "revision": context.revision,
        "observed_at": iso(utcnow()),
        "evidence_refs": ["deploy-evidence-1"],
    }
    return (
        policy,
        context,
        item,
        record,
        measurement,
        reviewed,
        discovery,
        observer,
        event,
    )


def test_actual_warden_observation_to_scoped_discovery_candidate(tmp_path):
    (
        _policy,
        context,
        _item,
        record,
        _measurement,
        reviewed,
        discovery,
        observer,
        event,
    ) = offline_flow(tmp_path)
    assert record["revision"] == "untrusted-header-rev"
    assert reviewed.revision == context.revision
    assert reviewed.source == "synthetic_fixture"
    assert (
        ReviewedObservationBatch.model_validate(
            {"schema_version": "1.1", "items": [reviewed.model_dump()]}
        )
        .items[0]
        .context_digest
        == context.binding_digest
    )
    with pytest.raises(ValueError, match="event required"):
        discovery.refresh(
            "Bearer controller-secret", run_id="run-1", target_ref=context.target_ref
        )
    recorded = discovery.record_revision_event("Bearer deploy-secret", event)
    assert recorded.principal_id == "deployer-1"
    graph = discovery.refresh(
        "Bearer controller-secret", run_id="run-1", target_ref=context.target_ref
    )
    assert observer.calls == 1
    decoded = GraphSnapshot.model_validate(graph)
    assert decoded.revision == "reviewed-rev-1"
    assert decoded.capability_refs == ["cap.observe_basic"]
    assert decoded.endpoints[0].classification == "unknown"
    assert decoded.endpoints[0].evidence_refs == [record["evidence_ref"]]
    assert (
        discovery.snapshot(
            "Bearer controller-secret",
            run_id="run-1",
            target_ref=context.target_ref,
            snapshot_ref=decoded.snapshot_ref,
        )
        == graph
    )
    impact = discovery.impact(
        "Bearer controller-secret",
        run_id="run-1",
        target_ref=context.target_ref,
        snapshot_ref=decoded.snapshot_ref,
        previous_snapshot_ref=None,
    )
    assert ImpactSet.model_validate(impact).completeness == "unknown"
    # Repeated reads preserve the immutable stored snapshot and do not invent coverage.
    assert (
        discovery.refresh(
            "Bearer controller-secret", run_id="run-1", target_ref=context.target_ref
        )
        == graph
    )


def test_candidate_scope_revision_evidence_and_schema_denials(tmp_path):
    policy, context, item, record, measurement, reviewed, discovery, observer, event = (
        offline_flow(tmp_path)
    )
    with pytest.raises(PermissionError):
        discovery.record_revision_event("Bearer controller-secret", event)
    with pytest.raises(PermissionError):
        discovery.record_revision_event(
            "Bearer deploy-secret", {**event, "run_id": "other"}
        )
    with pytest.raises(ValueError, match="reviewed revision"):
        discovery.record_revision_event(
            "Bearer deploy-secret", {**event, "revision": "wrong"}
        )
    discovery.record_revision_event("Bearer deploy-secret", event)
    with pytest.raises(PermissionError):
        discovery.refresh(
            "Bearer deploy-secret", run_id="run-1", target_ref=context.target_ref
        )
    with pytest.raises(PermissionError):
        discovery.refresh(
            "Bearer controller-secret", run_id="other", target_ref=context.target_ref
        )
    observer.rows = [{**reviewed.model_dump(), "revision": "wrong"}]
    with pytest.raises(ValueError, match="binding"):
        discovery.refresh(
            "Bearer controller-secret", run_id="run-1", target_ref=context.target_ref
        )
    observer.rows = [{**reviewed.model_dump(), "source": "warden_http_observation"}]
    with pytest.raises(ValueError, match="binding"):
        discovery.refresh(
            "Bearer controller-secret", run_id="run-1", target_ref=context.target_ref
        )
    observer.rows = [{**reviewed.model_dump(), "unreviewed": True}]
    with pytest.raises(ValidationError):
        discovery.refresh(
            "Bearer controller-secret", run_id="run-1", target_ref=context.target_ref
        )
    tampered = deepcopy(record)
    tampered["artifact_digest"] = "0" * 64
    with pytest.raises(ValueError, match="provenance"):
        produce_reviewed_observation(
            policy, context, item, {"record": tampered, "measurement": measurement}
        )
    wrong = deepcopy(item)
    wrong["run_id"] = "cross-run"
    with pytest.raises(ValueError, match="scope"):
        produce_reviewed_observation(
            policy, context, wrong, {"record": record, "measurement": measurement}
        )


def test_controller_persists_discovery_and_product_decodes_actual_projection(tmp_path):
    from controller.review_v11 import CandidateController
    from server.schemas import GraphSnapshot as ProductGraph

    *_, discovery, _observer, event = offline_flow(tmp_path)
    discovery.record_revision_event("Bearer deploy-secret", event)
    controller = CandidateController(
        tmp_path / "controller.db", discovery, "Bearer controller-secret"
    )
    graph = controller.refresh(run_id="run-1", target_ref=event["target_ref"])
    restarted = CandidateController(
        tmp_path / "controller.db", discovery, "Bearer controller-secret"
    )
    projected = restarted.inventory(run_id="run-1", target_ref=event["target_ref"])
    assert ProductGraph.model_validate(projected).snapshot_ref == graph.snapshot_ref
    assert projected["endpoints"][0]["reachable"] is None
    with pytest.raises(ValueError, match="unavailable"):
        restarted.inventory(run_id="other", target_ref=event["target_ref"])


def test_independent_limits_and_authoritative_receipt_persist_without_replay(tmp_path):
    from warden.limits import Dispatcher

    from contracts.candidate_store import ImmutableLimitsRegistry, ReceiptInbox
    from contracts.review_v11 import digest

    policy = parse_policy(build_lab_policy(9999), "standalone", utcnow())
    limits = policy.limits["lim-lab"]
    registry = ImmutableLimitsRegistry(tmp_path / "limits.db")
    registry.resolve(
        limits,
        expected_revision=limits.revision,
        expected_digest=digest(limits.model_dump()),
    )
    changed = limits.model_copy(update={"max_requests": limits.max_requests + 1})
    with pytest.raises(ValueError, match="immutable"):
        registry.resolve(
            changed,
            expected_revision=changed.revision,
            expected_digest=digest(changed.model_dump()),
        )
    storage = Storage(tmp_path / "receipts")
    dispatcher = Dispatcher(storage)
    reservation = dispatcher.reserve(
        "run-1", policy.bundle.target_ref, "plan-1", limits, policy, None
    )
    assert reservation.ok
    dispatcher.finish(reservation.dispatch_id, "failed", "unknown")
    actual = dispatcher.receipts("run-1")[0]
    identities = ScopedIdentityRegistry(
        [principal("warden-1", "warden-secret", "warden")]
    )
    inbox = ReceiptInbox(tmp_path / "inbox.db", identities)
    kwargs = {
        "run_id": "run-1",
        "target_ref": policy.bundle.target_ref,
        "plan_id": "plan-1",
    }
    assert (
        inbox.consume("Bearer warden-secret", actual, **kwargs)["automatic_replay"]
        is False
    )
    dispatcher.reconcile(
        "run-1", actual["receipt_id"], "no_effect_confirmed", "operator-1"
    )
    reconciled = dispatcher.receipts("run-1")[0]
    restarted = ReceiptInbox(tmp_path / "inbox.db", identities)
    assert (
        restarted.consume("Bearer warden-secret", reconciled, **kwargs)[
            "automatic_replay"
        ]
        is False
    )
    with pytest.raises(ValueError, match="conflicting"):
        restarted.consume("Bearer warden-secret", actual, **kwargs)
    storage.close()
