"""End-to-end Y1 tests for trusted acquisition, corroboration, and retest bounds."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
from copy import deepcopy
from datetime import timedelta

import pytest
from fastapi import FastAPI
from test_reviewed_candidate_flow import offline_flow, principal
from verification.review_v11 import validate_candidate_evidence
from warden.auth import Principal
from warden.candidate_attestation import attest_service_decision
from warden.candidate_ownership import (
    produce_reviewed_acquisition,
    produce_synthetic_ownership,
)
from warden.contracts import AuthorizeRequest, TestPlan, iso, utcnow
from warden.policy import plan_binding
from warden.service import Settings, WardenService

from contracts.candidate_runtime import configure_candidate
from contracts.candidate_store import OperationReceiptRegistry
from contracts.candidate_transport import CandidateClient
from contracts.review_v11 import ScopedIdentityRegistry, canonical


def _signed_captures(
    binding,
    source_keys,
    *,
    observed_at,
    access_pair=(True, True),
    controls=(True, True, True),
):
    pos, neg, auth = controls
    captures = []
    for (source_ref, key), access in zip(source_keys.items(), access_pair, strict=True):
        data = {
            name: binding[name]
            for name in (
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
            source_ref=source_ref,
            observed_at=observed_at,
            access=access,
            positive_control=pos,
            negative_control=neg,
            authentication_valid=auth,
        )
        captures.append(
            {
                "data": data,
                "signature": hmac.new(key, canonical(data), hashlib.sha256).hexdigest(),
            }
        )
    return captures


def test_reviewed_acquisition_handoff_blocks_live_exec_and_enforces_attestation(
    tmp_path, monkeypatch
):
    policy, context, *_ = offline_flow(tmp_path)
    policy_file = tmp_path / "reviewed-policy.json"
    policy_file.write_text(json.dumps(policy.bundle.model_dump()), encoding="utf-8")
    service = WardenService(
        Settings(
            mode="standalone",
            port=0,
            state_dir=str(tmp_path / "warden-state"),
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
    att_key = b"warden-attestation-key-32-bytes!!"
    acq_key = b"warden-acquisition-key-32-bytes!!"
    op_key = b"operator-provisioning-key-32byte"
    identities = ScopedIdentityRegistry(
        [principal("warden", "warden-secret", "warden")]
    )
    operation_id = OperationReceiptRegistry(tmp_path / "ops.db", identities).register(
        idempotency_key="acq-op-1",
        context=context,
        plan_id=plan.plan_id,
        authorization_digest=authorization_digest,
    )
    try:
        attestation = attest_service_decision(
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
        captures = _signed_captures(
            binding, source_keys, observed_at=obs_at, access_pair=(True, True)
        )

        # Unratified live execution stays strictly blocked.
        with pytest.raises(PermissionError, match="disabled"):
            produce_reviewed_acquisition(
                context=context,
                binding=binding,
                decision_attestation=attestation,
                attestation_key=att_key,
                operation_id=operation_id,
                captures=captures,
                source_keys=source_keys,
                acquisition_key=acq_key,
                source="actual_lab",
                now=now_str,
                live_execution_enabled=True,
            )

        # Fixture sources cannot emit reviewed acquired envelopes.
        with pytest.raises(ValueError, match="actual_lab"):
            produce_reviewed_acquisition(
                context=context,
                binding=binding,
                decision_attestation=attestation,
                attestation_key=att_key,
                operation_id=operation_id,
                captures=captures,
                source_keys=source_keys,
                acquisition_key=acq_key,
                source="test_fixture",
                now=now_str,
            )

        # Future captures or same-key corroboration fail closed.
        with pytest.raises(ValueError, match="future"):
            future_caps = _signed_captures(
                binding, source_keys, observed_at=iso(now + timedelta(seconds=30))
            )
            produce_synthetic_ownership(
                binding=binding,
                captures=future_caps,
                source_keys=source_keys,
                now=now_str,
            )
        with pytest.raises(ValueError, match="independent"):
            same_key = {"primary": b"k" * 32, "readback": b"k" * 32}
            produce_synthetic_ownership(
                binding=binding,
                captures=_signed_captures(binding, same_key, observed_at=obs_at),
                source_keys=same_key,
                now=now_str,
            )

        # Unredacted secret in audit_ref is rejected before emission.
        with pytest.raises(ValueError, match="unredacted secret"):
            bad_binding = {**binding, "audit_ref": "Bearer supersecrettoken"}
            bad_caps = _signed_captures(bad_binding, source_keys, observed_at=obs_at)
            produce_synthetic_ownership(
                binding=bad_binding,
                captures=bad_caps,
                source_keys=source_keys,
                now=now_str,
            )

        acquired = produce_reviewed_acquisition(
            context=context,
            binding=binding,
            decision_attestation=attestation,
            attestation_key=att_key,
            operation_id=operation_id,
            captures=captures,
            source_keys=source_keys,
            acquisition_key=acq_key,
            source="actual_lab",
            now=now_str,
        )
        assert acquired["record"]["control_outcome"] == "pass"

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
        doc = {
            "schema_version": "1.1",
            "service": "verification",
            "principals": [
                principal(
                    "controller",
                    "verif-secret",
                    "controller",
                    target=context.target_ref,
                    run=context.run_id,
                ).model_dump(),
                principal(
                    "other",
                    "other-secret",
                    "controller",
                    target=context.target_ref,
                    run="run-other",
                ).model_dump(),
            ],
            "contexts": [context.model_dump()],
            "batches": {
                context.run_id: {
                    "evidence": acquired,
                    "expected": binding,
                    "resource_policy": resource_policy,
                    "source_mode": "acquired",
                    "decision_attestation": attestation,
                    "operation_id": operation_id,
                }
            },
            "state_path": str(tmp_path / "verif-state.db"),
            "attestation_key_hex": att_key.hex(),
            "acquisition_key_hex": acq_key.hex(),
        }
        keyfile = tmp_path / "op.key"
        keyfile.write_bytes(op_key)
        cfg = tmp_path / "cfg.json"

        def load_app(document):
            cfg.write_text(
                json.dumps(
                    {
                        "document": document,
                        "signature": hmac.new(
                            op_key, canonical(document), hashlib.sha256
                        ).hexdigest(),
                    }
                ),
                encoding="utf-8",
            )
            monkeypatch.setenv("KESTREL_CANDIDATE_OPERATOR_KEY_FILE", str(keyfile))
            monkeypatch.setenv("KESTREL_CANDIDATE_REGISTRATION", "synthetic")
            monkeypatch.setenv("KESTREL_CANDIDATE_CONFIG", str(cfg))
            app = FastAPI()
            configure_candidate(app, "verification")
            return app

        app = load_app(doc)
        res = asyncio.run(
            CandidateClient(app, "verif-secret").call(
                "refresh", {"run_id": context.run_id, "target_ref": context.target_ref}
            )
        )
        assert res["status"] == "review_required"
        assert res["outcome"] == "violation"
        assert res["verified_live_finding"] is False
        assert res["finding"]["status"] == "review_required"
        assert res["finding"]["verified_live_finding"] is False
        assert res["provenance"]["authorization_digest"] == authorization_digest

        # Wrong run scope denied with 403 -> ValueError from CandidateClient.
        with pytest.raises(ValueError, match="rejected"):
            asyncio.run(
                CandidateClient(app, "other-secret").call(
                    "refresh",
                    {"run_id": context.run_id, "target_ref": context.target_ref},
                )
            )

        # Tampered acquisition signature fails closed.
        forged_doc = deepcopy(doc)
        forged_doc["state_path"] = str(tmp_path / "verif-forged-state.db")
        forged_doc["batches"][context.run_id]["evidence"]["signature"] = "0" * 64
        forged_app = load_app(forged_doc)
        with pytest.raises(ValueError, match="rejected"):
            asyncio.run(
                CandidateClient(forged_app, "verif-secret").call(
                    "refresh",
                    {"run_id": context.run_id, "target_ref": context.target_ref},
                )
            )

        # Fixture evidence claiming acquired mode fails closed.
        synth_ev = produce_synthetic_ownership(
            binding=binding, captures=captures, source_keys=source_keys, now=now_str
        )
        fixture_as_acq = deepcopy(doc)
        fixture_as_acq["state_path"] = str(tmp_path / "verif-fix-acq-state.db")
        fixture_as_acq["batches"][context.run_id]["evidence"] = synth_ev
        fixture_acq_app = load_app(fixture_as_acq)
        with pytest.raises(ValueError, match="rejected"):
            asyncio.run(
                CandidateClient(fixture_acq_app, "verif-secret").call(
                    "refresh",
                    {"run_id": context.run_id, "target_ref": context.target_ref},
                )
            )

        # Unredacted token in result_summary is rejected by validator.
        with pytest.raises(ValueError, match="unredacted secret"):
            validate_candidate_evidence(
                {
                    "record": {
                        **synth_ev["record"],
                        "result_summary": "leaked Bearer tok123456",
                    },
                    "measurement": synth_ev["measurement"],
                },
                expected=binding,
                now=now,
                synthetic_only=True,
            )

        # "unknown" target header revision rejected.
        with pytest.raises(ValueError, match="unreviewed revision"):
            validate_candidate_evidence(
                {
                    "record": {**synth_ev["record"], "revision": "unknown"},
                    "measurement": synth_ev["measurement"],
                },
                expected={**binding, "revision": "unknown"},
                now=now,
                synthetic_only=True,
            )

        # Failed controls never promote.
        failed_ctrl_caps = _signed_captures(
            binding,
            source_keys,
            observed_at=obs_at,
            access_pair=(True, True),
            controls=(True, False, True),
        )
        failed_acq = produce_reviewed_acquisition(
            context=context,
            binding=binding,
            decision_attestation=attestation,
            attestation_key=att_key,
            operation_id=operation_id,
            captures=failed_ctrl_caps,
            source_keys=source_keys,
            acquisition_key=acq_key,
            source="approved_staging",
            now=now_str,
        )
        assert failed_acq["record"]["control_outcome"] == "fail"
        fail_doc = deepcopy(doc)
        fail_doc["state_path"] = str(tmp_path / "verif-fail-state.db")
        fail_doc["batches"][context.run_id]["evidence"] = failed_acq
        fail_app = load_app(fail_doc)
        fail_res = asyncio.run(
            CandidateClient(fail_app, "verif-secret").call(
                "refresh", {"run_id": context.run_id, "target_ref": context.target_ref}
            )
        )
        assert fail_res["status"] == "inconclusive"
        assert fail_res["reason_code"] == "failed_control"
        assert fail_res["finding"] is None

        # E01: Warden refuses mismatched optional context digests; Verification refuses
        # signed envelopes whose acquisition_meta disagrees with ReviewedRunContext.
        with pytest.raises(ValueError, match="reviewed context binding mismatch"):
            produce_reviewed_acquisition(
                context=context,
                binding={**binding, "policy_digest": "f" * 64},
                decision_attestation=attestation,
                attestation_key=att_key,
                operation_id=operation_id,
                captures=captures,
                source_keys=source_keys,
                acquisition_key=acq_key,
                source="actual_lab",
                now=now_str,
            )

        wrong_ctx_acq = deepcopy(acquired)
        wrong_ctx_acq["acquisition_meta"]["limits_digest"] = "9" * 64
        wrong_ctx_body = {
            "record": wrong_ctx_acq["record"],
            "measurement": wrong_ctx_acq["measurement"],
            "acquisition_meta": wrong_ctx_acq["acquisition_meta"],
        }
        wrong_ctx_acq["signature"] = hmac.new(
            acq_key, canonical(wrong_ctx_body), hashlib.sha256
        ).hexdigest()
        bad_meta_doc = deepcopy(doc)
        bad_meta_doc["state_path"] = str(tmp_path / "verif-bad-meta-state.db")
        bad_meta_doc["batches"][context.run_id]["evidence"] = wrong_ctx_acq
        bad_meta_app = load_app(bad_meta_doc)
        with pytest.raises(ValueError, match="rejected"):
            asyncio.run(
                CandidateClient(bad_meta_app, "verif-secret").call(
                    "refresh",
                    {"run_id": context.run_id, "target_ref": context.target_ref},
                )
            )
    finally:
        service.close()
