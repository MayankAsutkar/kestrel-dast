"""Contract tests for the fixture controller double itself.

The double must speak Contract V1 exactly as the product expects of the real
Controller, so these tests validate its responses against the product DTOs.
They also guard the honesty rules: label everything as fixture, never default
credentials, never advance state on reads.
"""

from __future__ import annotations

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from fixtures.controller import fixture_controller as fc
from server import schemas
from tests.conftest import DEPLOYER, OPERATOR, TARGET, TOKENS


def _auth(token=OPERATOR, key=None):
    h = {"Authorization": f"Bearer {token}"}
    if key:
        h["Idempotency-Key"] = key
    return h


def _body(data):
    return {"schema_version": "1.0", "request_id": "t", "data": data}


@pytest.fixture
def fx():
    app = fc.create_fixture_app("valid", TOKENS, step_seconds=0.0, delay=0.0)
    with TestClient(app) as client:
        client.app_state = app.state.fixture
        yield client


def _start(fx):
    assert fx.post("/v1/targets", json=_body(TARGET), headers=_auth(key="tgt-00000001")).status_code == 200
    res = fx.post(
        "/v1/runs",
        json=_body({"target_ref": "lab-1", "revision": "r1", "limits_ref": "lab-limits"}),
        headers=_auth(key="run-00000001"),
    )
    return res.json()["data"]["run_id"]


def test_health_labels_fixture(fx):
    body = fx.get("/v1/health").json()
    schemas.Health.model_validate(body["data"])
    assert body["data"]["mode"] == "standalone_fixture"
    assert fx.get("/v1/health").headers["x-kestrel-fixture"]


def test_candidate_projection_is_explicitly_unavailable_in_v1_fixture(fx):
    assert fx.get("/v1/candidate/runs/fx-run-0001").status_code == 401
    assert fx.get("/v1/candidate/runs/fx-run-0001", headers=_auth(DEPLOYER)).status_code == 403
    response = fx.get("/v1/candidate/runs/fx-run-0001", headers=_auth())
    assert response.status_code == 501
    assert response.json()["schema_version"] == "1.0"
    assert response.json()["error"]["code"] == "unsupported_feature"
    assert response.json()["error"]["retryable"] is False


def test_main_requires_explicit_tokens(monkeypatch):
    monkeypatch.delenv("KESTREL_FIXTURE_TOKENS", raising=False)
    with pytest.raises(SystemExit):
        fc.main()


def test_unknown_scenario_rejected():
    with pytest.raises(ValueError):
        fc.create_fixture_app("live", TOKENS)


def test_every_route_validates_against_product_dtos(fx):
    run = _start(fx)
    a = _auth()
    schemas.Run.model_validate(fx.get(f"/v1/runs/{run}", headers=a).json()["data"])
    approvals = schemas.Page[schemas.ApprovalSummary].model_validate(
        fx.get(f"/v1/runs/{run}/approvals", headers=a).json()["data"]
    )
    ap = approvals.items[0]
    fx.post(
        f"/v1/approvals/{ap.approval_id}/decision",
        json=_body({"decision": "approve", "plan_digest": ap.plan_digest, "reason_code": "ok"}),
        headers=_auth(key="dec-00000001"),
    )
    events = schemas.Page[schemas.RunEvent].model_validate(
        fx.get(f"/v1/runs/{run}/events", headers=a).json()["data"]
    )
    stages = [e.stage for e in events.items]
    assert stages[0] == "DETECT" and "REPORT" in stages
    schemas.GraphSnapshot.model_validate(fx.get(f"/v1/runs/{run}/inventory", headers=a).json()["data"])
    page = schemas.Page[schemas.Finding].model_validate(
        fx.get(f"/v1/runs/{run}/findings", headers=a).json()["data"]
    )
    schemas.Finding.model_validate(
        fx.get(f"/v1/findings/{page.items[0].finding_id}", headers=a).json()["data"]
    )
    schemas.UsageRecord.model_validate(fx.get(f"/v1/runs/{run}/usage", headers=a).json()["data"])
    schemas.AuditPage.model_validate(fx.get(f"/v1/runs/{run}/audit", headers=a).json()["data"])


def test_reads_never_advance_state(fx):
    fx.app_state.step_seconds = 3600
    run = _start(fx)
    a = _auth()
    before = len(fx.app_state.runs[run].events)
    for _ in range(5):
        fx.get(f"/v1/runs/{run}", headers=a)
        fx.get(f"/v1/runs/{run}/events", headers=a)
    assert len(fx.app_state.runs[run].events) == before
    assert fx.app_state.mutations == 2


