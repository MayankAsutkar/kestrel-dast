"""Offline candidate blocker acceptance; no dispatch or target sockets."""

import asyncio
import hashlib
import hmac
from datetime import UTC, datetime

import httpx
import pytest
from test_reviewed_candidate_flow import offline_flow
from verification.review_v11 import validate_candidate_evidence
from warden.candidate_ownership import produce_synthetic_ownership

from contracts.candidate_provisioning import Provisioner
from contracts.candidate_transport import CandidateClient, create_candidate_app
from contracts.review_v11 import canonical


def test_candidate_rejects_oversized_stream_without_invoking_backend():
    class Backend:
        def refresh(self, *_args, **_kwargs):
            raise AssertionError("oversized input reached backend")

    async def exercise():
        async def chunks():
            yield b"x" * 65536
            yield b"x"

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_candidate_app(Backend())),
            base_url="http://isolated",
        ) as client:
            response = await client.post("/candidate/v1.1/refresh", content=chunks())
        assert response.status_code == 422
        assert response.json()["error"] == "invalid_candidate"

    asyncio.run(exercise())


def test_cross_run_history_requires_scope_and_authenticated_predecessor(tmp_path):
    from discovery.review_v11 import CandidateDiscovery

    from contracts.review_v11 import ScopedIdentityRegistry, ScopedPrincipal

    (
        _policy,
        context,
        _item,
        _record,
        _measurement,
        reviewed,
        discovery,
        _observer,
        event,
    ) = offline_flow(tmp_path)
    discovery.record_revision_event("Bearer deploy-secret", event)
    prior = discovery.refresh(
        "Bearer controller-secret", run_id="run-1", target_ref=context.target_ref
    )
    next_context = context.model_copy(
        update={
            "run_id": "run-2",
            "revision": "reviewed-rev-2",
            "revision_event_ref": "deploy-2",
        }
    )
    principals = [
        ScopedPrincipal(
            principal_id=role,
            token_sha256=hashlib.sha256(token.encode()).hexdigest(),
            roles=[role],
            targets=[context.target_ref],
            runs=["run-1", "run-2"],
        )
        for role, token in (
            ("controller", "controller-secret"),
            ("deployer", "deploy-secret"),
        )
    ]

    class NextObserver:
        def fetch(self, ctx):
            return {
                "schema_version": "1.1",
                "items": [
                    {
                        **reviewed.model_dump(),
                        "run_id": ctx.run_id,
                        "revision": ctx.revision,
                        "context_digest": ctx.binding_digest,
                    }
                ],
            }

    restarted = CandidateDiscovery(
        discovery.database,
        ScopedIdentityRegistry(principals),
        [context, next_context],
        NextObserver(),
    )
    restarted.record_revision_event(
        "Bearer deploy-secret",
        {
            **event,
            "event_id": "deploy-2",
            "run_id": "run-2",
            "revision": next_context.revision,
            "previous_revision": context.revision,
        },
    )
    fresh = restarted.refresh(
        "Bearer controller-secret", run_id="run-2", target_ref=context.target_ref
    )
    impact = restarted.impact(
        "Bearer controller-secret",
        run_id="run-2",
        target_ref=context.target_ref,
        snapshot_ref=fresh["snapshot_ref"],
        previous_snapshot_ref=prior["snapshot_ref"],
        previous_run_id="run-1",
    )
    assert impact["completeness"] == "partial"
    assert fresh["snapshot_ref"] != prior["snapshot_ref"]
    with pytest.raises(PermissionError):
        discovery.snapshot(
            "Bearer controller-secret",
            run_id="run-2",
            target_ref=context.target_ref,
            snapshot_ref=fresh["snapshot_ref"],
        )


def test_operation_binding_survives_restart_and_rejects_idempotency_conflict(tmp_path):
    from contracts.candidate_store import OperationReceiptRegistry

    _, context, *_ = offline_flow(tmp_path)
    path = tmp_path / "operation.db"
    from test_reviewed_candidate_flow import principal

    from contracts.review_v11 import ScopedIdentityRegistry

    identities = ScopedIdentityRegistry(
        [principal("warden-1", "warden-secret", "warden")]
    )
    store = OperationReceiptRegistry(path, identities)
    kwargs = {
        "idempotency_key": "key-1",
        "context": context,
        "plan_id": "plan-1",
        "authorization_digest": "a" * 64,
    }
    operation = store.register(**kwargs)
    assert OperationReceiptRegistry(path, identities).register(**kwargs) == operation
    with pytest.raises(ValueError, match="conflict"):
        store.register(**{**kwargs, "authorization_digest": "b" * 64})
    receipt = {
        "receipt_id": "rcp-1",
        "run_id": context.run_id,
        "target_ref": context.target_ref,
        "plan_id": "plan-1",
        "state": "failed",
        "outcome": "uncertain",
        "started_ms": 1,
        "ended_ms": 2,
        "reconciled_by": None,
        "replay_blocked": True,
    }
    assert (
        store.attach(operation, receipt, bearer="Bearer warden-secret")[
            "automatic_replay"
        ]
        is False
    )
    with pytest.raises(ValueError, match="mismatch"):
        store.attach(
            operation, {**receipt, "plan_id": "other"}, bearer="Bearer warden-secret"
        )
    reconciled = {
        **receipt,
        "outcome": "reconciled_no_effect_confirmed",
        "reconciled_by": "operator-1",
        "replay_blocked": False,
    }
    assert (
        OperationReceiptRegistry(path, identities).attach(
            operation, reconciled, bearer="Bearer warden-secret"
        )["automatic_replay"]
        is False
    )
    with pytest.raises(ValueError, match="transition"):
        store.attach(operation, receipt, bearer="Bearer warden-secret")


