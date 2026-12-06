from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from policy_support import review_for

from verification.api import create_app
from verification.contracts import EvidenceRecord, PlanInput, VerifyInput
from verification.core import (
    CAPABILITY,
    POLICY,
    SCHEMA,
    FixtureEvidence,
    OwnershipMeasurement,
    candidate,
    digest,
    ownership_oracle,
    retest_outcome,
    verify,
)
from verification.core import (
    plan as raw_plan,
)
from verification.repository import Repository


def plan(inp):
    # Negative preconditions are evaluated before the fixture review is needed.
    if (
        inp.target_profile.policy_ref != POLICY
        or inp.target_profile.revision != inp.graph_snapshot.revision
        or inp.target_profile.expires_at.startswith("2000")
    ):
        return raw_plan(inp)
    return raw_plan(inp, review_for(inp))


def input_for(resource="resource-a", target="synthetic-a", **changes):
    now = datetime.now(UTC)
    expiry = (now + timedelta(hours=1)).isoformat()
    data = {
        "run_id": "run-a",
        "target_profile": {
            "target_ref": target,
            "policy_ref": POLICY,
            "revision": "r1",
            "identity_refs": ["synthetic-identity"],
            "expires_at": expiry,
            "environment": "synthetic_lab",
            "authorized": True,
        },
        "graph_snapshot": {
            "snapshot_ref": "snapshot-a",
            "target_ref": target,
            "revision": "r1",
            "created_at": now.isoformat(),
            "endpoints": [],
            "nodes": [
                {
                    "id": resource,
                    "kind": "protected_resource",
                    "evidence_refs": ["obs-a"],
                    "confidence": 1.0,
                },
                {
                    "id": POLICY,
                    "kind": "policy",
                    "evidence_refs": ["obs-policy"],
                    "confidence": 1.0,
                },
            ],
            "edges": [
                {
                    "source_ref": resource,
                    "target_ref": POLICY,
                    "relation": "governed_by",
                    "evidence_refs": ["obs-a"],
                    "confidence": 1.0,
                }
            ],
            "capability_refs": [CAPABILITY],
            "observation_refs": ["obs-a", "obs-policy"],
        },
        "limits": {
            "limits_ref": "limits-a",
            "deadline_at": expiry,
            "max_steps": 1,
            "max_requests": 1,
            "max_retries": 0,
            "max_model_calls": 0,
            "max_cost_minor": 0,
            "currency": "INR",
        },
    }
    data.update(changes)
    return PlanInput.model_validate(data)


def measurement(binding, **changes):
    data = {
        "schema_ref": SCHEMA,
        "resource_ref": binding.resource_ref,
        "identity_ref": binding.identity_ref,
        "snapshot_ref": binding.plan.snapshot_ref,
        "plan_digest": binding.plan_digest,
        "positive_control_passed": True,
        "negative_control_passed": True,
        "authentication_valid": True,
        "observation_complete": True,
        "primary_source_ref": "fixture-primary",
        "primary_observed_at": binding.created_at,
        "observed_access": True,
        "readback_source_ref": "fixture-readback",
        "readback_observed_at": binding.created_at,
        "readback_access": changes.get("observed_access", True),
    }
    data.update(changes)
    return OwnershipMeasurement(**data)


def fixture(binding, m, **changes):
    data = {
        "evidence_ref": "fixture-e1",
        "run_id": binding.run_id,
        "target_ref": binding.plan.target_ref,
        "revision": binding.revision,
        "plan_id": binding.plan.plan_id,
        "oracle_ref": binding.plan.oracle_ref,
        "observed_at": datetime.now(UTC).isoformat(),
        "control_outcome": "pass",
        "result_summary": "Synthetic observation",
        "provenance_refs": sorted({m.primary_source_ref, m.readback_source_ref}),
        "audit_refs": ["fixture-audit"],
        "artifact_digest": digest(m.model_dump()),
        "source": "test_fixture",
    }
    data.update(changes)
    return FixtureEvidence(record=EvidenceRecord(**data), measurement=m)


def inputs(binding, item):
    return VerifyInput(
        run_id=binding.run_id,
        revision=binding.revision,
        test_plan=binding.plan,
        evidence_refs=[item.record.evidence_ref],
    )


@pytest.mark.parametrize(
    "resource,target", [("booking-a", "synthetic-a"), ("record-z", "synthetic-b")]
)
def test_semantic_binding(resource, target):
    output, bindings = plan(input_for(resource, target))
    assert len(output["plans"]) == 1 and bindings[0].resource_ref == resource


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("policy_ref", "unknown", "unsupported_policy"),
        ("authorized", False, "blocked"),
        ("environment", "approved_staging", "blocked"),
        ("revision", "r2", "revision_or_target_mismatch"),
        ("expires_at", "2000-01-01T00:00:00Z", "expired"),
    ],
)
def test_policy_reject(field, value, reason):
    original = input_for()
    new = original.model_copy(
        update={
            "target_profile": original.target_profile.model_copy(update={field: value})
        }
    )
    output, bindings = plan(new)
    assert not bindings and output["reason_codes"] == [reason]