def _approve(fx, run):
    ap = fx.get(f"/v1/runs/{run}/approvals", headers=_auth()).json()["data"]["items"][0]
    res = fx.post(
        f"/v1/approvals/{ap['approval_id']}/decision",
        json=_body({"decision": "approve", "plan_digest": ap["plan_digest"], "reason_code": "ok"}),
        headers=_auth(key=f"dec-{run}"),
    )
    assert res.status_code == 200


def test_audit_empty_before_execution_is_unknown_not_valid(fx):
    run = _start(fx)
    audit = fx.get(f"/v1/runs/{run}/audit", headers=_auth()).json()["data"]
    assert audit["items"] == []
    assert audit["verification"]["integrity"] == "unknown"


def test_audit_chain_is_real_sha256_independently_recomputed(fx):
    run = _start(fx)
    _approve(fx, run)
    audit = fx.get(f"/v1/runs/{run}/audit", headers=_auth()).json()["data"]
    assert audit["verification"]["integrity"] == "valid"
    assert audit["verification"]["completeness"] == "unknown"
    previous = "0" * 64
    for rec in audit["items"]:
        body = {k: v for k, v in rec.items() if k != "hash"}
        recomputed = hashlib.sha256(
            json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        assert rec["previous_hash"] == previous
        assert rec["hash"] == recomputed
        previous = rec["hash"]
    decisions = {r["decision"] for r in audit["items"]}
    assert decisions == {"denied", "forwarded"}


def test_approval_rejects_wrong_digest_and_role(fx):
    run = _start(fx)
    ap = fx.get(f"/v1/runs/{run}/approvals", headers=_auth()).json()["data"]["items"][0]
    res = fx.post(
        f"/v1/approvals/{ap['approval_id']}/decision",
        json=_body({"decision": "approve", "plan_digest": "0" * 64, "reason_code": "x"}),
        headers=_auth(key="dec-00000002"),
    )
    assert res.status_code == 409
    res = fx.post(
        f"/v1/approvals/{ap['approval_id']}/decision",
        json=_body({"decision": "approve", "plan_digest": ap["plan_digest"], "reason_code": "x"}),
        headers=_auth(DEPLOYER, key="dec-00000003"),
    )
    assert res.status_code == 403


def test_deny_stops_run(fx):
    run = _start(fx)
    ap = fx.get(f"/v1/runs/{run}/approvals", headers=_auth()).json()["data"]["items"][0]
    fx.post(
        f"/v1/approvals/{ap['approval_id']}/decision",
        json=_body({"decision": "deny", "plan_digest": ap["plan_digest"], "reason_code": "risky"}),
        headers=_auth(key="dec-00000004"),
    )
    assert fx.get(f"/v1/runs/{run}", headers=_auth()).json()["data"]["status"] == "denied"
    assert fx.get(f"/v1/runs/{run}/findings", headers=_auth()).json()["data"]["items"] == []


def test_deploy_event_requires_deployer(fx):
    _start(fx)
    body = _body(
        {
            "event_id": "deploy-0001",
            "source": "deploy",
            "target_ref": "lab-1",
            "previous_revision": "r1",
            "revision": "r2",
        }
    )
    assert fx.post("/v1/events/deploy", json=body, headers=_auth(key="dep-00000001")).status_code == 403
    ok = fx.post("/v1/events/deploy", json=body, headers=_auth(DEPLOYER, key="dep-00000002"))
    assert ok.status_code == 200
    assert fx.app_state.targets["lab-1"]["revision"] == "r2"


def test_mutation_requires_idempotency_key(fx):
    res = fx.post("/v1/targets", json=_body(TARGET), headers=_auth())
    assert res.status_code == 400


def test_idempotency_key_reuse_with_different_body_conflicts(fx):
    fx.post("/v1/targets", json=_body(TARGET), headers=_auth(key="same-key-0001"))
    res = fx.post("/v1/targets", json=_body({**TARGET, "revision": "r9"}), headers=_auth(key="same-key-0001"))
    assert res.status_code == 409


def test_fixture_records_are_labelled(fx):
    run = _start(fx)
    events = fx.get(f"/v1/runs/{run}/events", headers=_auth()).json()["data"]["items"]
    assert {e["source"] for e in events} == {"fixture"}
    usage = fx.get(f"/v1/runs/{run}/usage", headers=_auth()).json()["data"]
    assert usage["measurement_source"] == "fixture"
    assert usage["actual_minor"] == 0  # no synthetic cost unless explicitly requested


def test_hash_helper_matches_stdlib():
    # Guard against a fake/placeholder hash implementation.
    payload = {"a": 1}
    expected = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert fc.digest(payload) == expected