def test_actual_dispatcher_operation_key_binding(tmp_path):
    from test_reviewed_candidate_flow import principal
    from warden.candidate_receipts import associate_dispatch_receipt
    from warden.limits import Dispatcher
    from warden.storage import Storage

    from contracts.candidate_store import OperationReceiptRegistry
    from contracts.review_v11 import ScopedIdentityRegistry

    policy, context, *_ = offline_flow(tmp_path)
    identities = ScopedIdentityRegistry(
        [principal("warden-1", "warden-secret", "warden")]
    )
    registry = OperationReceiptRegistry(tmp_path / "binding.db", identities)
    operation = registry.register(
        idempotency_key="key-1",
        context=context,
        plan_id="plan-1",
        authorization_digest="a" * 64,
    )
    storage = Storage(tmp_path / "dispatch-binding")
    dispatcher = Dispatcher(storage)
    reservation = dispatcher.reserve(
        context.run_id,
        context.target_ref,
        "plan-1",
        policy.limits[context.limits_ref],
        policy,
        None,
        op_key="key-1",
    )
    assert reservation.ok
    dispatcher.finish(reservation.dispatch_id, "failed", "unknown")
    result = associate_dispatch_receipt(
        dispatcher,
        registry,
        operation_id=operation,
        receipt_id=f"rcp-{reservation.dispatch_id}",
        bearer="Bearer warden-secret",
    )
    assert (
        result["receipt"]["outcome"] == "uncertain" and not result["automatic_replay"]
    )
    with pytest.raises(ValueError, match="operation key"):
        associate_dispatch_receipt(
            dispatcher,
            registry,
            operation_id=operation,
            receipt_id="rcp-999",
            bearer="Bearer warden-secret",
        )
    storage.close()


def test_explicit_versioned_authenticated_transport(tmp_path):
    *_, discovery, _observer, event = offline_flow(tmp_path)
    app = create_candidate_app(discovery)

    async def exercise():
        deployer = CandidateClient(app, "deploy-secret")
        controller = CandidateClient(app, "controller-secret")
        await deployer.call("revision", event)
        graph = await controller.call(
            "refresh", {"run_id": "run-1", "target_ref": event["target_ref"]}
        )
        assert graph["revision"] == event["revision"]
        from controller.review_v11 import CandidateController
        from server.schemas import GraphSnapshot

        state = CandidateController(
            tmp_path / "controller-transport.db", discovery, "Bearer controller-secret"
        )
        projected = await state.refresh_via_transport(
            controller, run_id="run-1", target_ref=event["target_ref"]
        )
        restarted = CandidateController(
            tmp_path / "controller-transport.db", discovery, "Bearer controller-secret"
        )
        assert (
            GraphSnapshot.model_validate(
                restarted.inventory(run_id="run-1", target_ref=event["target_ref"])
            ).snapshot_ref
            == projected.snapshot_ref
        )
        with pytest.raises(ValueError):
            await deployer.call(
                "refresh", {"run_id": "run-1", "target_ref": event["target_ref"]}
            )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://isolated"
        ) as client:
            response = await client.post(
                "/candidate/v1.1/refresh",
                headers={
                    "Accept": "application/vnd.kestrel.candidate+json;version=1.1"
                },
                json={"schema_version": "1.0", "request_id": "r1", "data": {}},
            )
            assert response.status_code == 409
            assert (await client.post("/v1/discover", json={})).status_code == 404

    asyncio.run(exercise())


def test_pinned_provisioning_rejects_assertions_and_mutations(tmp_path):
    policy, context, *_ = offline_flow(tmp_path)
    key = b"operator-fixture-key-only-32-bytes!!"
    store = Provisioner(tmp_path / "provision.db", key)
    document = {
        "schema_version": "1.1",
        "generation": 1,
        "principals": [],
        "contexts": [context.model_dump()],
    }

    def sign(doc):
        return hmac.new(key, canonical(doc), hashlib.sha256).hexdigest()

    store.load(document, sign(document), {policy.bundle.policy_ref: policy})
    with pytest.raises(PermissionError):
        store.load(document, "0" * 64, {policy.bundle.policy_ref: policy})
    changed = {
        **document,
        "generation": 2,
        "contexts": [{**context.model_dump(), "revision": "mutated"}],
    }
    with pytest.raises(ValueError, match="immutable"):
        store.load(changed, sign(changed), {policy.bundle.policy_ref: policy})
    wrong = {
        **document,
        "contexts": [{**context.model_dump(), "limits_digest": "0" * 64}],
    }
    with pytest.raises(ValueError, match="limits"):
        store.load(wrong, sign(wrong), {policy.bundle.policy_ref: policy})