@pytest.mark.parametrize(
    "changes,expected",
    [
        ({}, "violation"),
        ({"observed_access": False}, "secure"),
        ({"negative_control_passed": False}, "inconclusive"),
        ({"authentication_valid": False}, "inconclusive"),
        ({"observed_access": None}, "inconclusive"),
        ({"readback_access": None}, "inconclusive"),
        ({"readback_access": False}, "inconclusive"),
    ],
)
def test_oracle(changes, expected):
    b = plan(input_for())[1][0]
    m = measurement(b, **changes)
    e = fixture(b, m)
    assert verify(inputs(b, e), b, [e]).outcome == expected


@pytest.mark.parametrize(
    "changes",
    [
        {"revision": "wrong"},
        {"run_id": "wrong"},
        {"target_ref": "wrong"},
        {"artifact_digest": "0" * 64},
        {"source": "actual_lab"},
        {"audit_refs": []},
        {"control_outcome": "fail"},
        {"observed_at": "2000-01-01T00:00:00Z"},
    ],
)
def test_provenance(changes):
    b = plan(input_for())[1][0]
    e = fixture(b, measurement(b), **changes)
    assert verify(inputs(b, e), b, [e]).outcome == "inconclusive"


def test_prose_cannot_prove_violation():
    b = plan(input_for())[1][0]
    e = fixture(
        b, measurement(b, observed_access=False), result_summary="Claimed vulnerability"
    )
    assert verify(inputs(b, e), b, [e]).outcome == "secure"


def test_fingerprint_and_retest():
    b = plan(input_for())[1][0]
    assert candidate(b, ["a"]).fingerprint == candidate(b, ["b"]).fingerprint
    assert candidate(b, ["a"]).status == "candidate"
    for changes, outcome in [
        ({}, "still_present"),
        ({"observed_access": False}, "fixed"),
        ({"authentication_valid": False}, "inconclusive"),
    ]:
        v = ownership_oracle(measurement(b, **changes), b.resource)
        assert retest_outcome(v, same_scope=True, new_revision=True) == outcome
        assert retest_outcome(v, same_scope=False, new_revision=True) == "inconclusive"


def test_http_and_storage(tmp_path):
    repo = Repository(tmp_path / "state.db")
    client = TestClient(create_app(repo, mode="standalone", token="test-token"))
    headers = {"Authorization": "Bearer test-token", "Idempotency-Key": "plan-key"}
    assert client.get("/v1/health").status_code == 401
    envelope = {
        "schema_version": "1.0",
        "request_id": "req1",
        "data": input_for().model_dump(),
    }
    repo.install_review(review_for(PlanInput.model_validate(envelope["data"])))
    result = client.post("/v1/plan", json=envelope, headers=headers)
    assert result.status_code == 200, result.text
    p = result.json()["data"]["plans"][0]
    assert (
        client.post("/v1/plan", json=envelope, headers=headers).json() == result.json()
    )
    changed = {**envelope, "data": {**envelope["data"], "run_id": "different"}}
    assert client.post("/v1/plan", json=changed, headers=headers).status_code == 409
    assert (
        client.post(
            "/v1/plan", json={**envelope, "schema_version": "2.0"}, headers=headers
        ).status_code
        == 400
    )
    with repo.connect() as db:
        b = repo.binding(db, p["plan_id"])
    e = fixture(b, measurement(b))
    repo.add_fixture(e)
    v = client.post(
        "/v1/verify",
        json={
            "schema_version": "1.0",
            "request_id": "req2",
            "data": inputs(b, e).model_dump(),
        },
        headers={**headers, "Idempotency-Key": "verify-key"},
    )
    assert v.status_code == 200, v.text
    assert v.json()["data"]["status"] == "candidate"
    finding_id = v.json()["data"]["finding"]["finding_id"]
    restarted = TestClient(
        create_app(
            Repository(tmp_path / "state.db"), mode="standalone", token="test-token"
        )
    )
    assert (
        restarted.get("/v1/findings/" + finding_id, headers=headers).json()["data"][
            "status"
        ]
        == "candidate"
    )


def test_integrated_fails_closed(tmp_path):
    c = TestClient(
        create_app(
            Repository(tmp_path / "state.db"), mode="integrated", token="test-token"
        )
    )
    h = {"Authorization": "Bearer test-token"}
    assert c.get("/v1/health", headers=h).json()["data"]["readiness"] is False
    assert c.post("/v1/verify", json={}, headers=h).status_code == 503
