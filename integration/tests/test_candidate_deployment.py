"""Actual loopback sockets to actual service factory, with no target operations."""

import asyncio
import os
import socket
import threading
import time
from datetime import timedelta

import httpx
import pytest
import uvicorn
from controller.review_v11 import CandidateController
from discovery.api import create_app
from test_reviewed_candidate_flow import offline_flow

from contracts.candidate_transport import NetworkCandidateClient


def test_actual_discovery_network_controller_persistence(tmp_path):
    *_, backend, _observer, event = offline_flow(tmp_path)
    app = create_app(
        mode="integrated", state_dir=tmp_path / "actual", candidate_backend=backend
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    origin = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off"))
    loop_factory = (
        asyncio.ProactorEventLoop if os.name == "nt" else asyncio.SelectorEventLoop
    )

    def serve():
        with asyncio.Runner(loop_factory=loop_factory) as runner:
            runner.run(server.serve(sockets=[sock]))

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.02)
        assert server.started

        async def exercise():
            deployer = NetworkCandidateClient(origin, "deploy-secret")
            controller = NetworkCandidateClient(origin, "controller-secret")
            await deployer.call("revision", event)
            state = CandidateController(
                tmp_path / "controller.db", backend, "Bearer controller-secret"
            )
            graph = await state.refresh_via_transport(
                controller, run_id="run-1", target_ref=event["target_ref"]
            )
            assert (
                state.inventory(run_id="run-1", target_ref=event["target_ref"])[
                    "snapshot_ref"
                ]
                == graph.snapshot_ref
            )
            with pytest.raises(ValueError):
                await NetworkCandidateClient(origin, "wrong-token").call(
                    "refresh", {"run_id": "run-1", "target_ref": event["target_ref"]}
                )
            async with httpx.AsyncClient(base_url=origin, trust_env=False) as client:
                assert (await client.get("/v1/health")).status_code == 503
                assert (await client.post("/v1/discover", json={})).status_code == 503

        with asyncio.Runner(loop_factory=loop_factory) as runner:
            runner.run(exercise())
    finally:
        server.should_exit = True
        thread.join(5)
        sock.close()
        assert not thread.is_alive()


def test_attestation_provenance_does_not_change_denial(tmp_path):
    from warden.candidate_attestation import attest_decision, verify_attestation
    from warden.contracts import TestPlan, iso, utcnow
    from warden.policy import plan_binding

    policy, context, *_ = offline_flow(tmp_path)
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
    decision = {
        "plan_id": plan.plan_id,
        "plan_digest": authorization_digest,
        "allowed": False,
        "status": "denied",
    }
    key = b"fixture-warden-attestation-key-32bytes"
    value = attest_decision(
        policy=policy,
        context=context,
        plan=plan,
        decision=decision,
        operation_id="op-1",
        identity_ref=context.identity_ref,
        key=key,
        issued_at=iso(now),
        expires_at=iso(now + timedelta(minutes=1)),
    )
    assert (
        verify_attestation(
            value, key=key, expected_context=context, operation_id="op-1", now=now
        )["allowed"]
        is False
    )
    with pytest.raises(ValueError, match="untrusted"):
        verify_attestation(
            {**value, "signature": "0" * 64},
            key=key,
            expected_context=context,
            operation_id="op-1",
            now=now,
        )
    with pytest.raises(ValueError, match="binding"):
        verify_attestation(
            value, key=key, expected_context=context, operation_id="other", now=now
        )
    with pytest.raises(ValueError, match="stale"):
        verify_attestation(
            value,
            key=key,
            expected_context=context,
            operation_id="op-1",
            now=now + timedelta(minutes=3),
        )


def test_registration_default_off_and_signed_synthetic_configuration(
    tmp_path, monkeypatch
):
    import hashlib
    import hmac
    import json

    from fastapi.testclient import TestClient

    from contracts.review_v11 import canonical

    (
        _policy,
        context,
        _item,
        _record,
        _measurement,
        reviewed,
        _backend,
        _observer,
        _event,
    ) = offline_flow(tmp_path)
    with TestClient(
        create_app(mode="integrated", state_dir=tmp_path / "default")
    ) as client:
        assert client.post("/candidate/v1.1/refresh", json={}).status_code == 404
    key = b"synthetic-operator-key-only-32-bytes"
    document = {
        "schema_version": "1.1",
        "service": "discovery",
        "principals": [],
        "contexts": [context.model_dump()],
        "batches": {
            context.run_id: {"schema_version": "1.1", "items": [reviewed.model_dump()]}
        },
        "state_path": str(tmp_path / "configured.db"),
    }
    config = tmp_path / "candidate.json"
    config.write_text(
        json.dumps(
            {
                "document": document,
                "signature": hmac.new(
                    key, canonical(document), hashlib.sha256
                ).hexdigest(),
            }
        )
    )
    keyfile = tmp_path / "key"
    keyfile.write_bytes(key)
    monkeypatch.setenv("KESTREL_CANDIDATE_REGISTRATION", "synthetic")
    monkeypatch.setenv("KESTREL_CANDIDATE_CONFIG", str(config))
    monkeypatch.setenv("KESTREL_CANDIDATE_OPERATOR_KEY_FILE", str(keyfile))
    app = create_app(mode="integrated", state_dir=tmp_path / "configured")
    assert hasattr(app.state, "candidate_backend")
    document["contexts"][0]["revision"] = "tampered"
    config.write_text(json.dumps({"document": document, "signature": "0" * 64}))
    with pytest.raises(ValueError, match="untrusted"):
        create_app(mode="integrated", state_dir=tmp_path / "tampered")