def test_two_signed_synthetic_sources_to_actual_verification(tmp_path):
    binding = {
        "run_id": "run-1",
        "target_ref": "target-1",
        "revision": "rev-1",
        "plan_id": "plan-1",
        "identity_ref": "identity-1",
        "resource_ref": "resource-1",
        "snapshot_ref": "snapshot-1",
        "authorization_digest": "a" * 64,
        "oracle_ref": "oracle-1",
        "audit_ref": "audit-1",
        "issued_at": "2026-01-01T00:00:00Z",
        "expires_at": "2099-01-01T00:00:00Z",
    }
    keys = {"primary": b"a" * 32, "independent": b"b" * 32}
    captures = []
    for source, source_key in keys.items():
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
            source_ref=source,
            observed_at="2026-01-01T00:00:01Z",
            access=False,
            positive_control=True,
            negative_control=True,
            authentication_valid=True,
        )
        captures.append(
            {
                "data": data,
                "signature": hmac.new(
                    source_key, canonical(data), hashlib.sha256
                ).hexdigest(),
            }
        )
    evidence = produce_synthetic_ownership(
        binding=binding, captures=captures, source_keys=keys, now="2026-01-01T00:00:02Z"
    )
    assert evidence["record"]["source"] == "test_fixture"
    assert (
        validate_candidate_evidence(
            evidence,
            expected=binding,
            now=datetime(2026, 2, 1, tzinfo=UTC),
            synthetic_only=True,
        )
        == "eligible_for_review"
    )
    with pytest.raises(ValueError):
        validate_candidate_evidence(
            evidence, expected=binding, now=datetime(2026, 2, 1, tzinfo=UTC)
        )
    with pytest.raises(ValueError, match="independent"):
        produce_synthetic_ownership(
            binding=binding,
            captures=[captures[0], captures[0]],
            source_keys=keys,
            now="2026-01-01T00:00:02Z",
        )
    with pytest.raises(ValueError, match="binding"):
        validate_candidate_evidence(
            evidence,
            expected={**binding, "revision": "stale"},
            now=datetime(2026, 2, 1, tzinfo=UTC),
            synthetic_only=True,
        )


def test_invalid_candidate_generation_does_not_prevent_valid_restart(
    tmp_path, monkeypatch
):
    import json

    from fastapi import FastAPI

    from contracts.candidate_runtime import configure_candidate

    key = b"synthetic-operator-key-32-bytes-only"
    key_path = tmp_path / "key"
    key_path.write_bytes(key)
    config = tmp_path / "candidate.json"
    document = {
        "schema_version": "1.1",
        "service": "controller",
        "principals": [],
        "contexts": [],
        "batches": {},
        "state_path": str(tmp_path / "state.db"),
        "generation": 1,
        "observation_service": {
            "origin": "http://127.0.0.1:8102",
            "token": "synthetic",
        },
    }
    monkeypatch.setenv("KESTREL_CANDIDATE_REGISTRATION", "synthetic")
    monkeypatch.setenv("KESTREL_CANDIDATE_CONFIG", str(config))
    monkeypatch.setenv("KESTREL_CANDIDATE_OPERATOR_KEY_FILE", str(key_path))

    def load(value):
        signature = hmac.new(key, canonical(value), hashlib.sha256).hexdigest()
        config.write_text(json.dumps({"document": value, "signature": signature}))
        configure_candidate(FastAPI(), "controller")

    load(document)
    invalid = {**document, "generation": 2, "observation_service": {}}
    with pytest.raises(ValueError, match="fixed Discovery"):
        load(invalid)
    # Rejected configuration must not advance the durable generation.
    load(document)
    load({**document, "generation": 2})
    with pytest.raises(ValueError, match="rollback"):
        load(document)


def test_candidate_credential_expiry_rotation_revocation_and_scope():
    from contracts.review_v11 import ScopedIdentityRegistry, ScopedPrincipal

    def registry(token="old", **changes):
        principal = ScopedPrincipal(
            principal_id="synthetic-service",
            token_sha256=hashlib.sha256(token.encode()).hexdigest(),
            roles=["controller"],
            targets=["target-1"],
            runs=["run-1"],
            **changes,
        )
        return ScopedIdentityRegistry([principal])

    def require(store, token="old", target="target-1"):
        return store.require(
            "Bearer " + token, role="controller", target_ref=target, run_id="run-1"
        )

    require(registry())
    require(registry(expires_at="2099-01-01T00:00:00Z"))
    with pytest.raises(PermissionError):
        require(registry(expires_at="2000-01-01T00:00:00Z"))
    with pytest.raises(PermissionError):
        require(registry(revoked=True))
    rotated = registry("new")
    require(rotated, "new")
    with pytest.raises(PermissionError):
        require(rotated)
    with pytest.raises(PermissionError):
        require(registry(), target="changed-scope")
