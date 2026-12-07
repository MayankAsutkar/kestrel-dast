"""Actual policy decision to authoritative stored synthetic receipt; no execute."""

import json
from datetime import timedelta

import pytest
from controller.review_v11 import CandidateController
from test_reviewed_candidate_flow import offline_flow, principal
from warden.auth import Principal
from warden.candidate_attestation import attest_service_decision
from warden.candidate_receipts import associate_dispatch_receipt
from warden.contracts import AuthorizeRequest, TestPlan, iso, utcnow
from warden.policy import plan_binding
from warden.service import Settings, WardenService

from contracts.candidate_store import OperationReceiptRegistry
from contracts.review_v11 import ScopedIdentityRegistry


def test_attestation_receipt_restart_conflict_and_expiry(tmp_path):
    policy, context, *_ = offline_flow(tmp_path)
    policy_file = tmp_path / "reviewed-policy.json"
    policy_file.write_text(json.dumps(policy.bundle.model_dump()))
    service = WardenService(
        Settings(
            mode="standalone",
            port=0,
            state_dir=str(tmp_path / "warden-decision"),
            anchor_dir=str(tmp_path / "anchor"),
            anchor_key="a" * 64,
            policy_file=str(policy_file),
            principals_file=None,
            observer_url=None,
            observer_token=None,
            revision="synthetic",
        )
    )
    now = utcnow()
    plan = TestPlan(
        schema_version="1.0",
        plan_id="plan-1",
        target_ref=context.target_ref,
        snapshot_ref="snapshot-1",
        policy_ref=context.policy_ref,
        invariant_ref="inv-owner-read",
        capability_ref="cap.read_booking",
        fixture_ref="fx-bob-booking",
        oracle_ref="orc-owner-deny",
        limits_ref=context.limits_ref,
        expires_at=iso(now + timedelta(minutes=2)),
        evidence_requirements_ref="http-observation.v1",
    )
    _, authorization_digest = plan_binding(
        policy, context.run_id, context.identity_ref, plan
    )
    identities = ScopedIdentityRegistry(
        [principal("warden", "warden-secret", "warden")]
    )
    registry = OperationReceiptRegistry(tmp_path / "operations.db", identities)
    operation_id = registry.register(
        idempotency_key="op-key",
        context=context,
        plan_id=plan.plan_id,
        authorization_digest=authorization_digest,
    )
    key = b"pinned-fixture-warden-key-at-least-32"
    try:
        value = attest_service_decision(
            service,
            Principal(
                "controller", frozenset({"controller"}), frozenset({context.target_ref})
            ),
            AuthorizeRequest(
                run_id=context.run_id, test_plan=plan, identity_ref=context.identity_ref
            ),
            context=context,
            operation_id=operation_id,
            key=key,
            issued_at=iso(now),
            expires_at=iso(now + timedelta(minutes=1)),
        )
        assert value["payload"]["decision"]["allowed"] is True
        controller = CandidateController(tmp_path / "controller.db", None, "")
        controller.persist_attestation(
            value, context=context, operation_id=operation_id, key=key, now=now
        )
        reservation = service.dispatcher.reserve(
            context.run_id,
            context.target_ref,
            plan.plan_id,
            policy.limits[context.limits_ref],
            policy,
            None,
            op_key="op-key",
        )
        assert reservation.ok
        # A synthetic storage reservation only: Gateway.fetch/execute is never called.
        service.dispatcher.finish(reservation.dispatch_id, "failed", "unknown")
        bound = associate_dispatch_receipt(
            service.dispatcher,
            registry,
            operation_id=operation_id,
            receipt_id=f"rcp-{reservation.dispatch_id}",
            bearer="Bearer warden-secret",
        )
        args = {
            "context": context,
            "key": key,
            "now": now,
            "identities": identities,
            "bearer": "Bearer warden-secret",
        }
        restarted = CandidateController(tmp_path / "controller.db", None, "")
        assert (
            restarted.persist_receipt(operation_id, bound, **args)["outcome"]
            == "uncertain"
        )
        assert (
            restarted.project(run_id=context.run_id, target_ref=context.target_ref)[
                "receipts"
            ]["items"][0]["receipt"]["outcome"]
            == "uncertain"
        )
        with pytest.raises(ValueError, match="missing operation"):
            restarted.persist_receipt(
                "unknown", {**bound, "operation_id": "unknown"}, **args
            )
        with pytest.raises(ValueError, match="stale"):
            restarted.persist_receipt(
                operation_id, bound, **{**args, "now": now + timedelta(minutes=3)}
            )
        with pytest.raises(ValueError, match="conflicting"):
            alternate = attest_service_decision(
                service,
                Principal(
                    "controller",
                    frozenset({"controller"}),
                    frozenset({context.target_ref}),
                ),
                AuthorizeRequest(
                    run_id=context.run_id,
                    test_plan=plan,
                    identity_ref=context.identity_ref,
                ),
                context=context,
                operation_id=operation_id,
                key=key,
                issued_at=iso(now),
                expires_at=iso(now + timedelta(minutes=1)),
            )
            restarted.persist_attestation(
                alternate, context=context, operation_id=operation_id, key=key, now=now
            )
        service.dispatcher.reconcile(
            context.run_id,
            bound["receipt"]["receipt_id"],
            "no_effect_confirmed",
            "fixture-operator",
        )
        reconciled = associate_dispatch_receipt(
            service.dispatcher,
            registry,
            operation_id=operation_id,
            receipt_id=bound["receipt"]["receipt_id"],
            bearer="Bearer warden-secret",
        )
        assert not restarted.persist_receipt(operation_id, reconciled, **args)[
            "automatic_replay"
        ]
        with pytest.raises(ValueError, match="transition"):
            restarted.persist_receipt(operation_id, bound, **args)
        for index in range(22):
            identifier = f"synthetic-page-{index:02}"
            page_attestation = attest_service_decision(
                service,
                Principal(
                    "controller",
                    frozenset({"controller"}),
                    frozenset({context.target_ref}),
                ),
                AuthorizeRequest(
                    run_id=context.run_id,
                    test_plan=plan,
                    identity_ref=context.identity_ref,
                ),
                context=context,
                operation_id=identifier,
                key=key,
                issued_at=iso(now),
                expires_at=iso(now + timedelta(minutes=1)),
            )
            restarted.persist_attestation(
                page_attestation,
                context=context,
                operation_id=identifier,
                key=key,
                now=now,
            )
        first = restarted.project(run_id=context.run_id, target_ref=context.target_ref)
        assert (
            len(first["receipts"]["items"]) == 20 and first["receipts"]["next_cursor"]
        )
        second = restarted.project(
            run_id=context.run_id,
            target_ref=context.target_ref,
            after=first["receipts"]["next_cursor"],
        )
        assert (
            len(second["receipts"]["items"]) == 3
            and second["receipts"]["next_cursor"] is None
        )
        assert (
            first["inventory"]["status"] == "unavailable"
            and first["evidence"]["status"] == "unavailable"
        )
    finally:
        service.close()
