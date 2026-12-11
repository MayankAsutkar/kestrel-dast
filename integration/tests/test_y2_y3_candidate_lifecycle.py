"""End-to-end Y2/Y3 candidate projection, Verification wiring, and D03 relay tests."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
from contextlib import ExitStack
from datetime import timedelta

import httpx
from controller.api import create_app as controller_app
from controller.review_v11 import CandidateController
from discovery.api import create_app as discovery_app
from fastapi.testclient import TestClient
from server.app import create_app as product_app
from server.config import load_settings
from test_candidate_acceptance import serve
from test_reviewed_candidate_flow import offline_flow, principal
from verification.api import create_app as verification_app
from warden.admin import build_lab_policy, principal_entry
from warden.api import create_app as warden_app
from warden.candidate_attestation import attest_service_decision
from warden.candidate_ownership import produce_reviewed_acquisition
from warden.contracts import AuthorizeRequest, TestPlan, iso, utcnow
from warden.policy import plan_binding
from warden.service import Settings

from contracts.candidate_store import OperationReceiptRegistry
from contracts.candidate_transport import NetworkCandidateClient
from contracts.review_v11 import canonical


def test_controller_verification_product_candidate_projection_lifecycle(
    tmp_path, monkeypatch
):
    policy, context, _item, _record, _measurement, reviewed, _d, _o, event = (
        offline_flow(tmp_path)
    )
    key = b"operator-fixture-key-only-32-bytes!!"
    keyfile = tmp_path / "operator.key"
    keyfile.write_bytes(key)
    monkeypatch.setenv("KESTREL_CANDIDATE_OPERATOR_KEY_FILE", str(keyfile))
    monkeypatch.setenv("KESTREL_CANDIDATE_REGISTRATION", "synthetic")
    monkeypatch.setenv("KESTREL_STATE_DIR", str(tmp_path / "verification-state"))

    def config(service, roles, batches, **extra):
        doc = {
            "schema_version": "1.1",
            "service": service,
            "principals": [
                principal(name, token, role).model_dump() for name, token, role in roles
            ],
            "contexts": [context.model_dump()],
            "batches": batches,
            "state_path": str(tmp_path / f"{service}-candidate.db"),
            **extra,
        }
        path = tmp_path / f"{service}.json"
        path.write_text(
            json.dumps(
                {
                    "document": doc,
                    "signature": hmac.new(
                        key, canonical(doc), hashlib.sha256
                    ).hexdigest(),
                }
            ),
            encoding="utf-8",
        )
        monkeypatch.setenv("KESTREL_CANDIDATE_CONFIG", str(path))
        return doc, path

    batches = {
        context.run_id: {"schema_version": "1.1", "items": [reviewed.model_dump()]}
    }
    config("warden", [("discovery", "discovery-secret", "discovery")], batches)
    policy_file = tmp_path / "policy.json"
    policy_file.write_text(json.dumps(policy.bundle.model_dump()), encoding="utf-8")
    settings = Settings(
        mode="integrated",
        port=0,
        state_dir=str(tmp_path / "warden-state"),
        anchor_dir=str(tmp_path / "warden-anchor"),
        anchor_key="a" * 64,
        policy_file=str(policy_file),
        principals_file=None,
        observer_url=None,
        observer_token=None,
        revision="synthetic-candidate",
    )
    wa = warden_app(settings)
    att_key = b"warden-attestation-key-32-bytes!!"
    acq_key = b"warden-acquisition-key-32-bytes!!"
    now = utcnow()
    issued_at = iso(now - timedelta(seconds=10))
    obs_at = iso(now - timedelta(seconds=5))
    now_str = iso(now)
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
        expires_at=context.expires_at,
        evidence_requirements_ref="http-observation.v1",
    )
    _, authorization_digest = plan_binding(
        policy, context.run_id, context.identity_ref, plan
    )
    from contracts.review_v11 import ScopedIdentityRegistry

    op_id = OperationReceiptRegistry(
        tmp_path / "ops.db",
        ScopedIdentityRegistry([principal("warden", "warden-secret", "warden")]),
    ).register(
        idempotency_key="op-y2-1",
        context=context,
        plan_id=plan.plan_id,
        authorization_digest=authorization_digest,
    )
    from warden.auth import Principal

    attestation = attest_service_decision(
        wa.state.svc,
        Principal(
            "controller", frozenset({"controller"}), frozenset({context.target_ref})
        ),
        AuthorizeRequest(
            run_id=context.run_id, test_plan=plan, identity_ref=context.identity_ref
        ),
        context=context,
        operation_id=op_id,
        key=att_key,
        issued_at=issued_at,
        expires_at=context.expires_at,
    )
    binding = {
        "run_id": context.run_id,
        "target_ref": context.target_ref,
        "revision": context.revision,
        "revision_index": 1,
        "plan_id": plan.plan_id,
        "identity_ref": context.identity_ref,
        "resource_ref": "resource-1",
        "snapshot_ref": "snapshot-1",
        "authorization_digest": authorization_digest,
        "oracle_ref": plan.oracle_ref,
        "audit_ref": "audit-1",
        "issued_at": issued_at,
        "expires_at": context.expires_at,
    }
    source_keys = {"primary": b"p" * 32, "readback": b"r" * 32}
    captures = []
    for src, skey in source_keys.items():
        data = {
            k: binding[k]
            for k in (
                "run_id",
                "target_ref",
                "revision",
                "plan_id",
                "identity_ref",
                "resource_ref",
                "snapshot_ref",
                "authorization_digest",
            )
        }
        data.update(
            source_ref=src,
            observed_at=obs_at,
            access=True,
            positive_control=True,
            negative_control=True,
            authentication_valid=True,
        )
        captures.append(
            {
                "data": data,
                "signature": hmac.new(
                    skey, canonical(data), hashlib.sha256
                ).hexdigest(),
            }
        )
    acquired = produce_reviewed_acquisition(
        context=context,
        binding=binding,
        decision_attestation=attestation,
        attestation_key=att_key,
        operation_id=op_id,
        captures=captures,
        source_keys=source_keys,
        acquisition_key=acq_key,
        source="actual_lab",
        now=now_str,
    )
    resource_policy = {
        "resource_ref": "resource-1",
        "fixture_ref": "fx-bob-booking",
        "scope_ref": "scope-booking",
        "root_cause_ref": "rc-ownership",
        "relationship": "private",
        "impact": "sensitive",
        "owner_ref": "id-alice",
        "policy_ref": context.policy_ref,
        "policy_revision": context.policy_revision,
        "invariant_ref": "ownership-v1",
    }

    with ExitStack() as stack:
        warden_origin = stack.enter_context(serve(wa))
        config(
            "discovery",
            [
                ("controller", "controller-secret", "controller"),
                ("deployer", "deploy-secret", "deployer"),
            ],
            {},
            observation_service={"origin": warden_origin, "token": "discovery-secret"},
        )
        da = discovery_app(mode="integrated", state_dir=tmp_path / "discovery-state")
        discovery_origin = stack.enter_context(serve(da))

        config(
            "verification",
            [("controller", "verification-secret", "controller")],
            {
                context.run_id: {
                    "evidence": acquired,
                    "expected": binding,
                    "resource_policy": resource_policy,
                    "source_mode": "acquired",
                    "decision_attestation": attestation,
                    "operation_id": op_id,
                }
            },
            attestation_key_hex=att_key.hex(),
            acquisition_key_hex=acq_key.hex(),
        )
        va = verification_app(
            mode="integrated",
            token="verification-secret",
            tokens={
                "verification-secret": {
                    "principal_id": "controller",
                    "targets": [context.target_ref],
                    "runs": [context.run_id],
                }
            },
            integrated_policy_approved=False,
        )
        verification_origin = stack.enter_context(serve(va))

        controller_doc, _ = config(
            "controller",
            [("product", "product-secret", "controller")],
            {},
            observation_service={
                "origin": discovery_origin,
                "token": "controller-secret",
            },
            verification_service={
                "origin": verification_origin,
                "token": "verification-secret",
            },
        )
        ca = controller_app(
            {
                "mode": "integrated",
                "state_dir": str(tmp_path / "controller-state"),
                "identities": {
                    "product-secret": {
                        "identity_ref": "product",
                        "roles": ["viewer"],
                        "targets": [context.target_ref],
                    }
                },
                "limits": {},
            }
        )
        controller_origin = stack.enter_context(serve(ca))

        async def drive():
            await NetworkCandidateClient(discovery_origin, "deploy-secret").call(
                "revision", event
            )
            refreshed = await NetworkCandidateClient(
                controller_origin, "product-secret"
            ).call(
                "refresh", {"run_id": context.run_id, "target_ref": context.target_ref}
            )
            assert refreshed["revision"] == context.revision
            assert refreshed["verification"]["status"] == "review_required"

        with asyncio.Runner(
            loop_factory=asyncio.ProactorEventLoop
            if os.name == "nt"
            else asyncio.SelectorEventLoop
        ) as runner:
            runner.run(drive())

        product = product_app(
            load_settings(
                {
                    "KESTREL_MODE": "integrated",
                    "KESTREL_CONTROLLER_URL": controller_origin,
                }
            )
        )
        with TestClient(
            product,
            base_url="https://localhost",
            backend_options={
                "loop_factory": asyncio.ProactorEventLoop
                if os.name == "nt"
                else asyncio.SelectorEventLoop
            },
        ) as client:
            assert (
                client.post(
                    "/api/session", json={"token": "product-secret"}
                ).status_code
                == 200
            )
            proj = client.get(f"/api/v1/candidate/runs/{context.run_id}")
            assert proj.status_code == 200, proj.text
            data = proj.json()["data"]
            assert data["source"] == "synthetic_candidate"
            assert data["verified_live_finding"] is False
            assert data["inventory"]["status"] == "available"
            assert data["evidence"]["status"] == "available"
            ev_data = data["evidence"]["data"]
            assert ev_data["status"] == "review_required"
            assert ev_data["source"] == "actual_lab"
            assert ev_data["verified_live_finding"] is False
            assert ev_data["finding"]["status"] == "review_required"
            assert ev_data["provenance"]["policy_ref"] == context.policy_ref
            assert ev_data["provenance"]["context_digest"] == context.binding_digest
            assert ev_data["provenance"]["policy_digest"] == context.policy_digest
            assert ev_data["provenance"]["limits_digest"] == context.limits_digest

        # Stop Verification; refresh fails without destroying persisted projection.
        va.state.acceptance_server.should_exit = True
        va.state.acceptance_thread.join(5)
        with httpx.Client(trust_env=False) as http_client:
            failed = http_client.post(
                controller_origin + "/candidate/v1.1/refresh",
                headers={
                    "Authorization": "Bearer product-secret",
                    "Accept": "application/vnd.kestrel.candidate+json;version=1.1",
                },
                json={
                    "schema_version": "1.1",
                    "request_id": "verif-down",
                    "data": {
                        "run_id": context.run_id,
                        "target_ref": context.target_ref,
                    },
                },
            )
            assert failed.status_code == 503

        restarted = CandidateController(
            controller_doc["state_path"], None, "", contexts=[context]
        )
        projected = restarted.project(
            run_id=context.run_id, target_ref=context.target_ref
        )
        assert projected["evidence"]["status"] == "available"
        assert projected["evidence"]["data"]["status"] == "review_required"

        # E03: Controller rejects wrong run/target/revision/context provenance and stays unavailable.
        import pytest as _pytest

        scoped_ctrl = CandidateController(
            tmp_path / "e03-scope.db", None, "", contexts=[context]
        )
        good_prov = dict(ev_data["provenance"])
        base_verif = {
            "status": "review_required",
            "source": "actual_lab",
            "verified_live_finding": False,
            "provenance": good_prov,
            "finding": ev_data["finding"],
        }
        for bad_verif in (
            {k: v for k, v in base_verif.items() if k != "provenance"},
            {**base_verif, "provenance": {**good_prov, "run_id": "run-wrong"}},
            {**base_verif, "provenance": {**good_prov, "target_ref": "target-wrong"}},
            {**base_verif, "provenance": {**good_prov, "revision": "rev-stale"}},
            {**base_verif, "provenance": {**good_prov, "revision": "unknown"}},
            {**base_verif, "provenance": {**good_prov, "policy_digest": "0" * 64}},
            {
                **base_verif,
                "finding": {**ev_data["finding"], "revision": "rev-other"},
            },
        ):
            with _pytest.raises((ValueError, TypeError)):
                scoped_ctrl.persist_verification(
                    run_id=context.run_id,
                    target_ref=context.target_ref,
                    verification=bad_verif,
                    expected_revision=context.revision,
                    expected_context=context,
                )
        assert (
            scoped_ctrl.project(run_id=context.run_id, target_ref=context.target_ref)[
                "evidence"
            ]["status"]
            == "unavailable"
        )
    wa.state.svc.close()


def test_reviewer_delegation_relay_denies_forged_and_unconfigured_requests(tmp_path):
    pol_path = tmp_path / "policy.json"
    pol_path.write_text(json.dumps(build_lab_policy(9999)), encoding="utf-8")
    pfile = tmp_path / "principals.json"
    ctl_tok, ctl_entry = principal_entry("ctl", ["controller"], ["tgt-synthetic-lab"])
    rev_tok, rev_entry = principal_entry(
        "rev-real", ["reviewer"], ["tgt-synthetic-lab"]
    )
    wrong_tok, wrong_entry = principal_entry(
        "wrong-tgt-rev", ["reviewer"], ["other-target"]
    )
    pfile.write_text(
        json.dumps({"principals": [ctl_entry, rev_entry, wrong_entry]}),
        encoding="utf-8",
    )
    wa = warden_app(
        Settings(
            mode="integrated",
            port=0,
            state_dir=str(tmp_path / "w-state"),
            anchor_dir=str(tmp_path / "w-anchor"),
            anchor_key="a" * 64,
            policy_file=str(pol_path),
            principals_file=str(pfile),
            observer_url=None,
            observer_token=None,
            revision="r1",
            allow_reviewer_relay=True,
        )
    )
    try:
        with TestClient(wa) as wclient:
            # Bare forged token in X-Reviewer-Authorization must be rejected (401).
            bad = wclient.post(
                "/v1/approvals/appr-1/decision",
                headers={
                    "Authorization": f"Bearer {ctl_tok}",
                    "X-Reviewer-Authorization": "Bearer forged-reviewer-token",
                    "Idempotency-Key": "relay-bad-1",
                },
                json={
                    "schema_version": "1.0",
                    "request_id": "r1",
                    "data": {
                        "decision": "approve",
                        "plan_digest": "a" * 64,
                        "reason_code": "test",
                    },
                },
            )
            assert bad.status_code == 401

            # Reviewer credential scoped to a different target cannot approve tgt-synthetic-lab.
            wrong_scope = wclient.post(
                "/v1/approvals/appr-1/decision",
                headers={
                    "Authorization": f"Bearer {ctl_tok}",
                    "X-Reviewer-Authorization": f"Bearer {wrong_tok}",
                    "Idempotency-Key": "relay-wrong-1",
                },
                json={
                    "schema_version": "1.0",
                    "request_id": "r2",
                    "data": {
                        "decision": "approve",
                        "plan_digest": "a" * 64,
                        "reason_code": "test",
                    },
                },
            )
            assert wrong_scope.status_code == 404

            # Valid relayed reviewer credential passes Warden authentication before unknown-approval 404
            # (non-reviewer role cannot relay as reviewer -> 403/404; test valid reviewer passes auth).
            valid_relay = wclient.post(
                "/v1/approvals/appr-nonexistent/decision",
                headers={
                    "Authorization": f"Bearer {ctl_tok}",
                    "X-Reviewer-Authorization": f"Bearer {rev_tok}",
                    "Idempotency-Key": "relay-valid-missing-1",
                },
                json={
                    "schema_version": "1.0",
                    "request_id": "r3",
                    "data": {
                        "decision": "approve",
                        "plan_digest": "a" * 64,
                        "reason_code": "test",
                    },
                },
            )
            assert valid_relay.status_code == 404
    finally:
        wa.state.svc.close()
